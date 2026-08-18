from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from datetime import date, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import pandas as pd
from nempy.historical_inputs import mms_db

from pec_lab.data import manifest as manifest_provenance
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


def solver_db_manifest_path(db_path: Path) -> Path:
    """Sidecar manifest recording the provenance of a built solver database."""
    db_path = Path(db_path)
    return db_path.with_name(db_path.name + ".manifest.json")


def _nempy_package_version() -> str | None:
    try:
        return version("nempy")
    except PackageNotFoundError:
        return None


def _write_json_atomic(path: Path, payload: dict) -> None:
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(temporary_name, path)
    except BaseException:
        Path(temporary_name).unlink(missing_ok=True)
        raise


def _current_zip_hashes(zip_paths: dict[str, Path]) -> dict[str, str | None]:
    return {
        table_name: (
            manifest_provenance.sha256_file(Path(path))
            if Path(path).exists()
            else None
        )
        for table_name, path in zip_paths.items()
    }


def verify_solver_database_reuse(
    db_path: Path, zip_paths: dict[str, Path], event_day: date
) -> tuple[str | None, dict[str, str | None]]:
    """Decide whether an existing solver database may be reused.

    Returns ``(rebuild_reason, current_zip_hashes_by_table)``. A ``None``
    reason means the sidecar manifest proves the database was built by this
    code from exactly the zips currently on disk for ``event_day``; any other
    value names why the database must be rebuilt instead of trusted.
    """
    db_path = Path(db_path)
    current_hashes = _current_zip_hashes(zip_paths)
    if not db_path.exists():
        return "database_missing", current_hashes

    sidecar_path = solver_db_manifest_path(db_path)
    if not sidecar_path.exists():
        return "sidecar_missing", current_hashes
    try:
        sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
        recorded_day = sidecar["event_day"]
        recorded_tables = sidecar["solver_mms_tables"]
        recorded_zips = sidecar["source_zips"]
        if not isinstance(recorded_zips, dict) or not all(
            isinstance(entry, dict) for entry in recorded_zips.values()
        ):
            return "sidecar_unreadable", current_hashes
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError):
        return "sidecar_unreadable", current_hashes

    if recorded_day != event_day.isoformat():
        return "event_day_mismatch", current_hashes
    if set(recorded_tables) != set(SOLVER_MMS_TABLES) or set(recorded_zips) != set(
        SOLVER_MMS_TABLES
    ):
        return "table_set_mismatch", current_hashes

    for table_name in SOLVER_MMS_TABLES:
        zip_path = Path(zip_paths[table_name])
        if current_hashes[table_name] is None:
            return f"zip_missing:{zip_path.name}", current_hashes
        entry = recorded_zips[table_name]
        if (
            entry.get("filename") != zip_path.name
            or entry.get("sha256") != current_hashes[table_name]
        ):
            return f"zip_hash_mismatch:{zip_path.name}", current_hashes
    return None, current_hashes


def build_solver_database(
    zip_paths: dict[str, Path], db_path: Path, event_day: date
) -> Path:
    """Build a nempy-readable sqlite database from immutable local MMSDM zips.

    Alongside the database a ``<name>.manifest.json`` sidecar is written
    recording exactly which source zip bytes, table set and generation code
    produced it, so later runs can verify reuse instead of trusting bare
    existence.
    """
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    sidecar_path = solver_db_manifest_path(db_path)
    source_zips: dict[str, dict[str, str]] = {}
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
                zip_path = Path(zip_paths[table_name])
                # Hash immediately before parsing so the sidecar records the
                # same bytes the database is built from.
                source_zips[table_name] = {
                    "filename": zip_path.name,
                    "sha256": manifest_provenance.sha256_file(zip_path),
                }
                frame = parse_mms_zip(zip_path, table_name)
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
        # Ordering: remove any stale sidecar BEFORE swapping the database in,
        # and write the fresh sidecar only AFTER the swap. A crash therefore
        # leaves either the old consistent (database, sidecar) pair, or a
        # database with no sidecar at all - which the reuse path treats as
        # unverified and rebuilds. No crash window can pair a database with a
        # sidecar describing different source bytes.
        sidecar_path.unlink(missing_ok=True)
        os.replace(temporary_path, db_path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise

    _write_json_atomic(
        sidecar_path,
        {
            "event_day": event_day.isoformat(),
            "generation_code_commit": manifest_provenance.generation_code_commit(),
            "nempy_version": _nempy_package_version(),
            "solver_mms_tables": list(SOLVER_MMS_TABLES),
            "source_zips": source_zips,
        },
    )
    return db_path
