import json
from datetime import date
from pathlib import Path

import pandas as pd
import yaml

from pec_lab.data.mms import load_event_tables
from pec_lab.data.nemde import NemdeIntervalData
from pec_lab.domain.provenance import SourceManifest
from pec_lab.domain.time import EventWindow, parse_hhmm
from pec_lab.historical.diagnostics import EventDiagnostics
from pec_lab.historical.interval_selector import SelectionResult
from pec_lab.historical.scenario_builder import write_scenario_fixture

FIXTURES = Path("tests/fixtures/mms")


def test_scenario_builder_writes_compact_selected_interval_fixture(tmp_path: Path):
    window = EventWindow(date(2024, 7, 28), parse_hhmm("17:00"), parse_hhmm("17:05"))
    paths = {
        "DISPATCHPRICE": FIXTURES / "sample_dispatchprice.zip",
        "DISPATCHINTERCONNECTORRES": FIXTURES / "sample_dispatchinterconnectorres.zip",
        "DISPATCHCONSTRAINT": FIXTURES / "sample_dispatchconstraint.zip",
        "DISPATCHLOAD": FIXTURES / "sample_dispatchload.zip",
        "DISPATCHREGIONSUM": FIXTURES / "sample_dispatchregionsum.zip",
        "DUDETAILSUMMARY": FIXTURES / "sample_dudetailsummary.zip",
        "INTERCONNECTOR": FIXTURES / "sample_interconnector.zip",
    }
    tables = load_event_tables(paths, window)
    selected = window.intervals()[0]
    diagnostics_frame = pd.DataFrame({"interval": [selected], "sa_rrp": [10000.0], "diagnostic_score": [0.9]})
    diagnostics = EventDiagnostics(diagnostics_frame)
    selection = SelectionResult(selected, 0.9, diagnostics_frame.copy(), "test selection")
    nemde = NemdeIntervalData(
        interval=selected,
        price_bids=pd.DataFrame({"DUID": ["SAGEN1"], "BIDTYPE": ["ENERGY"], "PRICEBAND1": [100.0]}),
        volume_bids=pd.DataFrame({"DUID": ["SAGEN1"], "BIDTYPE": ["ENERGY"], "BANDAVAIL1": [100.0]}),
        initial_conditions=pd.DataFrame({"DUID": ["SAGEN1"], "INITIALMW": [80.0]}),
        uigf=pd.DataFrame(),
        constraint_rhs=pd.DataFrame({"set": ["H_TEST"], "rhs": [50.0]}),
        constraint_type=pd.DataFrame({"set": ["H_TEST"], "type": ["LE"], "cost": [1.0]}),
        constraint_unit_lhs=pd.DataFrame(),
        constraint_interconnector_lhs=pd.DataFrame(),
        constraint_region_lhs=pd.DataFrame(),
    )
    manifest = SourceManifest("2024-07-28-sa-scarcity", "0.1.0", None, ())

    folder = write_scenario_fixture(
        "2024-07-28-sa-scarcity", window, selection, diagnostics, tables, nemde, manifest, tmp_path
    )

    assert folder.name == "1700"
    scenario = yaml.safe_load((folder / "scenario.yaml").read_text(encoding="utf-8"))
    assert scenario["selected_interval"] == "2024-07-28T17:00:00+10:00"
    assert scenario["historical_solver_status"] == "not_run"
    assert scenario["pec_counterfactual_status"] == "not_run"
    assert (folder / "source_manifest.json").exists()
    assert (folder / "selection.json").exists()
    assert (folder / "diagnostics.parquet").exists()
    assert (folder / "historical" / "energy_price_bids.parquet").exists()
    assert (folder / "actual" / "prices.parquet").exists()
    selection_payload = json.loads((folder / "selection.json").read_text())
    assert selection_payload["selector_version"] == "v1"
    assert selection_payload["selected_interval"] == "2024-07-28T17:00:00+10:00"
