from __future__ import annotations

import os
import sqlite3
import tempfile
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from nempy.historical_inputs import mms_db

from pec_lab.data.mms import parse_mms_zip


SOLVER_MMS_TABLES: tuple[str, ...] = (
    "DUDETAILSUMMARY",
    "DISPATCHLOAD",
    "MNSP_INTERCONNECTOR",
    "INTERCONNECTORCONSTRAINT",
    "INTERCONNECTOR",
    "DISPATCHREGIONSUM",
    "LOSSMODEL",
    "LOSSFACTORMODEL",
    "DISPATCHINTERCONNECTORRES",
)

_MARKET_DAY_TABLES = {
    "DISPATCHLOAD",
    "DISPATCHREGIONSUM",
    "DISPATCHINTERCONNECTORRES",
}
_DATETIME_COLUMNS = {
    "SETTLEMENTDATE",
    "START_DATE",
    "END_DATE",
    "EFFECTIVEDATE",
}
_REPEATED_KEY_COLUMNS = {
    "LOSSMODEL": "LOSSSEGMENT",
    "LOSSFACTORMODEL": "REGIONID",
}
_NEMPY_DATETIME_FORMAT = "%Y/%m/%d %H:%M:%S"


def _filter_to_market_day(frame: pd.DataFrame, event_day: date) -> pd.DataFrame:
    timestamps = pd.to_datetime(frame["SETTLEMENTDATE"], format="mixed", errors="raise")
    start = pd.Timestamp(event_day)
    end = start + pd.Timedelta(days=1, hours=4)
    return frame.loc[timestamps.between(start, end, inclusive="both")].copy()


def _normalise_datetime_columns(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    for column in _DATETIME_COLUMNS.intersection(frame.columns):
        frame[column] = frame[column].map(_format_datetime)
    return frame


def _format_datetime(value: object) -> str | None:
    if value is None or pd.isna(value):
        return None
    if isinstance(value, datetime):
        return value.strftime(_NEMPY_DATETIME_FORMAT)

    text = str(value).strip()
    if not text:
        return None
    for input_format in (_NEMPY_DATETIME_FORMAT, "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, input_format).strftime(
                _NEMPY_DATETIME_FORMAT
            )
        except ValueError:
            continue
    raise ValueError(f"Unsupported MMS datetime value: {value!r}")


def _allow_repeated_loss_model_rows(
    connection: sqlite3.Connection, manager: mms_db.DBManager
) -> None:
    """Retain nempy's columns while removing two incomplete primary keys.

    Nempy 3.0.3 omits LOSSSEGMENT and REGIONID respectively from the declared
    LOSSMODEL and LOSSFACTORMODEL primary keys. Real MMSDM data repeats the
    declared keys, and nempy's own ``set_data`` path replaces these tables
    without primary-key constraints.
    """
    for table_name, repeated_key_column in _REPEATED_KEY_COLUMNS.items():
        table = getattr(manager, table_name)
        if (
            repeated_key_column not in table.table_columns
            or repeated_key_column in table.table_primary_keys
        ):
            continue
        columns = ", ".join(
            f'"{column}" {table.columns_types[column]}' for column in table.table_columns
        )
        connection.execute(f'DROP TABLE "{table_name}"')
        connection.execute(f'CREATE TABLE "{table_name}" ({columns})')


def build_solver_database(
    zip_paths: dict[str, Path], db_path: Path, event_day: date
) -> Path:
    """Build a nempy-readable sqlite database from immutable local MMSDM zips."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{db_path.name}.",
        suffix=".tmp",
        dir=db_path.parent,
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)

    try:
        connection = sqlite3.connect(str(temporary_path))
        try:
            manager = mms_db.DBManager(connection=connection)
            manager.create_tables()
            _allow_repeated_loss_model_rows(connection, manager)

            for table_name in SOLVER_MMS_TABLES:
                frame = parse_mms_zip(Path(zip_paths[table_name]), table_name)
                if (
                    table_name in _MARKET_DAY_TABLES
                    and "INTERVENTION" in frame.columns
                ):
                    intervention = pd.to_numeric(
                        frame["INTERVENTION"], errors="coerce"
                    )
                    frame = frame.loc[intervention.eq(0)].copy()
                table_columns = getattr(manager, table_name).table_columns
                columns = [
                    column for column in table_columns if column in frame.columns
                ]
                frame = frame.loc[:, columns]
                if table_name in _MARKET_DAY_TABLES:
                    frame = _filter_to_market_day(frame, event_day)
                frame = _normalise_datetime_columns(frame)
                # Store empty CSV fields as NULL, matching the NaN produced
                # by the pandas read_csv path in nempy's own downloader.
                # Empty strings bypass sqlite's REAL type affinity and would
                # surface as object-dtype columns when nempy reads them back
                # (e.g. MNSP_INTERCONNECTOR.FROM_REGION_TLF for the
                # decommissioned Directlink/Murraylink MNSP rows).
                frame = frame.replace({"": None})
                frame.to_sql(
                    table_name,
                    con=connection,
                    if_exists="append",
                    index=False,
                )
            connection.commit()
        finally:
            connection.close()
        os.replace(temporary_path, db_path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise

    return db_path
