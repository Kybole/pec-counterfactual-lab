from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import date
from importlib.metadata import version
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

import pytest
from nempy.historical_inputs import mms_db as nempy_mms_db

from pec_lab.data.manifest import sha256_file
from pec_lab.data.mms_db import (
    SOLVER_MMS_TABLES,
    _allow_repeated_loss_model_rows,
    build_solver_database,
    solver_db_manifest_path,
    verify_solver_database_reuse,
)


FIXTURES = Path("tests/fixtures/mms")
INTERVAL = "2024/07/28 20:10:00"
EVENT_DAY = date(2024, 7, 28)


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


def test_failing_rebuild_leaves_existing_database_and_sidecar_intact(tmp_path: Path):
    db_path = build_solver_database(
        fixture_zip_paths(), tmp_path / "mms.db", date(2024, 7, 28)
    )
    original_database = db_path.read_bytes()
    original_sidecar = solver_db_manifest_path(db_path).read_bytes()
    corrupt_zip = tmp_path / "corrupt.zip"
    corrupt_zip.write_bytes(b"not a zip archive")
    zip_paths = fixture_zip_paths()
    zip_paths["LOSSMODEL"] = corrupt_zip

    with pytest.raises(BadZipFile):
        build_solver_database(zip_paths, db_path, date(2024, 7, 28))

    assert db_path.read_bytes() == original_database
    assert solver_db_manifest_path(db_path).read_bytes() == original_sidecar


def _copied_fixture_zip_paths(destination: Path) -> dict[str, Path]:
    destination.mkdir(parents=True, exist_ok=True)
    copied = {}
    for table_name, source in fixture_zip_paths().items():
        target = destination / source.name
        shutil.copyfile(source, target)
        copied[table_name] = target
    return copied


def test_build_writes_sidecar_manifest_describing_the_database(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setattr(
        "pec_lab.data.manifest.generation_code_commit", lambda: "testcommit"
    )
    zip_paths = fixture_zip_paths()

    db_path = build_solver_database(zip_paths, tmp_path / "mms.db", EVENT_DAY)

    sidecar_path = solver_db_manifest_path(db_path)
    assert sidecar_path == tmp_path / "mms.db.manifest.json"
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert sidecar["event_day"] == "2024-07-28"
    assert sidecar["generation_code_commit"] == "testcommit"
    assert sidecar["nempy_version"] == version("nempy")
    assert sidecar["solver_mms_tables"] == list(SOLVER_MMS_TABLES)
    assert sidecar["source_zips"] == {
        table_name: {"filename": path.name, "sha256": sha256_file(path)}
        for table_name, path in zip_paths.items()
    }


def test_verify_accepts_a_database_matching_its_sidecar(tmp_path: Path):
    zip_paths = fixture_zip_paths()
    db_path = build_solver_database(zip_paths, tmp_path / "mms.db", EVENT_DAY)

    reason, current_hashes = verify_solver_database_reuse(
        db_path, zip_paths, EVENT_DAY
    )

    assert reason is None
    assert current_hashes == {
        table_name: sha256_file(path) for table_name, path in zip_paths.items()
    }


def test_verify_reports_a_missing_database(tmp_path: Path):
    reason, current_hashes = verify_solver_database_reuse(
        tmp_path / "mms.db", fixture_zip_paths(), EVENT_DAY
    )

    assert reason == "database_missing"
    assert set(current_hashes) == set(SOLVER_MMS_TABLES)


def test_verify_rejects_a_database_without_a_sidecar(tmp_path: Path):
    db_path = build_solver_database(
        fixture_zip_paths(), tmp_path / "mms.db", EVENT_DAY
    )
    solver_db_manifest_path(db_path).unlink()

    reason, _ = verify_solver_database_reuse(db_path, fixture_zip_paths(), EVENT_DAY)

    assert reason == "sidecar_missing"


def test_verify_rejects_an_unreadable_sidecar(tmp_path: Path):
    db_path = build_solver_database(
        fixture_zip_paths(), tmp_path / "mms.db", EVENT_DAY
    )
    solver_db_manifest_path(db_path).write_text("not json", encoding="utf-8")

    reason, _ = verify_solver_database_reuse(db_path, fixture_zip_paths(), EVENT_DAY)

    assert reason == "sidecar_unreadable"


def test_verify_rejects_a_sidecar_missing_required_keys(tmp_path: Path):
    db_path = build_solver_database(
        fixture_zip_paths(), tmp_path / "mms.db", EVENT_DAY
    )
    solver_db_manifest_path(db_path).write_text(
        json.dumps({"event_day": "2024-07-28"}), encoding="utf-8"
    )

    reason, _ = verify_solver_database_reuse(db_path, fixture_zip_paths(), EVENT_DAY)

    assert reason == "sidecar_unreadable"


def test_verify_rejects_an_event_day_mismatch(tmp_path: Path):
    db_path = build_solver_database(
        fixture_zip_paths(), tmp_path / "mms.db", EVENT_DAY
    )

    reason, _ = verify_solver_database_reuse(
        db_path, fixture_zip_paths(), date(2024, 7, 27)
    )

    assert reason == "event_day_mismatch"


def test_verify_rejects_a_table_set_mismatch(tmp_path: Path):
    db_path = build_solver_database(
        fixture_zip_paths(), tmp_path / "mms.db", EVENT_DAY
    )
    sidecar_path = solver_db_manifest_path(db_path)
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    sidecar["solver_mms_tables"] = sidecar["solver_mms_tables"][:-1]
    sidecar_path.write_text(json.dumps(sidecar), encoding="utf-8")

    reason, _ = verify_solver_database_reuse(db_path, fixture_zip_paths(), EVENT_DAY)

    assert reason == "table_set_mismatch"


def test_verify_rejects_a_missing_source_zip(tmp_path: Path):
    db_path = build_solver_database(
        fixture_zip_paths(), tmp_path / "mms.db", EVENT_DAY
    )
    zip_paths = fixture_zip_paths()
    zip_paths["DISPATCHLOAD"] = tmp_path / "absent_dispatchload.zip"

    reason, _ = verify_solver_database_reuse(db_path, zip_paths, EVENT_DAY)

    assert reason == "zip_missing:absent_dispatchload.zip"


def test_mutated_zip_fails_verification_until_rebuild(tmp_path: Path):
    zip_paths = _copied_fixture_zip_paths(tmp_path / "zips")
    db_path = build_solver_database(zip_paths, tmp_path / "mms.db", EVENT_DAY)
    _write_dual_intervention_dispatchload(zip_paths["DISPATCHLOAD"])

    reason, _ = verify_solver_database_reuse(db_path, zip_paths, EVENT_DAY)
    assert reason == f"zip_hash_mismatch:{zip_paths['DISPATCHLOAD'].name}"

    build_solver_database(zip_paths, db_path, EVENT_DAY)

    reason_after_rebuild, current_hashes = verify_solver_database_reuse(
        db_path, zip_paths, EVENT_DAY
    )
    assert reason_after_rebuild is None
    assert current_hashes["DISPATCHLOAD"] == sha256_file(zip_paths["DISPATCHLOAD"])
