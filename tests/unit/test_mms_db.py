from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

import pytest
from nempy.historical_inputs import mms_db as nempy_mms_db

from pec_lab.data.mms_db import (
    SOLVER_MMS_TABLES,
    _allow_repeated_loss_model_rows,
    build_solver_database,
)


FIXTURES = Path("tests/fixtures/mms")
INTERVAL = "2024/07/28 20:10:00"


def fixture_zip_paths() -> dict[str, Path]:
    return {
        "DUDETAILSUMMARY": FIXTURES / "sample_dudetailsummary.zip",
        "DISPATCHLOAD": FIXTURES / "sample_dispatchload.zip",
        "MNSP_INTERCONNECTOR": FIXTURES / "sample_mnsp_interconnector.zip",
        "INTERCONNECTORCONSTRAINT": FIXTURES / "sample_interconnectorconstraint.zip",
        "INTERCONNECTOR": FIXTURES / "sample_interconnector.zip",
        "DISPATCHREGIONSUM": FIXTURES / "sample_dispatchregionsum.zip",
        "LOSSMODEL": FIXTURES / "sample_lossmodel.zip",
        "LOSSFACTORMODEL": FIXTURES / "sample_lossfactormodel.zip",
        "DISPATCHINTERCONNECTORRES": FIXTURES / "sample_dispatchinterconnectorres.zip",
    }


def _write_dual_intervention_dispatchload(path: Path) -> None:
    contents = "\n".join(
        [
            "I,DISPATCH,UNIT_SOLUTION,1,SETTLEMENTDATE,DUID,INTERVENTION,TOTALCLEARED,INITIALMW",
            "D,DISPATCH,UNIT_SOLUTION,1,2024/07/28 20:10:00,SAGEN1,1,999,998",
            "D,DISPATCH,UNIT_SOLUTION,1,2024/07/28 20:10:00,SAGEN1,0,120,115",
            "C,END OF REPORT,DISPATCHLOAD,1",
        ]
    )
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("PUBLIC_DVD_DISPATCHLOAD.CSV", contents)


def test_solver_mms_tables_match_the_loader_database_contract():
    assert SOLVER_MMS_TABLES == (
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


def test_loss_workaround_skips_complete_declared_primary_keys():
    connection = sqlite3.connect(":memory:")
    manager = nempy_mms_db.DBManager(connection=connection)
    manager.create_tables()
    try:
        manager.LOSSMODEL.table_primary_keys.append("LOSSSEGMENT")
        manager.LOSSFACTORMODEL.table_primary_keys.append("REGIONID")
        connection.execute(
            "CREATE INDEX lossmodel_gate_marker ON LOSSMODEL (LOSSSEGMENT)"
        )
        connection.execute(
            "CREATE INDEX lossfactor_gate_marker ON LOSSFACTORMODEL (REGIONID)"
        )

        _allow_repeated_loss_model_rows(connection, manager)

        indexes = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            )
        }
        assert "lossmodel_gate_marker" in indexes
        assert "lossfactor_gate_marker" in indexes
    finally:
        connection.close()


def test_build_solver_database_creates_nempy_readable_tables(tmp_path: Path):
    db_path = build_solver_database(
        fixture_zip_paths(), tmp_path / "mms.db", date(2024, 7, 28)
    )

    connection = sqlite3.connect(str(db_path))
    manager = nempy_mms_db.DBManager(connection=connection)
    try:
        assert not manager.DISPATCHREGIONSUM.get_data(INTERVAL).empty
        assert not manager.DISPATCHLOAD.get_data(INTERVAL).empty
        assert not manager.DUDETAILSUMMARY.get_data(INTERVAL).empty
        assert not manager.INTERCONNECTOR.get_data().empty
        assert not manager.INTERCONNECTORCONSTRAINT.get_data(INTERVAL).empty
        assert len(manager.LOSSMODEL.get_data(INTERVAL)) == 3
        assert len(manager.LOSSFACTORMODEL.get_data(INTERVAL)) == 2
        assert not manager.MNSP_INTERCONNECTOR.get_data(INTERVAL).empty
    finally:
        connection.close()


def test_build_solver_database_keeps_only_non_intervention_dispatch_rows(
    tmp_path: Path,
):
    zip_paths = fixture_zip_paths()
    zip_paths["DISPATCHLOAD"] = tmp_path / "dual_intervention_dispatchload.zip"
    _write_dual_intervention_dispatchload(zip_paths["DISPATCHLOAD"])

    db_path = build_solver_database(
        zip_paths, tmp_path / "mms.db", date(2024, 7, 28)
    )

    connection = sqlite3.connect(str(db_path))
    try:
        rows = connection.execute(
            "SELECT TOTALCLEARED FROM DISPATCHLOAD "
            "WHERE SETTLEMENTDATE = '2024/07/28 20:10:00' AND DUID = 'SAGEN1'"
        ).fetchall()
        assert rows == [(120.0,)]
    finally:
        connection.close()


def test_build_solver_database_filters_market_day_and_stores_text_dates(tmp_path: Path):
    db_path = build_solver_database(
        fixture_zip_paths(), tmp_path / "mms.db", date(2024, 7, 28)
    )

    connection = sqlite3.connect(str(db_path))
    try:
        for table_name in (
            "DISPATCHLOAD",
            "DISPATCHREGIONSUM",
            "DISPATCHINTERCONNECTORRES",
        ):
            stored_dates = {
                row[0]
                for row in connection.execute(
                    f"SELECT DISTINCT SETTLEMENTDATE FROM {table_name}"
                )
            }
            assert "2024/07/27 23:55:00" not in stored_dates
            assert "2024/07/28 20:10:00" in stored_dates
            assert "2024/07/29 04:00:00" in stored_dates
            assert "2024/07/29 04:05:00" not in stored_dates
            assert {
                row[0]
                for row in connection.execute(
                    f"SELECT DISTINCT typeof(SETTLEMENTDATE) FROM {table_name}"
                )
            } == {"text"}

        assert connection.execute(
            "SELECT EFFECTIVEDATE FROM INTERCONNECTORCONSTRAINT LIMIT 1"
        ).fetchone()[0] == "2024/01/01 00:00:00"
        assert connection.execute(
            "SELECT START_DATE FROM DUDETAILSUMMARY LIMIT 1"
        ).fetchone()[0] == "2020/01/01 00:00:00"
        assert connection.execute(
            "SELECT END_DATE FROM DUDETAILSUMMARY LIMIT 1"
        ).fetchone()[0] == "2999/12/31 00:00:00"
    finally:
        connection.close()


def test_build_solver_database_replaces_an_existing_cache(tmp_path: Path):
    db_path = build_solver_database(
        fixture_zip_paths(), tmp_path / "nested" / "mms.db", date(2024, 7, 28)
    )
    connection = sqlite3.connect(str(db_path))
    try:
        connection.execute(
            "INSERT INTO INTERCONNECTOR "
            "(INTERCONNECTORID, REGIONFROM, REGIONTO) VALUES ('SENTINEL', 'NSW1', 'SA1')"
        )
        connection.commit()
    finally:
        connection.close()

    rebuilt_path = build_solver_database(
        fixture_zip_paths(), db_path, date(2024, 7, 28)
    )

    connection = sqlite3.connect(str(rebuilt_path))
    try:
        count = connection.execute(
            "SELECT COUNT(*) FROM INTERCONNECTOR WHERE INTERCONNECTORID = 'SENTINEL'"
        ).fetchone()[0]
        assert count == 0
    finally:
        connection.close()


def test_failing_rebuild_leaves_existing_database_intact(tmp_path: Path):
    db_path = build_solver_database(
        fixture_zip_paths(), tmp_path / "mms.db", date(2024, 7, 28)
    )
    original_database = db_path.read_bytes()
    corrupt_zip = tmp_path / "corrupt.zip"
    corrupt_zip.write_bytes(b"not a zip archive")
    zip_paths = fixture_zip_paths()
    zip_paths["LOSSMODEL"] = corrupt_zip

    with pytest.raises(BadZipFile):
        build_solver_database(zip_paths, db_path, date(2024, 7, 28))

    assert db_path.read_bytes() == original_database
