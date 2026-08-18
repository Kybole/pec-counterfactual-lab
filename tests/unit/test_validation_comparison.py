"""Unit tests for the validation comparison layer.

All frames are small synthetic inputs that mirror the recorded schemas of
``scenarios/2024-07-28-sa-scarcity/2010`` (lower-case AEMO column names under
``actual/``, upper-case bid column names under ``historical/``).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from pec_lab.domain.results import DispatchResult
from pec_lab.domain.time import NEM_TZ
from pec_lab.validation.comparison import (
    ValidationEvidence,
    analyse_marginal_mechanism,
    build_validation_evidence,
    compare_binding_constraints,
    compare_dispatch,
    compare_interconnectors,
    compare_prices,
    compute_energy_balance,
)


# ---------------------------------------------------------------------------
# compare_prices
# ---------------------------------------------------------------------------


def test_compare_prices_reports_delta_per_region():
    model = pd.DataFrame({"region": ["NSW1", "SA1"], "price": [300.0, 12400.0]})
    actual = pd.DataFrame({"regionid": ["NSW1", "SA1"], "rrp": [299.99, 12500.44]})

    out = compare_prices(model, actual)

    assert list(out.columns) == ["region", "actual_rrp", "model_price", "delta"]
    sa = out[out["region"] == "SA1"].iloc[0]
    assert sa["actual_rrp"] == pytest.approx(12500.44)
    assert sa["model_price"] == pytest.approx(12400.0)
    assert sa["delta"] == pytest.approx(-100.44)


# ---------------------------------------------------------------------------
# compare_dispatch
# ---------------------------------------------------------------------------


def test_compare_dispatch_flags_tolerance_max_of_abs_and_relative():
    # tolerance = max(5 MW, 2% of actual)  [SPEC section 7.2]
    model = pd.DataFrame(
        {
            "unit": ["A", "B", "C"],
            "service": ["energy", "energy", "energy"],
            "dispatch": [103.0, 409.0, 4.0],
        }
    )
    actual = pd.DataFrame({"duid": ["A", "B", "C"], "totalcleared": [100.0, 400.0, 0.0]})

    out = compare_dispatch(model, actual)
    out = out.set_index("duid")

    # A: delta 3 <= max(5, 2) -> within
    assert bool(out.loc["A", "within_tolerance"]) is True
    # B: delta 9 > max(5, 8) -> outside
    assert bool(out.loc["B", "within_tolerance"]) is False
    # C: delta 4 <= max(5, 0) -> within
    assert bool(out.loc["C", "within_tolerance"]) is True
    assert out.loc["B", "delta"] == pytest.approx(9.0)


def test_compare_dispatch_uses_energy_service_only():
    model = pd.DataFrame(
        {
            "unit": ["A", "A"],
            "service": ["energy", "raise_6s"],
            "dispatch": [100.0, 30.0],
        }
    )
    actual = pd.DataFrame({"duid": ["A"], "totalcleared": [100.0]})

    out = compare_dispatch(model, actual)

    assert out.loc[out["duid"] == "A", "model_mw"].iloc[0] == pytest.approx(100.0)


def test_compare_dispatch_nets_bidirectional_units_by_dispatch_type():
    # A bidirectional unit's TOTALCLEARED is net MW (generation positive),
    # so a model frame carrying separate generator/load energy rows must be
    # netted, not gross-summed (gross 5 + 30 = 35 vs correct net -25).
    model = pd.DataFrame(
        {
            "unit": ["BDU1", "BDU1"],
            "dispatch_type": ["generator", "load"],
            "service": ["energy", "energy"],
            "dispatch": [5.0, 30.0],
        }
    )
    actual = pd.DataFrame({"duid": ["BDU1"], "totalcleared": [-25.0]})

    out = compare_dispatch(model, actual).set_index("duid")

    assert out.loc["BDU1", "model_mw"] == pytest.approx(-25.0)
    assert out.loc["BDU1", "delta"] == pytest.approx(0.0)
    assert bool(out.loc["BDU1", "within_tolerance"]) is True


def test_compare_dispatch_keeps_pure_load_consumption_positive():
    # Recorded fixture fact (GANNBL1): a load-only DUID's TOTALCLEARED is
    # positive consumption, matching the model's load-side dispatch sign.
    model = pd.DataFrame(
        {
            "unit": ["LOAD1", "GEN1"],
            "dispatch_type": ["load", "generator"],
            "service": ["energy", "energy"],
            "dispatch": [25.0, 100.0],
        }
    )
    actual = pd.DataFrame(
        {"duid": ["LOAD1", "GEN1"], "totalcleared": [25.0, 100.0]}
    )

    out = compare_dispatch(model, actual).set_index("duid")

    assert out.loc["LOAD1", "model_mw"] == pytest.approx(25.0)
    assert out.loc["GEN1", "model_mw"] == pytest.approx(100.0)
    assert bool(out.loc["LOAD1", "within_tolerance"]) is True


def test_compare_dispatch_treats_missing_model_unit_as_zero():
    model = pd.DataFrame({"unit": ["A"], "service": ["energy"], "dispatch": [10.0]})
    actual = pd.DataFrame({"duid": ["A", "B"], "totalcleared": [10.0, 50.0]})

    out = compare_dispatch(model, actual).set_index("duid")

    assert out.loc["B", "model_mw"] == pytest.approx(0.0)
    assert bool(out.loc["B", "within_tolerance"]) is False


# ---------------------------------------------------------------------------
# compare_interconnectors
# ---------------------------------------------------------------------------


def test_compare_interconnectors_reports_delta():
    model = pd.DataFrame({"interconnector": ["V-S-MNSP1", "VIC1-NSW1"], "flow": [165.0, -400.0]})
    actual = pd.DataFrame(
        {"interconnectorid": ["V-S-MNSP1", "VIC1-NSW1"], "mwflow": [169.51897, -395.0]}
    )

    out = compare_interconnectors(model, actual)

    assert list(out.columns) == ["id", "actual_flow", "model_flow", "delta"]
    row = out[out["id"] == "V-S-MNSP1"].iloc[0]
    assert row["delta"] == pytest.approx(165.0 - 169.51897)


# ---------------------------------------------------------------------------
# compare_binding_constraints
# ---------------------------------------------------------------------------


def _constraint_tables():
    unit_lhs = pd.DataFrame(
        {
            "set": ["S_BIND", "S_SLACK", "S_REGION", "S_FCAS"],
            "unit": ["A", "A", "A", "A"],
            "service": ["ENOF", "ENOF", "ENOF", "R6SE"],
            "coefficient": [1.0, 1.0, 1.0, 1.0],
        }
    )
    ic_lhs = pd.DataFrame(
        {"set": ["S_IC"], "interconnector": ["V-S-MNSP1"], "coefficient": [1.0]}
    )
    region_lhs = pd.DataFrame(
        {"set": ["S_REGION"], "region": ["NSW1"], "service": ["R6SE"], "coefficient": [1.0]}
    )
    rhs = pd.DataFrame(
        {
            "set": ["S_BIND", "S_SLACK", "S_REGION", "S_IC", "S_FCAS"],
            "rhs": [100.0, 200.0, 50.0, 150.0, 30.0],
        }
    )
    ctype = pd.DataFrame(
        {
            "set": ["S_BIND", "S_SLACK", "S_REGION", "S_IC", "S_FCAS"],
            "type": ["LE", "LE", "LE", "GE", "LE"],
            "cost": [1.0e6] * 5,
        }
    )
    return unit_lhs, ic_lhs, region_lhs, rhs, ctype


def test_compare_binding_constraints_slack_and_actual_marginal_value():
    unit_lhs, ic_lhs, region_lhs, rhs, ctype = _constraint_tables()
    model_dispatch = pd.DataFrame(
        {"unit": ["A"], "service": ["energy"], "dispatch": [100.0]}
    )
    model_flows = pd.DataFrame({"interconnector": ["V-S-MNSP1"], "flow": [150.0]})
    actual_constraints = pd.DataFrame(
        {
            "constraintid": ["S_BIND", "S_SLACK", "S_REGION", "S_IC", "S_FCAS"],
            "rhs": [100.0, 200.0, 50.0, 150.0, 30.0],
            "marginalvalue": [-55.0, 0.0, -1.0, 20.0, 0.0],
        }
    )

    out = compare_binding_constraints(
        model_dispatch, model_flows, actual_constraints, unit_lhs, ic_lhs, region_lhs, rhs, ctype
    )
    out = out.set_index("set")

    # non-evaluable sets are kept with evaluable=False (honest coverage
    # disclosure) but never flagged as model binding
    assert bool(out.loc["S_REGION", "evaluable"]) is False
    assert bool(out.loc["S_REGION", "model_binding"]) is False
    assert bool(out.loc["S_REGION", "actual_binding"]) is True
    assert bool(out.loc["S_FCAS", "evaluable"]) is False
    assert bool(out.loc["S_FCAS", "model_binding"]) is False

    # LE with lhs == rhs -> model binding; actual marginalvalue != 0 -> actual binding
    assert bool(out.loc["S_BIND", "evaluable"]) is True
    assert bool(out.loc["S_BIND", "model_binding"]) is True
    assert bool(out.loc["S_BIND", "actual_binding"]) is True

    # LE with lhs 100 < rhs 200 -> slack -> not binding either side
    assert bool(out.loc["S_SLACK", "model_binding"]) is False
    assert bool(out.loc["S_SLACK", "actual_binding"]) is False

    # GE with lhs == rhs -> binding, actual marginalvalue != 0 -> binding
    assert bool(out.loc["S_IC", "model_binding"]) is True
    assert bool(out.loc["S_IC", "actual_binding"]) is True

    assert out.loc["S_BIND", "rhs"] == pytest.approx(100.0)


def _bdu_constraint_tables(rhs_value: float):
    unit_lhs = pd.DataFrame(
        {"set": ["S_BDU"], "unit": ["BDU1"], "service": ["BDOF"], "coefficient": [1.0]}
    )
    ic_lhs = pd.DataFrame({"set": [], "interconnector": [], "coefficient": []})
    region_lhs = pd.DataFrame({"set": [], "region": [], "service": [], "coefficient": []})
    rhs = pd.DataFrame({"set": ["S_BDU"], "rhs": [rhs_value]})
    ctype = pd.DataFrame({"set": ["S_BDU"], "type": ["LE"], "cost": [1e6]})
    return unit_lhs, ic_lhs, region_lhs, rhs, ctype


def test_bdof_set_is_evaluable_and_uses_net_generator_minus_load_dispatch():
    # Verified convention (fixture V^^SML_NIL_3 + nempy variable_ids.bids):
    # a BDOF LHS term applies coefficient x net MW, where net = generator
    # dispatch - load dispatch (generation positive). Net 15 - 5 = 10 == rhs
    # -> binding.
    unit_lhs, ic_lhs, region_lhs, rhs, ctype = _bdu_constraint_tables(10.0)
    model_dispatch = pd.DataFrame(
        {
            "unit": ["BDU1", "BDU1"],
            "dispatch_type": ["generator", "load"],
            "service": ["energy", "energy"],
            "dispatch": [15.0, 5.0],
        }
    )
    model_flows = pd.DataFrame({"interconnector": [], "flow": []})
    actual_constraints = pd.DataFrame(
        {"constraintid": ["S_BDU"], "rhs": [10.0], "marginalvalue": [-100.0], "lhs": ["10"]}
    )

    out = compare_binding_constraints(
        model_dispatch, model_flows, actual_constraints, unit_lhs, ic_lhs, region_lhs, rhs, ctype
    )
    row = out.set_index("set").loc["S_BDU"]

    assert bool(row["evaluable"]) is True
    assert bool(row["model_binding"]) is True
    assert bool(row["actual_binding"]) is True


def test_bdof_net_not_gross_sum_of_both_sides():
    # Gross gen+load (15 + 5 = 20) would exceed rhs 15 and wrongly flag
    # binding; the correct net (15 - 5 = 10) leaves 5 MW slack.
    unit_lhs, ic_lhs, region_lhs, rhs, ctype = _bdu_constraint_tables(15.0)
    model_dispatch = pd.DataFrame(
        {
            "unit": ["BDU1", "BDU1"],
            "dispatch_type": ["generator", "load"],
            "service": ["energy", "energy"],
            "dispatch": [15.0, 5.0],
        }
    )
    model_flows = pd.DataFrame({"interconnector": [], "flow": []})
    actual_constraints = pd.DataFrame(
        {"constraintid": ["S_BDU"], "rhs": [15.0], "marginalvalue": [0.0], "lhs": ["10"]}
    )

    out = compare_binding_constraints(
        model_dispatch, model_flows, actual_constraints, unit_lhs, ic_lhs, region_lhs, rhs, ctype
    )
    row = out.set_index("set").loc["S_BDU"]

    assert bool(row["model_binding"]) is False


def test_bdof_without_dispatch_type_column_treats_dispatch_as_net():
    # Frames without a dispatch_type column (e.g. actuals echoed back as a
    # model) carry TOTALCLEARED-convention net MW for bidirectional units.
    unit_lhs, ic_lhs, region_lhs, rhs, ctype = _bdu_constraint_tables(10.0)
    model_dispatch = pd.DataFrame(
        {"unit": ["BDU1"], "service": ["energy"], "dispatch": [10.0]}
    )
    model_flows = pd.DataFrame({"interconnector": [], "flow": []})
    actual_constraints = pd.DataFrame(
        {"constraintid": ["S_BDU"], "rhs": [10.0], "marginalvalue": [-100.0], "lhs": ["10"]}
    )

    out = compare_binding_constraints(
        model_dispatch, model_flows, actual_constraints, unit_lhs, ic_lhs, region_lhs, rhs, ctype
    )
    row = out.set_index("set").loc["S_BDU"]

    assert bool(row["evaluable"]) is True
    assert bool(row["model_binding"]) is True


def test_ldof_with_dispatch_type_uses_load_side_consumption():
    # LDOF terms apply to a load DUID's consumption MW (positive), matching
    # the AEMO convention where TOTALCLEARED for a load is positive; a
    # generator-side row of the same name must not contribute.
    unit_lhs = pd.DataFrame(
        {"set": ["S_LOAD"], "unit": ["LOAD1"], "service": ["LDOF"], "coefficient": [1.0]}
    )
    ic_lhs = pd.DataFrame({"set": [], "interconnector": [], "coefficient": []})
    region_lhs = pd.DataFrame({"set": [], "region": [], "service": [], "coefficient": []})
    rhs = pd.DataFrame({"set": ["S_LOAD"], "rhs": [25.0]})
    ctype = pd.DataFrame({"set": ["S_LOAD"], "type": ["LE"], "cost": [1e6]})
    model_dispatch = pd.DataFrame(
        {
            "unit": ["LOAD1"],
            "dispatch_type": ["load"],
            "service": ["energy"],
            "dispatch": [25.0],
        }
    )
    model_flows = pd.DataFrame({"interconnector": [], "flow": []})
    actual_constraints = pd.DataFrame(
        {"constraintid": ["S_LOAD"], "rhs": [25.0], "marginalvalue": [-5.0], "lhs": ["25"]}
    )

    out = compare_binding_constraints(
        model_dispatch, model_flows, actual_constraints, unit_lhs, ic_lhs, region_lhs, rhs, ctype
    )
    row = out.set_index("set").loc["S_LOAD"]

    assert bool(row["evaluable"]) is True
    assert bool(row["model_binding"]) is True


def test_binding_degenerate_at_limit_with_zero_marginal_value_is_flagged():
    # Recorded fixture fact: hold-at-zero caps (e.g. S_TIBG1_ZERO, rhs 0.0001)
    # sit exactly at their limit in the actuals with MARGINALVALUE == 0.
    # A model reproducing that state is agreement, not disagreement, so the
    # row is flagged degenerate and excluded from the Jaccard metric.
    unit_lhs = pd.DataFrame(
        {"set": ["S_ZERO"], "unit": ["A"], "service": ["ENOF"], "coefficient": [1.0]}
    )
    ic_lhs = pd.DataFrame({"set": [], "interconnector": [], "coefficient": []})
    region_lhs = pd.DataFrame({"set": [], "region": [], "service": [], "coefficient": []})
    rhs = pd.DataFrame({"set": ["S_ZERO"], "rhs": [0.0001]})
    ctype = pd.DataFrame({"set": ["S_ZERO"], "type": ["LE"], "cost": [1e6]})
    model_dispatch = pd.DataFrame({"unit": ["A"], "service": ["energy"], "dispatch": [0.0]})
    model_flows = pd.DataFrame({"interconnector": [], "flow": []})
    actual_constraints = pd.DataFrame(
        {
            "constraintid": ["S_ZERO"],
            "rhs": [0.0001],
            "marginalvalue": [0.0],
            "lhs": ["0"],  # object dtype in the real fixture
        }
    )

    out = compare_binding_constraints(
        model_dispatch, model_flows, actual_constraints, unit_lhs, ic_lhs, region_lhs, rhs, ctype
    )
    row = out.set_index("set").loc["S_ZERO"]

    assert bool(row["model_binding"]) is True
    assert bool(row["actual_binding"]) is False
    assert bool(row["degenerate"]) is True


def test_metrics_jaccard_ignores_degenerate_binding_rows():
    from pec_lab.validation.comparison import compute_metrics

    price_comparison = pd.DataFrame(
        {
            "region": ["NSW1", "SA1", "VIC1"],
            "actual_rrp": [300.0, 12500.0, 300.0],
            "model_price": [300.0, 12500.0, 300.0],
            "delta": [0.0, 0.0, 0.0],
        }
    )
    dispatch_comparison = pd.DataFrame(
        {
            "duid": ["A"],
            "actual_mw": [100.0],
            "model_mw": [100.0],
            "delta": [0.0],
            "within_tolerance": [True],
        }
    )
    interconnector_comparison = pd.DataFrame(
        {"id": ["V-S-MNSP1"], "actual_flow": [150.0], "model_flow": [150.0], "delta": [0.0]}
    )
    constraint_comparison = pd.DataFrame(
        {
            "set": ["S_BIND", "S_ZERO"],
            "actual_binding": [True, False],
            "model_binding": [True, True],
            "rhs": [100.0, 0.0001],
            "degenerate": [False, True],
        }
    )
    energy_balance = pd.DataFrame(
        {
            "region": ["NSW1"],
            "generation": [100.0],
            "demand": [100.0],
            "net_import": [0.0],
            "residual": [0.0],
        }
    )
    marginal_analysis = pd.DataFrame(
        {
            "region": ["NSW1", "SA1", "VIC1"],
            "actual_marginal_band_price_match": [True, True, True],
            "model_marginal_band_price_match": [True, True, True],
            "same_mechanism": [True, True, True],
        }
    )

    metrics = compute_metrics(
        price_comparison,
        dispatch_comparison,
        interconnector_comparison,
        constraint_comparison,
        energy_balance,
        marginal_analysis,
    )

    assert metrics["binding_set_jaccard"] == pytest.approx(1.0)


def test_metrics_report_binding_coverage_over_non_evaluable_sets():
    # An actually-binding set that the model cannot evaluate must not
    # silently vanish: the Jaccard stays over evaluable sets, but the
    # coverage metrics disclose how many binding sets were excluded.
    constraint_comparison = pd.DataFrame(
        {
            "set": ["S_BIND", "S_FCAS_BIND", "S_SLACK"],
            "actual_binding": [True, True, False],
            "model_binding": [True, False, False],
            "rhs": [100.0, 30.0, 200.0],
            "degenerate": [False, False, False],
            "evaluable": [True, False, True],
        }
    )
    price_comparison = pd.DataFrame(
        {
            "region": ["SA1"],
            "actual_rrp": [12500.0],
            "model_price": [12500.0],
            "delta": [0.0],
        }
    )
    dispatch_comparison = pd.DataFrame(
        {
            "duid": ["A"],
            "actual_mw": [100.0],
            "model_mw": [100.0],
            "delta": [0.0],
            "within_tolerance": [True],
        }
    )
    interconnector_comparison = pd.DataFrame(
        {"id": ["V-S-MNSP1"], "actual_flow": [150.0], "model_flow": [150.0], "delta": [0.0]}
    )
    energy_balance = pd.DataFrame(
        {
            "region": ["SA1"],
            "generation": [100.0],
            "demand": [100.0],
            "net_import": [0.0],
            "residual": [0.0],
        }
    )
    marginal_analysis = pd.DataFrame(
        {
            "region": ["SA1"],
            "actual_marginal_band_price_match": [True],
            "model_marginal_band_price_match": [True],
            "same_mechanism": [True],
        }
    )

    from pec_lab.validation.comparison import compute_metrics

    metrics = compute_metrics(
        price_comparison,
        dispatch_comparison,
        interconnector_comparison,
        constraint_comparison,
        energy_balance,
        marginal_analysis,
    )

    assert metrics["actual_binding_sets_total"] == pytest.approx(2.0)
    assert metrics["actual_binding_sets_evaluable"] == pytest.approx(1.0)
    assert metrics["actual_binding_sets_excluded"] == pytest.approx(1.0)
    # the excluded binding set must not degrade the Jaccard over evaluable sets
    assert metrics["binding_set_jaccard"] == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# compute_energy_balance
# ---------------------------------------------------------------------------


def test_energy_balance_residual_zero_when_reconciled():
    region_summary = pd.DataFrame(
        {
            "region": ["NSW1"],
            "dispatch": [900.0],
            "inflow": [105.0],
            "transmission_losses": [0.0],
            "interconnector_losses": [5.0],
        }
    )
    actual_regions = pd.DataFrame({"regionid": ["NSW1"], "totaldemand": [1000.0]})

    out = compute_energy_balance(region_summary, actual_regions)

    assert list(out.columns) == ["region", "generation", "demand", "net_import", "residual"]
    row = out.iloc[0]
    assert row["generation"] == pytest.approx(900.0)
    assert row["net_import"] == pytest.approx(100.0)
    assert row["residual"] == pytest.approx(0.0)


def test_energy_balance_includes_transmission_loss_accounting():
    # Recorded real-solve fact (2024-07-28 20:10): nempy books the MNSP
    # link transmission-loss-factor adjustment (Basslink BLNKVIC exporting
    # from VIC1 at TLF 0.9852) in region_summary.transmission_losses; the
    # regional balance only reconciles when that column is netted like
    # interconnector losses.
    region_summary = pd.DataFrame(
        {
            "region": ["VIC1"],
            "dispatch": [7554.9],
            "inflow": [-477.2],
            "transmission_losses": [-3.2],
            "interconnector_losses": [21.7],
        }
    )
    actual_regions = pd.DataFrame({"regionid": ["VIC1"], "totaldemand": [7059.2]})

    out = compute_energy_balance(region_summary, actual_regions)
    row = out.iloc[0]

    # residual = 7554.9 + (-477.2 - 21.7 - (-3.2)) - 7059.2
    assert row["net_import"] == pytest.approx(-495.7)
    assert row["residual"] == pytest.approx(0.0, abs=1e-9)


# ---------------------------------------------------------------------------
# analyse_marginal_mechanism
# ---------------------------------------------------------------------------


def _bids():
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
    volume_bids = pd.DataFrame(
        {
            "DUID": ["GEN1", "GEN2"],
            "BIDTYPE": ["ENERGY", "ENERGY"],
            "DIRECTION": ["GENERATOR", "GENERATOR"],
            **{f"BANDAVAIL{i}": [0.0, 0.0] for i in range(1, 11)},
        }
    )
    volume_bids.loc[0, "BANDAVAIL1"] = 100.0
    volume_bids.loc[0, "BANDAVAIL2"] = 50.0
    volume_bids.loc[1, "BANDAVAIL1"] = 60.0
    volume_bids.loc[1, "BANDAVAIL2"] = 40.0
    return price_bids, volume_bids


def test_marginal_mechanism_same_band_matches_both_sides():
    price_bids, volume_bids = _bids()
    # GEN1 dispatched into band 2 (price 300) on both sides
    model_prices = pd.DataFrame({"region": ["NSW1", "SA1", "VIC1"], "price": [300.0, 300.0, 300.0]})
    actual_prices = pd.DataFrame(
        {"regionid": ["NSW1", "SA1", "VIC1"], "rrp": [300.0, 300.0, 300.0]}
    )
    model_dispatch = pd.DataFrame(
        {"unit": ["GEN1"], "service": ["energy"], "dispatch": [120.0]}
    )
    actual_dispatch = pd.DataFrame({"duid": ["GEN1"], "totalcleared": [120.0]})

    out = analyse_marginal_mechanism(
        model_prices, actual_prices, model_dispatch, actual_dispatch, price_bids, volume_bids
    )
    out = out.set_index("region")

    for region in ("NSW1", "SA1", "VIC1"):
        assert bool(out.loc[region, "model_marginal_band_price_match"]) is True
        assert bool(out.loc[region, "actual_marginal_band_price_match"]) is True
        assert bool(out.loc[region, "same_mechanism"]) is True


def test_marginal_mechanism_detects_wrong_model_band():
    price_bids, volume_bids = _bids()
    # actual price set by GEN2 band 2 (12500); model price 300 (GEN1 band 2):
    # both correspond to a dispatched band but the mechanism differs.
    model_prices = pd.DataFrame({"region": ["SA1"], "price": [300.0]})
    actual_prices = pd.DataFrame({"regionid": ["SA1"], "rrp": [12500.0]})
    model_dispatch = pd.DataFrame(
        {"unit": ["GEN1"], "service": ["energy"], "dispatch": [120.0]}
    )
    actual_dispatch = pd.DataFrame({"duid": ["GEN2"], "totalcleared": [80.0]})

    out = analyse_marginal_mechanism(
        model_prices,
        actual_prices,
        model_dispatch,
        actual_dispatch,
        price_bids,
        volume_bids,
        regions=("SA1",),
    )
    row = out.set_index("region").loc["SA1"]

    assert bool(row["model_marginal_band_price_match"]) is True
    assert bool(row["actual_marginal_band_price_match"]) is True
    assert bool(row["same_mechanism"]) is False


def test_marginal_mechanism_handles_null_volume_direction():
    # Recorded fixture fact: energy_volume_bids.DIRECTION is null for most
    # rows while energy_price_bids.DIRECTION is populated; the bid join must
    # not silently drop all rows because of that.
    price_bids, volume_bids = _bids()
    volume_bids["DIRECTION"] = None
    model_prices = pd.DataFrame({"region": ["SA1"], "price": [300.0]})
    actual_prices = pd.DataFrame({"regionid": ["SA1"], "rrp": [300.0]})
    model_dispatch = pd.DataFrame(
        {"unit": ["GEN1"], "service": ["energy"], "dispatch": [120.0]}
    )
    actual_dispatch = pd.DataFrame({"duid": ["GEN1"], "totalcleared": [120.0]})

    out = analyse_marginal_mechanism(
        model_prices,
        actual_prices,
        model_dispatch,
        actual_dispatch,
        price_bids,
        volume_bids,
        regions=("SA1",),
    )
    row = out.set_index("region").loc["SA1"]

    assert bool(row["model_marginal_band_price_match"]) is True
    assert bool(row["same_mechanism"]) is True


def test_marginal_mechanism_bidirectional_unit_keeps_matching_direction_only():
    # A bidirectional DUID has GENERATOR and LOAD rows on both sides; the
    # join must pair rows of the same direction, not cross-pair them.
    price_bids = pd.DataFrame(
        {
            "DUID": ["BESS1", "BESS1"],
            "BIDTYPE": ["ENERGY", "ENERGY"],
            "DIRECTION": ["GENERATOR", "LOAD"],
            **{f"PRICEBAND{i}": [0.0, 0.0] for i in range(1, 11)},
        }
    )
    price_bids.loc[0, "PRICEBAND1"] = 500.0  # generator band
    price_bids.loc[1, "PRICEBAND1"] = -100.0  # load band
    volume_bids = pd.DataFrame(
        {
            "DUID": ["BESS1", "BESS1"],
            "BIDTYPE": ["ENERGY", "ENERGY"],
            "DIRECTION": ["GENERATOR", "LOAD"],
            **{f"BANDAVAIL{i}": [0.0, 0.0] for i in range(1, 11)},
        }
    )
    # generator offers all volume in band 1; load offers volume in band 2
    # only, so a cross-direction pairing would spuriously land dispatch in
    # the generator's band 2 (price 0.0).
    volume_bids.loc[0, "BANDAVAIL1"] = 50.0
    volume_bids.loc[1, "BANDAVAIL2"] = 50.0
    price_bids.loc[1, "PRICEBAND2"] = -100.0
    price_bids.loc[1, "PRICEBAND1"] = -999.0
    model_prices = pd.DataFrame({"region": ["SA1"], "price": [0.0]})
    actual_prices = pd.DataFrame({"regionid": ["SA1"], "rrp": [500.0]})
    model_dispatch = pd.DataFrame(
        {"unit": ["BESS1"], "service": ["energy"], "dispatch": [20.0]}
    )
    actual_dispatch = pd.DataFrame({"duid": ["BESS1"], "totalcleared": [20.0]})

    out = analyse_marginal_mechanism(
        model_prices,
        actual_prices,
        model_dispatch,
        actual_dispatch,
        price_bids,
        volume_bids,
        regions=("SA1",),
    )
    row = out.set_index("region").loc["SA1"]

    # price 0.0 would only arise from a cross-direction pairing -> no match;
    # 500 (generator band 1) is a legitimate same-direction candidate
    assert bool(row["model_marginal_band_price_match"]) is False
    assert bool(row["actual_marginal_band_price_match"]) is True


def test_marginal_mechanism_unexplained_model_price():
    price_bids, volume_bids = _bids()
    # model price 999 corresponds to no dispatched band price
    model_prices = pd.DataFrame({"region": ["SA1"], "price": [999.0]})
    actual_prices = pd.DataFrame({"regionid": ["SA1"], "rrp": [300.0]})
    model_dispatch = pd.DataFrame(
        {"unit": ["GEN1"], "service": ["energy"], "dispatch": [120.0]}
    )
    actual_dispatch = pd.DataFrame({"duid": ["GEN1"], "totalcleared": [120.0]})

    out = analyse_marginal_mechanism(
        model_prices,
        actual_prices,
        model_dispatch,
        actual_dispatch,
        price_bids,
        volume_bids,
        regions=("SA1",),
    )
    row = out.set_index("region").loc["SA1"]

    assert bool(row["model_marginal_band_price_match"]) is False
    assert bool(row["same_mechanism"]) is False


# ---------------------------------------------------------------------------
# build_validation_evidence end-to-end against a synthetic fixture directory
# ---------------------------------------------------------------------------


def _write_fixture(scenario_dir: Path) -> None:
    """Write a minimal fixture mirroring the recorded 2024-07-28 20:10 schemas."""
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
            "lhs": ["150", "120"],  # object dtype, as in the real fixture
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


def _perfect_result() -> DispatchResult:
    interval = datetime(2024, 7, 28, 20, 10, tzinfo=NEM_TZ)
    return DispatchResult(
        interval=interval,
        energy_prices=pd.DataFrame(
            {"region": ["NSW1", "SA1", "VIC1"], "price": [300.0, 12500.0, 300.0]}
        ),
        unit_dispatch=pd.DataFrame(
            {
                "unit": ["GEN1", "GEN2"],
                "service": ["energy", "energy"],
                "dispatch": [120.0, 80.0],
            }
        ),
        interconnector_flows=pd.DataFrame(
            {"interconnector": ["V-S-MNSP1"], "flow": [150.0]}
        ),
        region_summary=pd.DataFrame(
            {
                "region": ["NSW1", "SA1", "VIC1"],
                "dispatch": [120.0, 80.0, 0.0],
                "inflow": [0.0, 0.0, 0.0],
                "transmission_losses": [0.0, 0.0, 0.0],
                "interconnector_losses": [0.0, 0.0, 0.0],
            }
        ),
        fcas_prices=pd.DataFrame(),
        generic_constraint_sets=pd.DataFrame(
            {"set": ["S_BIND", "S_SLACK"], "rhs": [150.0, 400.0], "type": ["LE", "LE"]}
        ),
        solver_name="test",
        over_constrained_rerun=False,
    )


def test_build_validation_evidence_perfect_model(tmp_path):
    _write_fixture(tmp_path)
    evidence = build_validation_evidence(_perfect_result(), tmp_path)

    assert isinstance(evidence, ValidationEvidence)
    assert not evidence.price_comparison.empty
    assert not evidence.dispatch_comparison.empty
    assert not evidence.interconnector_comparison.empty
    assert not evidence.constraint_comparison.empty
    assert not evidence.energy_balance.empty
    assert not evidence.marginal_analysis.empty

    m = evidence.metrics
    assert m["duid_mae_mw"] == pytest.approx(0.0)
    assert m["duid_within_tolerance_pct"] == pytest.approx(100.0)
    assert m["max_ic_delta_mw"] == pytest.approx(0.0)
    assert m["max_price_delta"] == pytest.approx(0.0)
    assert m["sa_price_delta_pct"] == pytest.approx(0.0)
    assert m["binding_set_jaccard"] == pytest.approx(1.0)
    assert m["actual_binding_sets_total"] == pytest.approx(1.0)
    assert m["actual_binding_sets_evaluable"] == pytest.approx(1.0)
    assert m["actual_binding_sets_excluded"] == pytest.approx(0.0)
    assert m["model_band_match_all"] == pytest.approx(1.0)
    assert m["same_mechanism_all"] == pytest.approx(1.0)
    assert m["energy_balance_max_residual_mw"] == pytest.approx(0.0)
    # values consumed by grading must all be plain floats
    assert all(isinstance(v, float) for v in m.values())
