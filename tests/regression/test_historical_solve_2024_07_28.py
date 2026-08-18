"""Regression tests for the frozen 2024-07-28 20:10 interval.

Three layers, from cheapest to most expensive:

1. echo identity (offline, committed fixture only): feeding the AEMO
   actuals back through validation as if they were the model grades A with
   perfect metrics — the graded checks cannot fail a perfect
   reconstruction;
2. whole-NEM solve structure (real AEMO archives required): the
   NempyDispatchEngine solves end-to-end and returns a complete result;
3. full-pipeline grade freeze (real AEMO archives required): the solved
   interval validates at the grade and metric levels achieved by Task 8,
   so future changes cannot silently degrade the flagship interval.
"""

from __future__ import annotations

import shutil
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest

from pec_lab.data.catalog import mms_monthly_archive
from pec_lab.data.download import archive_path
from pec_lab.data.mms_db import SOLVER_MMS_TABLES, build_solver_database
from pec_lab.domain.results import DispatchResult, HistoricalCaseSource
from pec_lab.domain.time import NEM_TZ
from pec_lab.engine.nempy_engine import NempyDispatchEngine
from pec_lab.historical.reconstruction import (
    ReconstructionConfig,
    load_model_result,
    reconstruct_historical,
)
from pec_lab.validation import build_validation_evidence, grade_validation


EVENT_DAY = date(2024, 7, 28)
FROZEN_SCENARIO_DIR = Path("scenarios/2024-07-28-sa-scarcity/2010")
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


def _echoed_actuals_result() -> DispatchResult:
    """Rebuild a DispatchResult from the frozen actuals themselves.

    Frames carry no ``dispatch_type`` column, matching the documented
    convention that such frames already follow AEMO's TOTALCLEARED /
    MWFLOW signs. The region summary is derived from TOTALDEMAND and
    NETINTERCHANGE (export-positive), the only balance decomposition the
    actuals table provides.
    """
    actual_dir = FROZEN_SCENARIO_DIR / "actual"
    historical_dir = FROZEN_SCENARIO_DIR / "historical"
    prices = pd.read_parquet(actual_dir / "prices.parquet")
    dispatch = pd.read_parquet(actual_dir / "dispatch.parquet")
    interconnectors = pd.read_parquet(actual_dir / "interconnectors.parquet")
    regions = pd.read_parquet(actual_dir / "regions.parquet")
    constraint_rhs = pd.read_parquet(historical_dir / "constraint_rhs.parquet")
    constraint_type = pd.read_parquet(historical_dir / "constraint_type.parquet")

    region_summary = pd.DataFrame(
        {
            "region": regions["regionid"],
            "dispatch": regions["totaldemand"] + regions["netinterchange"],
            "inflow": -regions["netinterchange"],
            "transmission_losses": 0.0,
            "interconnector_losses": 0.0,
        }
    )
    return DispatchResult(
        interval=datetime(2024, 7, 28, 20, 10, tzinfo=NEM_TZ),
        energy_prices=pd.DataFrame(
            {"region": prices["regionid"], "price": prices["rrp"]}
        ),
        unit_dispatch=pd.DataFrame(
            {
                "unit": dispatch["duid"],
                "service": "energy",
                "dispatch": dispatch["totalcleared"],
            }
        ),
        interconnector_flows=pd.DataFrame(
            {
                "interconnector": interconnectors["interconnectorid"],
                "flow": interconnectors["mwflow"],
            }
        ),
        region_summary=region_summary,
        fcas_prices=pd.DataFrame(),
        generic_constraint_sets=constraint_rhs.merge(
            constraint_type.loc[:, ["set", "type"]], on="set"
        ),
        solver_name="echo",
        over_constrained_rerun=False,
    )


def test_echoed_actuals_validate_at_grade_a_with_perfect_metrics():
    # Identity property: a perfect reconstruction must grade A. If this
    # fails, the validation checks themselves are broken — never adjust the
    # model or the fixture to satisfy it.
    result = _echoed_actuals_result()

    evidence = build_validation_evidence(result, FROZEN_SCENARIO_DIR)
    grade = grade_validation(evidence)

    assert grade.grade == "A"
    m = evidence.metrics
    assert m["duid_mae_mw"] == pytest.approx(0.0)
    assert m["duid_within_tolerance_pct"] == pytest.approx(100.0)
    assert m["max_ic_delta_mw"] == pytest.approx(0.0)
    assert m["max_price_delta"] == pytest.approx(0.0)
    assert m["sa_price_delta_abs"] == pytest.approx(0.0)
    assert m["binding_set_jaccard"] == pytest.approx(1.0)
    assert m["same_mechanism_all"] == pytest.approx(1.0)
    assert m["energy_balance_max_residual_mw"] == pytest.approx(0.0)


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


@pytest.mark.real_aemo
@requires_local_data
def test_full_pipeline_validates_flagship_interval_at_grade_a(
    tmp_path: Path, monkeypatch
):
    """Freeze the Task 8 outcome: reconstruct + validate grades A.

    The frozen fixture is copied to tmp so the committed model/validation
    artifacts are never overwritten by a test run, and the clean-tree guard
    is disabled because a regression run must be executable mid-development;
    the provenance-bearing artifacts are still only produced by the real CLI
    runs, which keep the guard.

    Metric bounds are frozen at the levels achieved by Task 8 (tighter than
    the SPEC 7.2 grading thresholds) so silent degradation fails here first.
    """
    scenario_copy = tmp_path / "2010"
    scenario_copy.mkdir()
    for name in ("scenario.yaml", "source_manifest.json", "selection.json",
                 "diagnostics.parquet"):
        shutil.copy2(FROZEN_SCENARIO_DIR / name, scenario_copy / name)
    for subdir in ("actual", "historical"):
        shutil.copytree(FROZEN_SCENARIO_DIR / subdir, scenario_copy / subdir)
    monkeypatch.setattr(
        "pec_lab.data.manifest.assert_clean_generation_inputs",
        lambda repo_root=None: None,
    )

    model_dir = reconstruct_historical(
        ReconstructionConfig(scenario_dir=scenario_copy)
    )
    result = load_model_result(model_dir)
    evidence = build_validation_evidence(result, scenario_copy)
    grade = grade_validation(evidence)

    assert grade.grade == "A"
    m = evidence.metrics
    assert m["sa_price_actual"] == pytest.approx(12500.44)
    assert m["sa_price_delta_abs"] < 1.0
    assert m["max_price_delta"] < 5.0  # achieved: 0.22 (TAS1)
    assert m["duid_mae_mw"] < 0.5  # achieved: 0.0003
    assert m["duid_within_tolerance_pct"] >= 99.5  # achieved: 100.0
    assert m["max_ic_delta_mw"] < 1.0  # achieved: 0.015
    assert m["binding_set_jaccard"] >= 0.99  # achieved: 1.0
    # Coverage honesty: 3 of the 15 actually-binding sets are evaluable by
    # the energy-only LHS recomputation; the other 12 are FCAS/region-LHS
    # sets disclosed as excluded, not silently dropped.
    assert m["actual_binding_sets_total"] == pytest.approx(15.0)
    assert m["actual_binding_sets_evaluable"] == pytest.approx(3.0)
    assert m["same_mechanism_all"] == pytest.approx(1.0)
