import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
import yaml

from pec_lab.data.mms import load_event_tables
from pec_lab.data.nemde import NemdeIntervalData
from pec_lab.domain.provenance import SourceManifest
from pec_lab.domain.time import EventWindow, parse_hhmm
from pec_lab.historical.diagnostics import EventDiagnostics
from pec_lab.historical.interval_selector import SelectionResult
from pec_lab.historical.scenario_builder import _install_frozen_tree, write_scenario_fixture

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
    manifest = SourceManifest(
        event_id="2024-07-28-sa-scarcity",
        parser_version="0.1.0",
        nempy_version="test",
        project_commit=None,
        artifacts=(),
    )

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


def _scenario_inputs(top_candidates: pd.DataFrame | None = None):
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
    selection = SelectionResult(
        selected,
        0.9,
        top_candidates if top_candidates is not None else diagnostics_frame.copy(),
        "test selection",
    )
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
    manifest = SourceManifest(
        event_id="2024-07-28-sa-scarcity",
        parser_version="0.1.0",
        nempy_version="test",
        project_commit=None,
        artifacts=(),
    )
    return window, selection, diagnostics, tables, nemde, manifest


def test_scenario_builder_accepts_an_identical_frozen_rerun(tmp_path: Path):
    window, selection, diagnostics, tables, nemde, manifest = _scenario_inputs()
    first = write_scenario_fixture(
        "2024-07-28-sa-scarcity", window, selection, diagnostics, tables, nemde, manifest, tmp_path
    )

    second = write_scenario_fixture(
        "2024-07-28-sa-scarcity", window, selection, diagnostics, tables, nemde, manifest, tmp_path
    )

    assert second == first
    assert (second / "scenario.yaml").exists()


def test_scenario_builder_rejects_a_conflicting_frozen_rerun(tmp_path: Path):
    window, selection, diagnostics, tables, nemde, manifest = _scenario_inputs()
    folder = write_scenario_fixture(
        "2024-07-28-sa-scarcity", window, selection, diagnostics, tables, nemde, manifest, tmp_path
    )
    conflicting_selection = SelectionResult(
        selection.selected_interval,
        0.8,
        selection.top_candidates,
        "conflicting selection",
    )

    with pytest.raises(FileExistsError, match="Frozen scenario already exists with different bytes"):
        write_scenario_fixture(
            "2024-07-28-sa-scarcity",
            window,
            conflicting_selection,
            diagnostics,
            tables,
            nemde,
            manifest,
            tmp_path,
        )

    assert json.loads((folder / "selection.json").read_text())["reason"] == "test selection"


def test_frozen_tree_rejects_a_directory_only_existing_target(tmp_path: Path):
    staged = tmp_path / "staged"
    target = tmp_path / "target"
    (staged / "historical").mkdir(parents=True)
    (target / "historical").mkdir(parents=True)

    with pytest.raises(FileExistsError, match="Frozen scenario already exists with different bytes"):
        _install_frozen_tree(staged, target)


def test_frozen_rerun_tolerates_model_and_validation_outputs(tmp_path: Path):
    """Downstream model/validation outputs inside a frozen scenario must not
    be treated as freeze conflicts when the freeze path is re-run."""
    window, selection, diagnostics, tables, nemde, manifest = _scenario_inputs()
    folder = write_scenario_fixture(
        "2024-07-28-sa-scarcity", window, selection, diagnostics, tables, nemde, manifest, tmp_path
    )
    model_dir = folder / "model"
    model_dir.mkdir()
    (model_dir / "energy_prices.parquet").write_bytes(b"model output bytes")
    validation_dir = folder / "validation"
    validation_dir.mkdir()
    (validation_dir / "report.json").write_text('{"grade": "A"}\n', encoding="utf-8")

    rerun = write_scenario_fixture(
        "2024-07-28-sa-scarcity", window, selection, diagnostics, tables, nemde, manifest, tmp_path
    )

    assert rerun == folder
    assert (model_dir / "energy_prices.parquet").read_bytes() == b"model output bytes"
    assert (validation_dir / "report.json").read_text(encoding="utf-8") == '{"grade": "A"}\n'
    assert (folder / "scenario.yaml").exists()


def test_frozen_rerun_still_rejects_conflicting_frozen_bytes_alongside_outputs(tmp_path: Path):
    window, selection, diagnostics, tables, nemde, manifest = _scenario_inputs()
    folder = write_scenario_fixture(
        "2024-07-28-sa-scarcity", window, selection, diagnostics, tables, nemde, manifest, tmp_path
    )
    (folder / "model").mkdir()
    (folder / "model" / "energy_prices.parquet").write_bytes(b"model output bytes")
    conflicting_selection = SelectionResult(
        selection.selected_interval,
        0.8,
        selection.top_candidates,
        "conflicting selection",
    )

    with pytest.raises(FileExistsError, match="Frozen scenario already exists with different bytes"):
        write_scenario_fixture(
            "2024-07-28-sa-scarcity",
            window,
            conflicting_selection,
            diagnostics,
            tables,
            nemde,
            manifest,
            tmp_path,
        )


def test_scenario_builder_caps_selection_candidates_at_five(tmp_path: Path):
    candidate_window = EventWindow(date(2024, 7, 28), parse_hhmm("17:00"), parse_hhmm("17:25"))
    window, selection, diagnostics, tables, nemde, manifest = _scenario_inputs(
        pd.DataFrame({"rank": range(6), "interval": candidate_window.intervals()})
    )

    folder = write_scenario_fixture(
        "2024-07-28-sa-scarcity", window, selection, diagnostics, tables, nemde, manifest, tmp_path
    )

    selection_payload = json.loads((folder / "selection.json").read_text())
    assert len(selection_payload["top_candidates"]) == 5
    assert [candidate["rank"] for candidate in selection_payload["top_candidates"]] == list(range(5))
