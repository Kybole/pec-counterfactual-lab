from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from pec_lab.domain.results import DispatchResult, HistoricalCaseSource
from pec_lab.domain.time import NEM_TZ
from pec_lab.engine.nempy_engine import (
    NempyDispatchEngine,
    _make_xml_cache_manager,
    _net_interconnector_flows,
)


INTERVAL = datetime(2024, 7, 28, 20, 10, tzinfo=NEM_TZ)
INTERVAL_STRING = "2024/07/28 20:10:00"
# nempy names cache files by market-day interval number: 20:10 is the 194th
# five-minute interval counted from the 04:05 market-day start.
CACHE_FILE_NAME = "NEMSPDOutputs_2024072819400.loaded"


def _case(tmp_path: Path) -> HistoricalCaseSource:
    return HistoricalCaseSource(
        interval=INTERVAL,
        xml_cache_dir=tmp_path / "cache",
        mms_db_path=tmp_path / "mms.db",
    )


def _definitions() -> pd.DataFrame:
    """Interconnector definitions in nempy's get_interconnector_definitions
    shape: regulated interconnectors carry factor 1, MNSP links carry the
    AEMO MNSP_INTERCONNECTOR.LHSFACTOR (BLNKVIC is -1)."""
    return pd.DataFrame(
        {
            "interconnector": ["VIC1-NSW1", "T-V-MNSP1", "T-V-MNSP1"],
            "link": ["VIC1-NSW1", "BLNKTAS", "BLNKVIC"],
            "generic_constraint_factor": [1, 1, -1],
        }
    )


class FakeMarket:
    """Duck-typed stand-in exposing only the SpotMarket getters we consume."""

    def __init__(self) -> None:
        self.energy_prices = pd.DataFrame(
            {"region": ["NSW1", "SA1"], "price": [100.0, 90.0]}
        )
        self.unit_dispatch = pd.DataFrame(
            {"unit": ["UNITA"], "service": ["energy"], "dispatch": [50.0]}
        )
        self.interconnector_flows = pd.DataFrame(
            {
                "interconnector": ["VIC1-NSW1", "T-V-MNSP1", "T-V-MNSP1"],
                "link": ["VIC1-NSW1", "BLNKTAS", "BLNKVIC"],
                "flow": [-120.0, 0.0, 215.2],
                "losses": [-1.5, 0.0, 5.7],
            }
        )
        self.region_summary = pd.DataFrame({"region": ["NSW1"], "dispatch": [50.0]})
        self.fcas_prices = pd.DataFrame(
            {"region": ["NSW1"], "service": ["raise_6s"], "price": [1.5]}
        )

    def get_energy_prices(self) -> pd.DataFrame:
        return self.energy_prices

    def get_unit_dispatch(self) -> pd.DataFrame:
        return self.unit_dispatch

    def get_interconnector_flows(self) -> pd.DataFrame:
        return self.interconnector_flows

    def get_region_dispatch_summary(self) -> pd.DataFrame:
        return self.region_summary

    def get_fcas_prices(self) -> pd.DataFrame:
        return self.fcas_prices


class TestEngineConstruction:
    def test_default_solver_is_cbc(self):
        assert NempyDispatchEngine().solver_name == "CBC"

    def test_custom_solver_name_is_stored(self):
        assert NempyDispatchEngine(solver_name="GUROBI").solver_name == "GUROBI"


class TestMakeXmlCacheManager:
    def test_missing_interval_file_raises_clear_error(self, tmp_path: Path):
        with pytest.raises(FileNotFoundError) as exc_info:
            _make_xml_cache_manager(tmp_path, INTERVAL_STRING)
        message = str(exc_info.value)
        assert INTERVAL_STRING in message
        assert CACHE_FILE_NAME in message

    def test_present_interval_file_returns_manager(self, tmp_path: Path):
        (tmp_path / CACHE_FILE_NAME).write_text("<placeholder/>")
        manager = _make_xml_cache_manager(tmp_path, INTERVAL_STRING)
        assert manager.interval_inputs_in_cache()

    def test_manager_never_downloads_when_file_present(self, tmp_path: Path):
        (tmp_path / CACHE_FILE_NAME).write_text("<placeholder/>")
        manager = _make_xml_cache_manager(tmp_path, INTERVAL_STRING)
        assert Path(manager.get_file_path()) == tmp_path / CACHE_FILE_NAME


class TestNetInterconnectorFlows:
    def test_mnsp_links_net_by_lhsfactor_into_aemo_convention(self):
        # Recorded convention (nempy get_interconnector_definitions for
        # 2024-07-28): BLNKTAS is TAS1->VIC1 with factor +1, BLNKVIC is
        # VIC1->TAS1 with factor -1, so net T-V-MNSP1 flow in the AEMO
        # MWFLOW convention is BLNKTAS - BLNKVIC.
        link_flows = pd.DataFrame(
            {
                "interconnector": ["T-V-MNSP1", "T-V-MNSP1", "VIC1-NSW1"],
                "link": ["BLNKTAS", "BLNKVIC", "VIC1-NSW1"],
                "flow": [0.0, 215.2, 50.0],
                "losses": [0.0, 5.7, 0.06],
            }
        )

        out = _net_interconnector_flows(link_flows, _definitions())
        out = out.set_index("interconnector")

        assert len(out) == 2  # one row per interconnector, unique ids
        assert out.loc["T-V-MNSP1", "flow"] == pytest.approx(-215.2)
        assert out.loc["T-V-MNSP1", "losses"] == pytest.approx(5.7)
        assert out.loc["VIC1-NSW1", "flow"] == pytest.approx(50.0)

    def test_regulated_interconnector_flow_passes_through(self):
        link_flows = pd.DataFrame(
            {
                "interconnector": ["VIC1-NSW1"],
                "link": ["VIC1-NSW1"],
                "flow": [-120.0],
                "losses": [-1.5],
            }
        )

        out = _net_interconnector_flows(link_flows, _definitions())

        assert list(out.columns) == ["interconnector", "flow", "losses"]
        assert out["flow"].iloc[0] == pytest.approx(-120.0)


class TestAssembleResult:
    def test_result_fields_come_from_market_getters(self, tmp_path: Path):
        market = FakeMarket()
        case = _case(tmp_path)
        generic_rhs = pd.DataFrame(
            {"set": ["X_CONSTRAINT"], "rhs": [100.0], "type": ["<="]}
        )
        engine = NempyDispatchEngine()

        result = engine._assemble_result(
            market, case, generic_rhs, _definitions(), over_constrained_rerun=True
        )

        assert isinstance(result, DispatchResult)
        assert result.interval == INTERVAL
        pd.testing.assert_frame_equal(result.energy_prices, market.energy_prices)
        pd.testing.assert_frame_equal(result.unit_dispatch, market.unit_dispatch)
        pd.testing.assert_frame_equal(result.region_summary, market.region_summary)
        pd.testing.assert_frame_equal(result.fcas_prices, market.fcas_prices)
        pd.testing.assert_frame_equal(result.generic_constraint_sets, generic_rhs)
        assert result.solver_name == "CBC"
        assert result.over_constrained_rerun is True

    def test_interconnector_flows_are_netted_per_interconnector(self, tmp_path: Path):
        result = NempyDispatchEngine()._assemble_result(
            FakeMarket(), _case(tmp_path), pd.DataFrame(), _definitions(),
            over_constrained_rerun=False,
        )
        flows = result.interconnector_flows.set_index("interconnector")

        assert flows.index.is_unique
        assert flows.loc["T-V-MNSP1", "flow"] == pytest.approx(-215.2)
        assert flows.loc["VIC1-NSW1", "flow"] == pytest.approx(-120.0)

    def test_solver_name_reflects_engine_configuration(self, tmp_path: Path):
        engine = NempyDispatchEngine(solver_name="GUROBI")
        result = engine._assemble_result(
            FakeMarket(), _case(tmp_path), pd.DataFrame(), _definitions(),
            over_constrained_rerun=False,
        )
        assert result.solver_name == "GUROBI"
        assert result.over_constrained_rerun is False
