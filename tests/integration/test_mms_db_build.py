from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest
from nempy.historical_inputs import mms_db as nempy_mms_db

from pec_lab.data.catalog import mms_monthly_archive
from pec_lab.data.download import archive_path
from pec_lab.data.mms_db import SOLVER_MMS_TABLES, build_solver_database


EVENT_DAY = date(2024, 7, 28)
INTERVAL = "2024/07/28 20:10:00"
RAW_ROOT = Path("data/raw")
REAL_ZIP_PATHS = {
    table_name: archive_path(
        mms_monthly_archive(table_name, EVENT_DAY.year, EVENT_DAY.month),
        RAW_ROOT,
    )
    for table_name in SOLVER_MMS_TABLES
}
requires_local_archives = pytest.mark.skipif(
    not all(path.exists() for path in REAL_ZIP_PATHS.values()),
    reason="local July 2024 AEMO MMSDM archives not present",
)


@pytest.mark.real_aemo
@requires_local_archives
def test_real_solver_database_is_readable_through_all_nempy_getters(tmp_path: Path):
    db_path = build_solver_database(
        REAL_ZIP_PATHS,
        tmp_path / "mms.db",
        EVENT_DAY,
    )

    connection = sqlite3.connect(str(db_path))
    manager = nempy_mms_db.DBManager(connection=connection)
    try:
        results = {
            "DISPATCHREGIONSUM": manager.DISPATCHREGIONSUM.get_data(INTERVAL),
            "DISPATCHLOAD": manager.DISPATCHLOAD.get_data(INTERVAL),
            "DUDETAILSUMMARY": manager.DUDETAILSUMMARY.get_data(INTERVAL),
            "INTERCONNECTOR": manager.INTERCONNECTOR.get_data(),
            "INTERCONNECTORCONSTRAINT": manager.INTERCONNECTORCONSTRAINT.get_data(
                INTERVAL
            ),
            "LOSSMODEL": manager.LOSSMODEL.get_data(INTERVAL),
            "LOSSFACTORMODEL": manager.LOSSFACTORMODEL.get_data(INTERVAL),
            "MNSP_INTERCONNECTOR": manager.MNSP_INTERCONNECTOR.get_data(INTERVAL),
        }
        assert {
            table_name for table_name, frame in results.items() if frame.empty
        } == set()
    finally:
        connection.close()
