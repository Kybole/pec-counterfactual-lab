"""Integration tests for the validate CLI, mirroring the reconstruct CLI
tests: dirty-generation-input rejection plus an offline happy path against a
synthetic frozen scenario with saved model outputs."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from pec_lab.cli.validate import main


def _write_fixture(scenario_dir: Path) -> None:
    """Minimal fixture mirroring the recorded 2024-07-28 20:10 schemas."""
    actual = scenario_dir / "actual"
    historical = scenario_dir / "historical"
    actual.mkdir(parents=True)
    historical.mkdir(parents=True)

    pd.DataFrame(
        {
            "regionid": ["NSW1", "SA1", "VIC1"],
            "rrp": [300.0, 12500.0, 300.0],
            "intervention": [0, 0, 0],
        }
    ).to_parquet(actual / "prices.parquet")
    pd.DataFrame(
        {
            "duid": ["GEN1", "GEN2"],
            "totalcleared": [120.0, 80.0],
            "intervention": [0, 0],
        }
    ).to_parquet(actual / "dispatch.parquet")
    pd.DataFrame(
        {
            "interconnectorid": ["V-S-MNSP1"],
            "mwflow": [150.0],
            "intervention": [0],
        }
    ).to_parquet(actual / "interconnectors.parquet")
    pd.DataFrame(
        {
            "constraintid": ["S_BIND", "S_SLACK"],
            "rhs": [150.0, 400.0],
            "marginalvalue": [-10.0, 0.0],
            "lhs": ["150", "120"],
            "intervention": [0, 0],
        }
    ).to_parquet(actual / "constraints.parquet")
    pd.DataFrame(
        {
            "regionid": ["NSW1", "SA1", "VIC1"],
            "totaldemand": [120.0, 80.0, 0.0],
            "intervention": [0, 0, 0],
        }
    ).to_parquet(actual / "regions.parquet")

    pd.DataFrame(
        {"set": ["S_SLACK"], "unit": ["GEN1"], "service": ["ENOF"], "coefficient": [1.0]}
    ).to_parquet(historical / "constraint_unit_lhs.parquet")
    pd.DataFrame(
        {"set": ["S_BIND"], "interconnector": ["V-S-MNSP1"], "coefficient": [1.0]}
    ).to_parquet(historical / "constraint_interconnector_lhs.parquet")
    pd.DataFrame(
        {"set": [], "region": [], "service": [], "coefficient": []}
    ).to_parquet(historical / "constraint_region_lhs.parquet")
    pd.DataFrame({"set": ["S_BIND", "S_SLACK"], "rhs": [150.0, 400.0]}).to_parquet(
        historical / "constraint_rhs.parquet"
    )
    pd.DataFrame(
        {"set": ["S_BIND", "S_SLACK"], "type": ["LE", "LE"], "cost": [1e6, 1e6]}
    ).to_parquet(historical / "constraint_type.parquet")

    price_bids = pd.DataFrame(
        {
            "DUID": ["GEN1", "GEN2"],
            "BIDTYPE": ["ENERGY", "ENERGY"],
            "DIRECTION": ["GENERATOR", "GENERATOR"],
            **{f"PRICEBAND{i}": [0.0, 0.0] for i in range(1, 11)},
        }
    )
    price_bids.loc[0, "PRICEBAND1"] = 50.0
    price_bids.loc[0, "PRICEBAND2"] = 300.0
    price_bids.loc[1, "PRICEBAND1"] = 20.0
    price_bids.loc[1, "PRICEBAND2"] = 12500.0
    price_bids.to_parquet(historical / "energy_price_bids.parquet")

    volume_bids = pd.DataFrame(
        {
            "DUID": ["GEN1", "GEN2"],
            "BIDTYPE": ["ENERGY", "ENERGY"],
            "DIRECTION": ["GENERATOR", "GENERATOR"],
            "MAXAVAIL": [150.0, 100.0],
            **{f"BANDAVAIL{i}": [0.0, 0.0] for i in range(1, 11)},
        }
    )
    volume_bids.loc[0, "BANDAVAIL1"] = 100.0
    volume_bids.loc[0, "BANDAVAIL2"] = 50.0
    volume_bids.loc[1, "BANDAVAIL1"] = 60.0
    volume_bids.loc[1, "BANDAVAIL2"] = 40.0
    volume_bids.to_parquet(historical / "energy_volume_bids.parquet")


def _write_model_outputs(scenario_dir: Path) -> None:
    """Saved model outputs perfectly reproducing the fixture actuals."""
    model = scenario_dir / "model"
    model.mkdir()
    pd.DataFrame(
        {"region": ["NSW1", "SA1", "VIC1"], "price": [300.0, 12500.0, 300.0]}
    ).to_parquet(model / "energy_prices.parquet", index=False)
    pd.DataFrame(
        {
            "unit": ["GEN1", "GEN2"],
            "service": ["energy", "energy"],
            "dispatch": [120.0, 80.0],
        }
    ).to_parquet(model / "unit_dispatch.parquet", index=False)
    pd.DataFrame(
        {"interconnector": ["V-S-MNSP1"], "flow": [150.0]}
    ).to_parquet(model / "interconnector_flows.parquet", index=False)
    pd.DataFrame(
        {
            "region": ["NSW1", "SA1", "VIC1"],
            "dispatch": [120.0, 80.0, 0.0],
            "inflow": [0.0, 0.0, 0.0],
            "transmission_losses": [0.0, 0.0, 0.0],
            "interconnector_losses": [0.0, 0.0, 0.0],
        }
    ).to_parquet(model / "region_summary.parquet", index=False)
    pd.DataFrame(
        {"region": ["SA1"], "service": ["raise_6s"], "price": [1.0]}
    ).to_parquet(model / "fcas_prices.parquet", index=False)
    pd.DataFrame(
        {"set": ["S_BIND", "S_SLACK"], "rhs": [150.0, 400.0], "type": ["LE", "LE"]}
    ).to_parquet(model / "generic_constraint_sets.parquet", index=False)
    (model / "solve_metadata.json").write_text(
        json.dumps(
            {
                "interval": "2024/07/28 20:10:00",
                "solver_name": "fake-solver",
                "nempy_version": "3.0.3",
                "over_constrained_rerun": False,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def test_cli_rejects_dirty_generation_inputs_before_validating(
    tmp_path: Path, monkeypatch
):
    def reject_dirty_inputs():
        raise RuntimeError("Cannot freeze with dirty generation inputs")

    def validation_must_not_start(*args, **kwargs):
        raise AssertionError("dirty generation inputs must fail before validation")

    monkeypatch.setattr(
        "pec_lab.cli.validate.assert_clean_generation_inputs", reject_dirty_inputs
    )
    monkeypatch.setattr(
        "pec_lab.cli.validate.load_model_result", validation_must_not_start
    )
    monkeypatch.setattr(
        sys, "argv", ["validate", "--scenario", str(tmp_path / "scenario")]
    )

    with pytest.raises(RuntimeError, match="dirty generation inputs"):
        main()


def test_cli_validates_saved_model_outputs_and_writes_graded_report(
    tmp_path: Path, monkeypatch, capsys
):
    scenario_dir = tmp_path / "scenarios" / "2024-07-28-sa-scarcity" / "2010"
    _write_fixture(scenario_dir)
    _write_model_outputs(scenario_dir)

    monkeypatch.setattr(
        "pec_lab.cli.validate.assert_clean_generation_inputs", lambda: None
    )
    monkeypatch.setattr(
        "pec_lab.validation.report.generation_code_commit", lambda: "testcommit"
    )
    monkeypatch.setattr(sys, "argv", ["validate", "--scenario", str(scenario_dir)])

    assert main() == 0

    report_path = scenario_dir / "validation" / "report.json"
    assert report_path.exists()
    assert (scenario_dir / "validation" / "report.html").exists()
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert payload["grade"] == "A"
    assert payload["provenance"]["project_commit"] == "testcommit"
    assert payload["provenance"]["nempy_version"] == "3.0.3"
    output = capsys.readouterr().out
    assert "Grade A" in output
    assert str(scenario_dir / "validation") in output
