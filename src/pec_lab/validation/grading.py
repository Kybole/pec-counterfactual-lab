"""Historical validation grading (SPEC sections 7.2 and 7.5).

The grade is derived from the metrics of a :class:`ValidationEvidence`
bundle, which are computed from dispatch, interconnector, constraint,
energy-balance and marginal-mechanism evidence — never from regional RRP
alone (AGENTS.md section 5). Grades A and B structurally require the
dispatch, interconnector and binding-set checks to pass in addition to any
price agreement.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pec_lab.validation.comparison import ValidationEvidence

# --- Diagnostic thresholds from SPEC section 7.2. These describe the target
# --- agreement with AEMO actuals; they are NOT calibration knobs and must
# --- never be tuned to make a scenario pass.
PORTFOLIO_MAE_LIMIT_MW = 5.0  # portfolio-wide dispatch MAE below ~5 MW/DUID
MATERIAL_REPRODUCTION_MIN_PCT = 95.0  # materially dispatched units reproduced >95%
INTERCONNECTOR_TOLERANCE_MW = 10.0  # material interconnector flows within +-10 MW

# --- Binding-set agreement threshold. SPEC section 7.4 requires every
# --- materially determining constraint to be reproduced or explained; the
# --- brief sets no numeric bound, so this diagnostic minimum Jaccard
# --- similarity between actual and model binding sets gates Grades A/B.
BINDING_SET_JACCARD_MIN = 0.9

# --- Price-formation envelopes (SPEC section 7.5 operationalised per the
# --- task brief). Grade A: SA1 within 1% or $50, whichever is larger, with
# --- the same price-setting mechanism. Grade B: same mechanism with modest
# --- drift (SA1 within 20%).
GRADE_A_SA_PRICE_REL_PCT = 1.0
GRADE_A_SA_PRICE_ABS = 50.0
GRADE_B_SA_PRICE_REL_PCT = 20.0


@dataclass(frozen=True)
class ValidationGrade:
    grade: Literal["A", "B", "C", "FAIL"]
    reasons: tuple[str, ...]


def grade_validation(evidence: ValidationEvidence) -> ValidationGrade:
    """Grade a historical reconstruction A/B/C/FAIL from its evidence metrics."""
    m = evidence.metrics
    reasons: list[str] = []

    dispatch_ok = (
        m["duid_mae_mw"] < PORTFOLIO_MAE_LIMIT_MW
        and m["duid_within_tolerance_pct"] >= MATERIAL_REPRODUCTION_MIN_PCT
    )
    reasons.append(
        f"dispatch {'passed' if dispatch_ok else 'failed'}: "
        f"MAE {m['duid_mae_mw']:.2f} MW (limit {PORTFOLIO_MAE_LIMIT_MW}), "
        f"material units within tolerance {m['duid_within_tolerance_pct']:.1f}% "
        f"(min {MATERIAL_REPRODUCTION_MIN_PCT}%)"
    )

    interconnector_ok = m["max_ic_delta_mw"] <= INTERCONNECTOR_TOLERANCE_MW
    reasons.append(
        f"interconnector flows {'passed' if interconnector_ok else 'failed'}: "
        f"max delta {m['max_ic_delta_mw']:.2f} MW (limit {INTERCONNECTOR_TOLERANCE_MW})"
    )

    binding_ok = m["binding_set_jaccard"] >= BINDING_SET_JACCARD_MIN
    # The Jaccard is computed over evaluable sets only, so the coverage of
    # the actually-binding sets must be disclosed alongside it — agreement
    # over a subset must never read as agreement over everything.
    reasons.append(
        f"binding-constraint set {'agreed' if binding_ok else 'disagreed'}: "
        f"Jaccard {m['binding_set_jaccard']:.2f} (min {BINDING_SET_JACCARD_MIN}); "
        f"{m['actual_binding_sets_evaluable']:.0f} of "
        f"{m['actual_binding_sets_total']:.0f} actual binding sets evaluable, "
        f"{m['actual_binding_sets_excluded']:.0f} excluded from the comparison"
    )

    model_price_explained = m["model_band_match_all"] >= 1.0
    same_mechanism = m["same_mechanism_all"] >= 1.0 and model_price_explained
    reasons.append(
        "price-setting mechanism "
        + (
            "matches actual marginal band"
            if same_mechanism
            else (
                "differs from actual marginal band"
                if model_price_explained
                else "unexplained: model price matches no dispatched bid band"
            )
        )
    )

    sa_a_envelope = max(
        GRADE_A_SA_PRICE_ABS, abs(m["sa_price_actual"]) * GRADE_A_SA_PRICE_REL_PCT / 100.0
    )
    sa_ok_a = m["sa_price_delta_abs"] <= sa_a_envelope
    sa_ok_b = m["sa_price_delta_pct"] <= GRADE_B_SA_PRICE_REL_PCT
    reasons.append(
        f"SA1 price delta ${m['sa_price_delta_abs']:.2f} "
        f"({m['sa_price_delta_pct']:.2f}%); Grade A envelope ${sa_a_envelope:.2f}, "
        f"Grade B envelope {GRADE_B_SA_PRICE_REL_PCT}%"
    )

    reasons.append(
        f"energy-balance max residual {m['energy_balance_max_residual_mw']:.2f} MW"
    )

    # A/B must never rest on RRP alone: dispatch, interconnector and
    # binding-set checks gate them structurally (AGENTS.md section 5).
    structural_ok = dispatch_ok and interconnector_ok and binding_ok

    if structural_ok and same_mechanism and sa_ok_a:
        grade: Literal["A", "B", "C", "FAIL"] = "A"
    elif structural_ok and same_mechanism and sa_ok_b:
        grade = "B"
    elif dispatch_ok and interconnector_ok:
        # dispatch broadly matches, but mechanism/marginal band or the
        # remaining checks materially differ (SPEC section 7.5 Grade C)
        grade = "C"
    else:
        grade = "FAIL"

    reasons.append(f"grade {grade}")
    return ValidationGrade(grade=grade, reasons=tuple(reasons))
