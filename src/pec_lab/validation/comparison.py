"""Comparison of a solved :class:`DispatchResult` against frozen AEMO actuals.

The comparison layer builds a :class:`ValidationEvidence` bundle from the
scenario fixture directory (``actual/*.parquet`` and ``historical/*.parquet``)
plus the engine output. Each table is produced by a pure, individually
testable function; :func:`build_validation_evidence` only reads the fixture
and delegates.

Column-name facts recorded from ``scenarios/2024-07-28-sa-scarcity/2010``:

- ``actual/prices.parquet``: ``regionid``, ``rrp``, ``intervention``, ...
- ``actual/dispatch.parquet``: ``duid``, ``totalcleared``, ``intervention``, ...
- ``actual/interconnectors.parquet``: ``interconnectorid``, ``mwflow``, ...
- ``actual/constraints.parquet``: ``constraintid``, ``rhs``, ``marginalvalue``, ...
- ``actual/regions.parquet``: ``regionid``, ``totaldemand``, ...
- ``historical/constraint_unit_lhs.parquet``: ``set``, ``unit``, ``service``
  (AEMO trader-service codes such as ``ENOF``/``LDOF``), ``coefficient``
- ``historical/constraint_interconnector_lhs.parquet``: ``set``,
  ``interconnector``, ``coefficient``
- ``historical/constraint_region_lhs.parquet``: ``set``, ``region``,
  ``service``, ``coefficient``
- ``historical/constraint_rhs.parquet``: ``set``, ``rhs``
- ``historical/constraint_type.parquet``: ``set``, ``type`` (LE/GE/EQ), ``cost``
- ``historical/energy_price_bids.parquet``: ``DUID``, ``BIDTYPE``,
  ``DIRECTION``, ``PRICEBAND1``..``PRICEBAND10``
- ``historical/energy_volume_bids.parquet``: ``DUID``, ``BIDTYPE``,
  ``DIRECTION``, ``MAXAVAIL``, ``BANDAVAIL1``..``BANDAVAIL10``
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from pec_lab.domain.results import DispatchResult

# --- Diagnostic tolerances (SPEC section 7.2). These are validation
# --- thresholds used to describe agreement with AEMO actuals; they are NOT
# --- calibration knobs and must never be tuned to make a case pass.
DUID_ABS_TOLERANCE_MW = 5.0  # per-DUID |delta| <= max(5 MW, 2% of actual)
DUID_REL_TOLERANCE = 0.02
# A marginal/price-setting match requires the regional price to sit within
# +-$1 of a dispatched bid band price (operationalisation of SPEC section 7.5).
BAND_PRICE_TOLERANCE = 1.0
# A generic constraint is treated as binding in the model when its computed
# slack is within this many MW of zero (solver feasibility tolerance).
BINDING_SLACK_TOLERANCE_MW = 0.1
# Actual binding state: MARGINALVALUE != 0 in actual/constraints.parquet.
ACTUAL_MARGINAL_VALUE_EPS = 1e-6

_MECHANISM_REGIONS = ("NSW1", "SA1", "VIC1")
# AEMO trader services on generic-constraint LHS that map onto the model's
# 'energy' service and can therefore be recomputed from
# DispatchResult.unit_dispatch: ENOF (generator energy offers), LDOF (load
# energy offers) and BDOF (bidirectional-unit energy offers, post-IESS,
# evaluated as net MW = generator side - load side). Sets carrying any other
# unit service are excluded from the model-binding recomputation:
# - FCAS trader services (R6SE, L6SE, R5RE, L5RE, R60S, L60S, R5MI, L5MI,
#   R1SE, L1SE, ...): FCAS dispatch is not part of the energy comparison;
# - DROF (wholesale demand response offers): its dispatch-to-LHS sign
#   convention has not been verified against a binding example, so it is
#   excluded rather than guessed.
# Exclusions are disclosed via the ``evaluable`` column and the
# ``actual_binding_sets_*`` coverage metrics; they never silently shrink the
# binding-set comparison.
_ENERGY_LHS_SERVICES = frozenset({"ENOF", "LDOF", "BDOF"})


@dataclass(frozen=True)
class ValidationEvidence:
    """Structured actual-vs-model evidence for one historical interval."""

    price_comparison: pd.DataFrame  # region, actual_rrp, model_price, delta
    dispatch_comparison: pd.DataFrame  # duid, actual_mw, model_mw, delta, within_tolerance
    interconnector_comparison: pd.DataFrame  # id, actual_flow, model_flow, delta
    constraint_comparison: pd.DataFrame  # set, actual/model binding, rhs, degenerate, evaluable
    energy_balance: pd.DataFrame  # region, generation, demand, net_import, residual
    marginal_analysis: pd.DataFrame  # region, actual/model band match, same_mechanism
    metrics: dict[str, float]


# ---------------------------------------------------------------------------
# per-table pure functions
# ---------------------------------------------------------------------------


def compare_prices(model_prices: pd.DataFrame, actual_prices: pd.DataFrame) -> pd.DataFrame:
    """Join model regional energy prices onto AEMO RRP; delta = model - actual."""
    actual = actual_prices.loc[:, ["regionid", "rrp"]].rename(
        columns={"regionid": "region", "rrp": "actual_rrp"}
    )
    model = model_prices.loc[:, ["region", "price"]].rename(columns={"price": "model_price"})
    out = actual.merge(model, on="region", how="outer")
    out["delta"] = out["model_price"] - out["actual_rrp"]
    return out.loc[:, ["region", "actual_rrp", "model_price", "delta"]].reset_index(drop=True)


def _energy_dispatch_totalcleared_convention(energy: pd.DataFrame) -> pd.Series:
    """Per-unit energy dispatch in the AEMO TOTALCLEARED sign convention.

    When the frame carries ``dispatch_type`` (engine output), the convention
    verified against the fixture is: generator-only units report generation
    MW (positive); load-only units report consumption MW (positive, recorded
    fixture fact GANNBL1); bidirectional units report net MW = generator
    side - load side (generation positive, post-IESS BDU convention, same as
    the BDOF constraint treatment). Without ``dispatch_type`` the dispatch
    values are taken as already following TOTALCLEARED (e.g. actuals echoed
    back as a model).
    """
    if "dispatch_type" not in energy.columns:
        return energy.groupby("unit")["dispatch"].sum()
    is_load = energy["dispatch_type"] == "load"
    gen_mw = energy[~is_load].groupby("unit")["dispatch"].sum()
    load_mw = energy[is_load].groupby("unit")["dispatch"].sum()
    net = gen_mw.sub(load_mw, fill_value=0.0)
    load_only = load_mw.index.difference(gen_mw.index)
    net.loc[load_only] = load_mw.loc[load_only]
    return net


def compare_dispatch(model_dispatch: pd.DataFrame, actual_dispatch: pd.DataFrame) -> pd.DataFrame:
    """Compare per-DUID energy dispatch (model) against TOTALCLEARED (actual).

    Only the model's ``energy`` service rows are compared; DUIDs missing from
    the model are treated as dispatched at 0 MW so a missing unit shows up as
    an error rather than silently disappearing. Model MW is mapped into the
    TOTALCLEARED sign convention per
    :func:`_energy_dispatch_totalcleared_convention`.
    """
    energy = model_dispatch[model_dispatch["service"] == "energy"]
    model = (
        _energy_dispatch_totalcleared_convention(energy)
        .rename("model_mw")
        .rename_axis("duid")
        .reset_index()
    )
    actual = actual_dispatch.loc[:, ["duid", "totalcleared"]].rename(
        columns={"totalcleared": "actual_mw"}
    )
    out = actual.merge(model, on="duid", how="outer")
    out["actual_mw"] = out["actual_mw"].fillna(0.0)
    out["model_mw"] = out["model_mw"].fillna(0.0)
    out["delta"] = out["model_mw"] - out["actual_mw"]
    tolerance = (out["actual_mw"].abs() * DUID_REL_TOLERANCE).clip(lower=DUID_ABS_TOLERANCE_MW)
    out["within_tolerance"] = out["delta"].abs() <= tolerance
    return out.loc[
        :, ["duid", "actual_mw", "model_mw", "delta", "within_tolerance"]
    ].reset_index(drop=True)


def compare_interconnectors(
    model_flows: pd.DataFrame, actual_flows: pd.DataFrame
) -> pd.DataFrame:
    """Compare solved interconnector flows against actual MWFLOW."""
    actual = actual_flows.loc[:, ["interconnectorid", "mwflow"]].rename(
        columns={"interconnectorid": "id", "mwflow": "actual_flow"}
    )
    model = model_flows.loc[:, ["interconnector", "flow"]].rename(
        columns={"interconnector": "id", "flow": "model_flow"}
    )
    out = actual.merge(model, on="id", how="outer")
    out["actual_flow"] = out["actual_flow"].fillna(0.0)
    out["model_flow"] = out["model_flow"].fillna(0.0)
    out["delta"] = out["model_flow"] - out["actual_flow"]
    return out.loc[:, ["id", "actual_flow", "model_flow", "delta"]].reset_index(drop=True)


def compare_binding_constraints(
    model_dispatch: pd.DataFrame,
    model_flows: pd.DataFrame,
    actual_constraints: pd.DataFrame,
    unit_lhs: pd.DataFrame,
    interconnector_lhs: pd.DataFrame,
    region_lhs: pd.DataFrame,
    constraint_rhs: pd.DataFrame,
    constraint_type: pd.DataFrame,
) -> pd.DataFrame:
    """Compare binding generic-constraint sets.

    Source of binding states (documented per the task brief):

    - actual binding: ``marginalvalue != 0`` in ``actual/constraints.parquet``;
    - model binding: LHS recomputed from model unit dispatch (energy-service
      terms, see below) and solved interconnector flows against the fixture's
      frozen LHS coefficient tables, binding when slack <=
      ``BINDING_SLACK_TOLERANCE_MW``. ``DispatchResult`` carries constraint
      *inputs* only, so binding state cannot be read from the engine output
      directly.

    Unit LHS terms are valued per trader service, matching the convention
    verified against the frozen fixture and nempy's own constraint linkage
    (``variable_ids.bids`` gives a bidirectional unit's load-side energy
    variables coefficient -1 in unit-level constraint maps):

    - ENOF: generator-side energy dispatch (MW generated, positive);
    - LDOF: load-side energy dispatch (MW consumed, positive);
    - BDOF: net MW = generator side - load side (generation positive), the
      post-IESS bidirectional-unit convention. AEMO's TOTALCLEARED for a
      bidirectional unit carries the same generation-positive net value.

    When ``model_dispatch`` has no ``dispatch_type`` column the per-unit
    energy dispatch is taken as already following the TOTALCLEARED
    convention (generation-positive for ENOF/BDOF units, consumption-positive
    for LDOF load units), which holds when actuals are echoed back as a
    model.

    Constraints whose LHS cannot be recomputed from the DispatchResult are
    kept in the output flagged ``evaluable`` = False (and excluded from the
    Jaccard metric): sets with region-level LHS terms or unit services
    outside ``_ENERGY_LHS_SERVICES`` (FCAS requirement coupling, DROF), and
    EQ-type sets whose slack is zero by construction.

    A row is flagged ``degenerate`` when the model sits at the limit but the
    actual interval also sat at the limit (actual LHS == RHS within
    tolerance) with a zero marginal value — e.g. hold-at-zero caps with an
    RHS of 0.0001 MW. There the two binding definitions structurally cannot
    agree even for a perfect reconstruction, so such rows are excluded from
    the binding-set Jaccard.
    """
    region_sets = set(region_lhs["set"].unique()) if not region_lhs.empty else set()
    non_energy_sets = set(
        unit_lhs.loc[~unit_lhs["service"].isin(_ENERGY_LHS_SERVICES), "set"]
    )
    eq_sets = set(constraint_type.loc[constraint_type["type"] == "EQ", "set"])
    excluded = region_sets | non_energy_sets | eq_sets

    energy = model_dispatch[model_dispatch["service"] == "energy"]
    if "dispatch_type" in energy.columns:
        is_load = energy["dispatch_type"] == "load"
        gen_mw = energy[~is_load].groupby("unit")["dispatch"].sum()
        load_mw = energy[is_load].groupby("unit")["dispatch"].sum()
        service_mw = {
            "ENOF": gen_mw,
            "LDOF": load_mw,
            "BDOF": gen_mw.sub(load_mw, fill_value=0.0),
        }
    else:
        total_mw = energy.groupby("unit")["dispatch"].sum()
        service_mw = {service: total_mw for service in _ENERGY_LHS_SERVICES}

    unit_terms = unit_lhs[unit_lhs["service"].isin(_ENERGY_LHS_SERVICES)].copy()
    # units absent from the model contribute 0 MW (typically non-dispatched)
    unit_values = pd.Series(0.0, index=unit_terms.index)
    for service, mw in service_mw.items():
        mask = unit_terms["service"] == service
        unit_values[mask] = unit_terms.loc[mask, "unit"].map(mw).fillna(0.0)
    unit_terms["value"] = unit_values * unit_terms["coefficient"]

    flow_mw = model_flows.set_index("interconnector")["flow"]
    ic_terms = interconnector_lhs.copy()
    ic_terms["value"] = ic_terms["interconnector"].map(flow_mw).fillna(0.0) * ic_terms[
        "coefficient"
    ]

    lhs = (
        pd.concat([unit_terms.loc[:, ["set", "value"]], ic_terms.loc[:, ["set", "value"]]])
        .groupby("set")["value"]
        .sum()
    )

    out = constraint_rhs.merge(constraint_type.loc[:, ["set", "type"]], on="set", how="inner")
    out["evaluable"] = ~out["set"].isin(excluded)
    out["lhs"] = out["set"].map(lhs).fillna(0.0)
    slack = (out["rhs"] - out["lhs"]).where(out["type"] == "LE", out["lhs"] - out["rhs"])
    out["model_binding"] = out["evaluable"] & (slack <= BINDING_SLACK_TOLERANCE_MW)

    actual = actual_constraints.set_index("constraintid")
    actual_binding = actual["marginalvalue"].abs() > ACTUAL_MARGINAL_VALUE_EPS
    out["actual_binding"] = out["set"].map(actual_binding).fillna(False).astype(bool)

    if "lhs" in actual.columns:
        # actual lhs is stored with object dtype in the fixture
        actual_lhs = pd.to_numeric(actual["lhs"], errors="coerce")
        actual_slack = (actual["rhs"] - actual_lhs).abs()
        actual_at_limit = actual_slack <= BINDING_SLACK_TOLERANCE_MW
        at_limit = out["set"].map(actual_at_limit).fillna(False).astype(bool)
    else:
        at_limit = pd.Series(False, index=out.index)
    out["degenerate"] = out["model_binding"] & ~out["actual_binding"] & at_limit

    return out.loc[
        :, ["set", "actual_binding", "model_binding", "rhs", "degenerate", "evaluable"]
    ].reset_index(drop=True)


def compute_energy_balance(
    region_summary: pd.DataFrame, actual_regions: pd.DataFrame
) -> pd.DataFrame:
    """Regional energy balance of the model against the demand input.

    ``region_summary`` follows the nempy region dispatch summary convention:
    ``dispatch`` (net unit dispatch), ``inflow`` (net interconnector inflow
    excluding losses) and loss attribution columns. Both loss columns are
    netted: ``interconnector_losses`` (loss-share attribution of segment
    losses) and ``transmission_losses`` (MNSP link transmission-loss-factor
    adjustments, e.g. Basslink's VIC-side TLF 0.9852 books ~3.2 MW to VIC1
    for this event's interval). Demand comes from ``actual/regions.parquet``
    TOTALDEMAND, which is also the solve's demand input, so ``residual``
    measures internal model reconciliation (SPEC section 7.2: balance
    reconciled after modelled losses).
    """
    out = region_summary.copy()
    for optional in ("inflow", "transmission_losses", "interconnector_losses"):
        if optional not in out.columns:
            out[optional] = 0.0
    demand = actual_regions.set_index("regionid")["totaldemand"]
    out["generation"] = out["dispatch"]
    out["demand"] = out["region"].map(demand).fillna(0.0)
    out["net_import"] = (
        out["inflow"] - out["interconnector_losses"] - out["transmission_losses"]
    )
    out["residual"] = out["generation"] + out["net_import"] - out["demand"]
    return out.loc[
        :, ["region", "generation", "demand", "net_import", "residual"]
    ].reset_index(drop=True)


def _marginal_band_prices(
    dispatch_mw: pd.Series, price_bids: pd.DataFrame, volume_bids: pd.DataFrame
) -> list[float]:
    """Band prices at which dispatched units sit at their marginal band.

    For each energy bid row whose DUID is dispatched above zero, walk the
    cumulative band availabilities to the band containing the dispatch level
    and collect that band's price. The fixture holds no DUID-to-region map,
    so candidates are NEM-wide (documented limitation).

    DIRECTION is null on most volume-bid rows in the fixture while price-bid
    rows carry it, so the join uses DUID/BIDTYPE and only rejects pairings
    whose directions are both present and different (bidirectional units).
    """
    keys = [
        k for k in ("DUID", "BIDTYPE") if k in price_bids.columns and k in volume_bids.columns
    ]
    price = price_bids[price_bids["BIDTYPE"] == "ENERGY"] if "BIDTYPE" in price_bids else price_bids
    volume = volume_bids[volume_bids["BIDTYPE"] == "ENERGY"] if "BIDTYPE" in volume_bids else volume_bids
    merged = volume.merge(price, on=keys, how="inner", suffixes=("", "_price"))
    if "DIRECTION" in merged.columns and "DIRECTION_price" in merged.columns:
        compatible = (
            merged["DIRECTION"].isna()
            | merged["DIRECTION_price"].isna()
            | (merged["DIRECTION"] == merged["DIRECTION_price"])
        )
        merged = merged[compatible]

    candidates: set[float] = set()
    for _, row in merged.iterrows():
        mw = float(dispatch_mw.get(row["DUID"], 0.0))
        if mw <= 0.0:
            continue
        cumulative = 0.0
        band_price = float(row["PRICEBAND10"])
        for band in range(1, 11):
            cumulative += float(row[f"BANDAVAIL{band}"])
            if cumulative >= mw - 1e-6:
                band_price = float(row[f"PRICEBAND{band}"])
                break
        candidates.add(band_price)
    return sorted(candidates)


def _matched_band_price(price: float, candidates: list[float]) -> float | None:
    matches = [c for c in candidates if abs(price - c) <= BAND_PRICE_TOLERANCE]
    if not matches:
        return None
    return min(matches, key=lambda c: abs(price - c))


def analyse_marginal_mechanism(
    model_prices: pd.DataFrame,
    actual_prices: pd.DataFrame,
    model_dispatch: pd.DataFrame,
    actual_dispatch: pd.DataFrame,
    price_bids: pd.DataFrame,
    volume_bids: pd.DataFrame,
    regions: tuple[str, ...] = _MECHANISM_REGIONS,
) -> pd.DataFrame:
    """Check that regional prices correspond to a dispatched bid band.

    A side "matches" when its regional price lies within
    ``BAND_PRICE_TOLERANCE`` of some dispatched unit's marginal band price.
    ``same_mechanism`` additionally requires both sides to resolve to the
    same band price (within the same tolerance), i.e. the same price-setting
    mechanism rather than merely both being explainable.
    """
    energy = model_dispatch[model_dispatch["service"] == "energy"]
    model_mw = energy.groupby("unit")["dispatch"].sum()
    actual_mw = actual_dispatch.groupby("duid")["totalcleared"].sum()

    model_candidates = _marginal_band_prices(model_mw, price_bids, volume_bids)
    actual_candidates = _marginal_band_prices(actual_mw, price_bids, volume_bids)

    model_price = model_prices.set_index("region")["price"]
    actual_rrp = actual_prices.set_index("regionid")["rrp"]

    rows = []
    for region in regions:
        m_price = float(model_price.get(region, float("nan")))
        a_price = float(actual_rrp.get(region, float("nan")))
        m_band = _matched_band_price(m_price, model_candidates)
        a_band = _matched_band_price(a_price, actual_candidates)
        same = (
            m_band is not None
            and a_band is not None
            and abs(m_band - a_band) <= BAND_PRICE_TOLERANCE
        )
        rows.append(
            {
                "region": region,
                "actual_rrp": a_price,
                "model_price": m_price,
                "actual_marginal_band_price": a_band,
                "model_marginal_band_price": m_band,
                "actual_marginal_band_price_match": a_band is not None,
                "model_marginal_band_price_match": m_band is not None,
                "same_mechanism": same,
            }
        )
    return pd.DataFrame(rows)


def compute_metrics(
    price_comparison: pd.DataFrame,
    dispatch_comparison: pd.DataFrame,
    interconnector_comparison: pd.DataFrame,
    constraint_comparison: pd.DataFrame,
    energy_balance: pd.DataFrame,
    marginal_analysis: pd.DataFrame,
) -> dict[str, float]:
    """Scalar metrics consumed by the grading layer. All values are floats."""
    material = dispatch_comparison[
        dispatch_comparison["actual_mw"].abs() >= DUID_ABS_TOLERANCE_MW
    ]
    within_pct = (
        float(material["within_tolerance"].mean() * 100.0) if not material.empty else 100.0
    )

    comparable = constraint_comparison
    if "evaluable" in comparable.columns:
        evaluable_mask = comparable["evaluable"].astype(bool)
    else:
        evaluable_mask = pd.Series(True, index=comparable.index)
    # Coverage disclosure: how many actually-binding sets the model-binding
    # recomputation could evaluate at all. The Jaccard is computed over
    # evaluable sets only, so these counts are what keep an incomplete
    # comparison from reading as silent confidence.
    binding_mask = (
        comparable["actual_binding"].astype(bool)
        if not comparable.empty
        else pd.Series(False, index=comparable.index)
    )
    binding_total = float(binding_mask.sum())
    binding_evaluable = float((binding_mask & evaluable_mask).sum())
    comparable = comparable[evaluable_mask]
    if "degenerate" in comparable.columns:
        comparable = comparable[~comparable["degenerate"]]
    actual_binding = set(comparable.loc[comparable["actual_binding"], "set"])
    model_binding = set(comparable.loc[comparable["model_binding"], "set"])
    union = actual_binding | model_binding
    jaccard = float(len(actual_binding & model_binding) / len(union)) if union else 1.0

    sa = price_comparison[price_comparison["region"] == "SA1"]
    if sa.empty:
        sa_actual = float("nan")
        sa_delta_abs = float("nan")
        sa_delta_pct = float("nan")
    else:
        sa_actual = float(sa["actual_rrp"].iloc[0])
        sa_delta_abs = float(abs(sa["delta"].iloc[0]))
        sa_delta_pct = float(sa_delta_abs / abs(sa_actual) * 100.0) if sa_actual else float("inf")

    return {
        "duid_mae_mw": float(dispatch_comparison["delta"].abs().mean()),
        "duid_within_tolerance_pct": within_pct,
        "max_ic_delta_mw": float(interconnector_comparison["delta"].abs().max()),
        "max_price_delta": float(price_comparison["delta"].abs().max()),
        "sa_price_actual": sa_actual,
        "sa_price_delta_abs": sa_delta_abs,
        "sa_price_delta_pct": sa_delta_pct,
        "binding_set_jaccard": jaccard,
        "actual_binding_sets_total": binding_total,
        "actual_binding_sets_evaluable": binding_evaluable,
        "actual_binding_sets_excluded": binding_total - binding_evaluable,
        "model_band_match_all": float(
            bool(marginal_analysis["model_marginal_band_price_match"].all())
        ),
        "same_mechanism_all": float(bool(marginal_analysis["same_mechanism"].all())),
        "energy_balance_max_residual_mw": float(energy_balance["residual"].abs().max()),
    }


# ---------------------------------------------------------------------------
# fixture-reading entry point
# ---------------------------------------------------------------------------


def _read_actual(path: Path, columns: list[str]) -> pd.DataFrame:
    """Read an actual/ table, keeping the physical run when interventions exist."""
    frame = pd.read_parquet(path)
    if "intervention" in frame.columns and frame["intervention"].nunique() > 1:
        frame = frame[frame["intervention"] == frame["intervention"].max()]
    return frame.loc[:, columns].reset_index(drop=True)


def build_validation_evidence(result: DispatchResult, scenario_dir: Path) -> ValidationEvidence:
    """Build the full evidence bundle for one solved interval.

    ``scenario_dir`` is a frozen scenario fixture directory containing
    ``actual/`` and ``historical/`` parquet tables (immutable inputs).
    """
    scenario_dir = Path(scenario_dir)
    actual_dir = scenario_dir / "actual"
    historical_dir = scenario_dir / "historical"

    actual_prices = _read_actual(actual_dir / "prices.parquet", ["regionid", "rrp"])
    actual_dispatch = _read_actual(actual_dir / "dispatch.parquet", ["duid", "totalcleared"])
    actual_ic = _read_actual(
        actual_dir / "interconnectors.parquet", ["interconnectorid", "mwflow"]
    )
    actual_constraints = _read_actual(
        actual_dir / "constraints.parquet", ["constraintid", "rhs", "marginalvalue", "lhs"]
    )
    actual_regions = _read_actual(actual_dir / "regions.parquet", ["regionid", "totaldemand"])

    unit_lhs = pd.read_parquet(historical_dir / "constraint_unit_lhs.parquet")
    ic_lhs = pd.read_parquet(historical_dir / "constraint_interconnector_lhs.parquet")
    region_lhs = pd.read_parquet(historical_dir / "constraint_region_lhs.parquet")
    constraint_rhs = pd.read_parquet(historical_dir / "constraint_rhs.parquet")
    constraint_type = pd.read_parquet(historical_dir / "constraint_type.parquet")
    price_bids = pd.read_parquet(historical_dir / "energy_price_bids.parquet")
    volume_bids = pd.read_parquet(historical_dir / "energy_volume_bids.parquet")

    price_comparison = compare_prices(result.energy_prices, actual_prices)
    dispatch_comparison = compare_dispatch(result.unit_dispatch, actual_dispatch)
    interconnector_comparison = compare_interconnectors(result.interconnector_flows, actual_ic)
    constraint_comparison = compare_binding_constraints(
        result.unit_dispatch,
        result.interconnector_flows,
        actual_constraints,
        unit_lhs,
        ic_lhs,
        region_lhs,
        constraint_rhs,
        constraint_type,
    )
    energy_balance = compute_energy_balance(result.region_summary, actual_regions)
    marginal_analysis = analyse_marginal_mechanism(
        result.energy_prices,
        actual_prices,
        result.unit_dispatch,
        actual_dispatch,
        price_bids,
        volume_bids,
    )
    metrics = compute_metrics(
        price_comparison,
        dispatch_comparison,
        interconnector_comparison,
        constraint_comparison,
        energy_balance,
        marginal_analysis,
    )
    return ValidationEvidence(
        price_comparison=price_comparison,
        dispatch_comparison=dispatch_comparison,
        interconnector_comparison=interconnector_comparison,
        constraint_comparison=constraint_comparison,
        energy_balance=energy_balance,
        marginal_analysis=marginal_analysis,
        metrics=metrics,
    )
