"""Unit tests for the historical validation grading rules (SPEC section 7.5).

Grades are derived from the metrics computed by the comparison layer. The
five scenarios required by the task brief are covered, plus a guard that a
binding-set mismatch alone blocks Grade A/B.
"""

from __future__ import annotations

import pandas as pd

from pec_lab.validation.comparison import ValidationEvidence
from pec_lab.validation.grading import ValidationGrade, grade_validation


def _perfect_metrics() -> dict[str, float]:
    return {
        "duid_mae_mw": 0.0,
        "duid_within_tolerance_pct": 100.0,
        "max_ic_delta_mw": 0.0,
        "max_price_delta": 0.0,
        "sa_price_actual": 12500.0,
        "sa_price_delta_abs": 0.0,
        "sa_price_delta_pct": 0.0,
        "binding_set_jaccard": 1.0,
        "actual_binding_sets_total": 2.0,
        "actual_binding_sets_evaluable": 2.0,
        "actual_binding_sets_excluded": 0.0,
        "model_band_match_all": 1.0,
        "same_mechanism_all": 1.0,
        "energy_balance_max_residual_mw": 0.0,
    }


def _evidence(**metric_overrides: float) -> ValidationEvidence:
    metrics = _perfect_metrics()
    metrics.update(metric_overrides)
    empty = pd.DataFrame()
    return ValidationEvidence(
        price_comparison=empty,
        dispatch_comparison=empty,
        interconnector_comparison=empty,
        constraint_comparison=empty,
        energy_balance=empty,
        marginal_analysis=empty,
        metrics=metrics,
    )


def test_perfect_match_grades_a():
    grade = grade_validation(_evidence())

    assert isinstance(grade, ValidationGrade)
    assert grade.grade == "A"
    assert grade.reasons  # every grade must be explained


def test_small_price_drift_same_mechanism_grades_b():
    # SA1 drift of 10% (1250 on 12500) exceeds the Grade A envelope
    # (max($50, 1%) = $125) but stays within the Grade B 20% envelope.
    grade = grade_validation(
        _evidence(sa_price_delta_abs=1250.0, sa_price_delta_pct=10.0, max_price_delta=1250.0)
    )

    assert grade.grade == "B"


def test_wrong_marginal_band_with_matching_dispatch_grades_c():
    # dispatch/interconnectors/binding all pass, but the model price is set
    # by a different marginal band than the actual price.
    grade = grade_validation(
        _evidence(same_mechanism_all=0.0, model_band_match_all=1.0)
    )

    assert grade.grade == "C"


def test_dispatch_mismatch_fails():
    grade = grade_validation(
        _evidence(duid_mae_mw=48.0, duid_within_tolerance_pct=40.0)
    )

    assert grade.grade == "FAIL"


def test_rrp_only_match_with_bad_dispatch_is_never_a_or_b():
    # AGENTS.md section 5: a grade must never rest on regional RRP alone.
    # Perfect prices and mechanism flags, but dispatch is wrong.
    grade = grade_validation(
        _evidence(
            max_price_delta=0.0,
            sa_price_delta_abs=0.0,
            sa_price_delta_pct=0.0,
            duid_mae_mw=30.0,
            duid_within_tolerance_pct=50.0,
        )
    )

    assert grade.grade not in ("A", "B")
    assert grade.grade == "FAIL"


def test_binding_set_disagreement_blocks_a_and_b():
    grade = grade_validation(_evidence(binding_set_jaccard=0.5))

    assert grade.grade not in ("A", "B")


def test_interconnector_mismatch_blocks_a_and_b():
    grade = grade_validation(_evidence(max_ic_delta_mw=45.0))

    assert grade.grade not in ("A", "B")


def test_unexplained_model_price_cannot_grade_a():
    # the model price must correspond to a dispatched bid band for A/B
    grade = grade_validation(_evidence(model_band_match_all=0.0, same_mechanism_all=0.0))

    assert grade.grade not in ("A", "B")


def test_reasons_mention_failed_check():
    grade = grade_validation(
        _evidence(duid_mae_mw=48.0, duid_within_tolerance_pct=40.0)
    )

    joined = " ".join(grade.reasons).lower()
    assert "dispatch" in joined


def test_reasons_disclose_binding_set_coverage():
    # The binding-set reason must state how many of the actually-binding
    # constraint sets were evaluable, so an incomplete comparison can never
    # read as silent confidence (e.g. "3 of 15 actual binding sets evaluable").
    grade = grade_validation(
        _evidence(
            actual_binding_sets_total=15.0,
            actual_binding_sets_evaluable=3.0,
            actual_binding_sets_excluded=12.0,
        )
    )

    joined = " ".join(grade.reasons)
    assert "3 of 15 actual binding sets evaluable" in joined
    assert "12 excluded" in joined
