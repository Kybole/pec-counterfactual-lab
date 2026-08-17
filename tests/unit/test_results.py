from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from pec_lab.domain.results import DispatchResult, HistoricalCaseSource
from pec_lab.domain.time import NEM_TZ


def test_interval_string_renders_nem_wall_time():
    case = HistoricalCaseSource(
        interval=datetime(2024, 7, 28, 20, 10, tzinfo=NEM_TZ),
        xml_cache_dir=Path("x"),
        mms_db_path=Path("m.db"),
    )
    assert case.interval_string() == "2024/07/28 20:10:00"


def test_interval_string_converts_foreign_timezone():
    utc = datetime(2024, 7, 28, 10, 10, tzinfo=timezone.utc)  # == 20:10 NEM
    case = HistoricalCaseSource(
        interval=utc, xml_cache_dir=Path("x"), mms_db_path=Path("m.db")
    )
    assert case.interval_string() == "2024/07/28 20:10:00"


def test_interval_string_naive_treats_as_nem_wall_time():
    naive = datetime(2024, 7, 28, 20, 10)
    case = HistoricalCaseSource(
        interval=naive, xml_cache_dir=Path("x"), mms_db_path=Path("m.db")
    )
    assert case.interval_string() == "2024/07/28 20:10:00"


def test_dispatch_result_is_frozen():
    result = DispatchResult(
        interval=datetime(2024, 7, 28, 20, 10, tzinfo=NEM_TZ),
        energy_prices=pd.DataFrame({"region": ["NSW1"], "price": [100.0]}),
        unit_dispatch=pd.DataFrame(
            {"unit": ["UNIT1"], "service": ["ENERGY"], "dispatch": [50.0]}
        ),
        interconnector_flows=pd.DataFrame(
            {"interconnector": ["VIC1-NSW1"], "flow": [200.0]}
        ),
        region_summary=pd.DataFrame({"region": ["NSW1"], "total_dispatch": [1000.0]}),
        fcas_prices=pd.DataFrame(
            {"region": ["NSW1"], "service": ["RAISE6SEC"], "price": [5.0]}
        ),
        generic_constraint_sets=pd.DataFrame(
            {"set": ["CSET1"], "rhs": [500.0], "type": ["<= "]}
        ),
        solver_name="test",
        over_constrained_rerun=False,
    )
    with pytest.raises(FrozenInstanceError):
        result.solver_name = "other"


def test_historical_case_source_is_frozen():
    case = HistoricalCaseSource(
        interval=datetime(2024, 7, 28, 20, 10, tzinfo=NEM_TZ),
        xml_cache_dir=Path("x"),
        mms_db_path=Path("m.db"),
    )
    with pytest.raises(FrozenInstanceError):
        case.interval = datetime(2024, 7, 29, 20, 10, tzinfo=NEM_TZ)


def test_default_regions_cover_whole_nem():
    case = HistoricalCaseSource(
        interval=datetime(2024, 7, 28, 20, 10, tzinfo=NEM_TZ),
        xml_cache_dir=Path("x"),
        mms_db_path=Path("m.db"),
    )
    assert case.regions == ("QLD1", "NSW1", "VIC1", "SA1", "TAS1")
