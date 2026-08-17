"""Real-data regression test: solve the frozen 2024-07-28 20:10 interval.

Proves the NempyDispatchEngine pipeline solves end-to-end on real AEMO
inputs and returns a complete whole-NEM result. Price closeness to AEMO
is deliberately NOT asserted here; that is validation's job (Task 6/8).
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest

from pec_lab.data.catalog import mms_monthly_archive
from pec_lab.data.download import archive_path
from pec_lab.data.mms_db import SOLVER_MMS_TABLES, build_solver_database
from pec_lab.domain.results import HistoricalCaseSource
from pec_lab.domain.time import NEM_TZ
from pec_lab.engine.nempy_engine import NempyDispatchEngine


EVENT_DAY = date(2024, 7, 28)
XML_CACHE_DIR = Path("data/cache/nemde/2024-07-28")
INTERVAL_CACHE_FILE = XML_CACHE_DIR / "NEMSPDOutputs_2024072819400.loaded"
RAW_ROOT = Path("data/raw")
REAL_ZIP_PATHS = {
    table_name: archive_path(
        mms_monthly_archive(table_name, EVENT_DAY.year, EVENT_DAY.month),
        RAW_ROOT,
    )
    for table_name in SOLVER_MMS_TABLES
}
requires_local_data = pytest.mark.skipif(
    not (
        all(path.exists() for path in REAL_ZIP_PATHS.values())
        and INTERVAL_CACHE_FILE.exists()
    ),
    reason=(
        "local July 2024 AEMO MMSDM archives or the 2024-07-28 NEMDE XML "
        "cache are not present"
    ),
)


@pytest.mark.real_aemo
@requires_local_data
def test_solve_selected_interval_returns_whole_nem_result(tmp_path: Path):
    db = build_solver_database(REAL_ZIP_PATHS, tmp_path / "mms.db", EVENT_DAY)
    case = HistoricalCaseSource(
        interval=datetime(2024, 7, 28, 20, 10, tzinfo=NEM_TZ),
        xml_cache_dir=XML_CACHE_DIR,
        mms_db_path=db,
    )

    result = NempyDispatchEngine().solve_historical(case)

    assert set(result.energy_prices["region"]) == {
        "QLD1",
        "NSW1",
        "VIC1",
        "SA1",
        "TAS1",
    }
    assert not result.unit_dispatch.empty
    assert not result.interconnector_flows.empty
    assert (result.energy_prices["price"] > -1001).all()
