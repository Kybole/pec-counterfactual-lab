"""Unit tests for the graded validation report writer (Milestone 2 Task 7).

The report layer renders evidence computed by ``validation/comparison.py``
and ``validation/grading.py`` only — these tests feed it small synthetic
frames matching the committed ``ValidationEvidence`` schema and assert on
the machine-readable ``report.json`` and the self-contained ``report.html``.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from matplotlib.figure import Figure

from pec_lab.domain.results import DispatchResult
from pec_lab.validation.comparison import ValidationEvidence
from pec_lab.validation.grading import ValidationGrade
from pec_lab.validation.report import (
    _figure_to_data_uri,
    dispatch_scatter_figure,
    interconnector_flow_figure,
    price_comparison_figure,
    write_validation_report,
)

EXPECTED_TABLES = (
    "price_comparison",
    "dispatch_comparison",
    "interconnector_comparison",
    "constraint_comparison",
    "energy_balance",
    "marginal_analysis",
)


def _metrics() -> dict[str, float]:
    return {
        "duid_mae_mw": 0.4,
        "duid_within_tolerance_pct": 100.0,
        "max_ic_delta_mw": 2.0,
        "max_price_delta": 1.5,
        "sa_price_actual": 12500.44,
        "sa_price_delta_abs": 1.5,
        "sa_price_delta_pct": 0.012,
        "binding_set_jaccard": 1.0,
        "model_band_match_all": 1.0,
        "same_mechanism_all": 1.0,
        "energy_balance_max_residual_mw": 0.01,
    }


def _evidence(n_duids: int = 3) -> ValidationEvidence:
    duids = [f"UNIT{i:02d}" for i in range(n_duids)]
    return ValidationEvidence(
        price_comparison=pd.DataFrame(
            {
                "region": ["NSW1", "SA1", "VIC1"],
                "actual_rrp": [299.99, 12500.44, 299.50],
                "model_price": [300.10, 12498.94, 299.60],
                "delta": [0.11, -1.5, 0.10],
            }
        ),
        dispatch_comparison=pd.DataFrame(
            {
                "duid": duids,
                "actual_mw": [100.0 + i for i in range(n_duids)],
                "model_mw": [100.0 + i + 0.1 * i for i in range(n_duids)],
                "delta": [0.1 * i for i in range(n_duids)],
                "within_tolerance": [True] * n_duids,
            }
        ),
        interconnector_comparison=pd.DataFrame(
            {
                "id": ["V-SA", "VIC1-NSW1"],
                "actual_flow": [-120.0, 400.0],
                "model_flow": [-118.0, 401.0],
                "delta": [2.0, 1.0],
            }
        ),
        constraint_comparison=pd.DataFrame(
            {
                "set": ["S_CONSTRAINT_1", "S_CONSTRAINT_2"],
                "actual_binding": [True, False],
                "model_binding": [True, False],
                "rhs": [100.0, 250.0],
                "degenerate": [False, False],
            }
        ),
        energy_balance=pd.DataFrame(
            {
                "region": ["NSW1", "SA1"],
                "generation": [7000.0, 1500.0],
                "demand": [7100.0, 1700.0],
                "net_import": [100.0, 200.0],
                "residual": [0.0, 0.0],
            }
        ),
        marginal_analysis=pd.DataFrame(
            {
                "region": ["NSW1", "SA1"],
                "actual_rrp": [299.99, 12500.44],
                "model_price": [300.10, 12498.94],
                "actual_marginal_band_price": [299.99, 12500.0],
                "model_marginal_band_price": [299.99, 12500.0],
                "actual_marginal_band_price_match": [True, True],
                "model_marginal_band_price_match": [True, True],
                "same_mechanism": [True, True],
            }
        ),
        metrics=_metrics(),
    )


def _grade(grade: str = "A") -> ValidationGrade:
    return ValidationGrade(
        grade=grade, reasons=("dispatch passed: MAE 0.40 MW", f"grade {grade}")
    )


def _result() -> DispatchResult:
    return DispatchResult(
        interval=datetime(2024, 7, 28, 20, 10),
        energy_prices=pd.DataFrame({"region": ["SA1"], "price": [12498.94]}),
        unit_dispatch=pd.DataFrame(
            {"unit": ["UNIT00"], "service": ["energy"], "dispatch": [100.0]}
        ),
        interconnector_flows=pd.DataFrame(
            {"interconnector": ["V-SA"], "flow": [-118.0]}
        ),
        region_summary=pd.DataFrame({"region": ["SA1"], "dispatch": [1500.0]}),
        fcas_prices=pd.DataFrame(),
        generic_constraint_sets=pd.DataFrame(),
        solver_name="CBC",
        over_constrained_rerun=False,
    )


def _write(tmp_path: Path, **kwargs) -> Path:
    return write_validation_report(
        kwargs.pop("evidence", _evidence()),
        kwargs.pop("grade", _grade()),
        kwargs.pop("result", _result()),
        tmp_path,
        **kwargs,
    )


# ---------------------------------------------------------------------------
# report.json
# ---------------------------------------------------------------------------


def test_writer_returns_validation_dir_with_both_files(tmp_path):
    out = _write(tmp_path)

    assert out == tmp_path / "validation"
    assert (out / "report.json").is_file()
    assert (out / "report.html").is_file()


def test_report_json_has_required_keys(tmp_path):
    out = _write(tmp_path)

    payload = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert set(payload) >= {"grade", "reasons", "metrics", "tables", "provenance"}
    assert payload["grade"] == "A"
    assert payload["reasons"] == list(_grade().reasons)
    assert payload["metrics"]["binding_set_jaccard"] == 1.0


def test_report_json_tables_are_record_lists(tmp_path):
    out = _write(tmp_path)

    tables = json.loads((out / "report.json").read_text(encoding="utf-8"))["tables"]
    assert set(tables) == set(EXPECTED_TABLES)
    for name in EXPECTED_TABLES:
        assert isinstance(tables[name], list)
        assert all(isinstance(row, dict) for row in tables[name])
    # numpy bools must have been converted to JSON-native booleans
    assert tables["dispatch_comparison"][0]["within_tolerance"] is True


def test_report_json_provenance_contents(tmp_path):
    out = _write(tmp_path, nempy_version="3.0.0")

    provenance = json.loads((out / "report.json").read_text(encoding="utf-8"))[
        "provenance"
    ]
    assert provenance["nempy_version"] == "3.0.0"
    assert provenance["solver_name"] == "CBC"
    assert provenance["interval"] == "2024-07-28T20:10:00"
    assert provenance["over_constrained_rerun"] is False
    assert "project_commit" in provenance


def test_report_json_nempy_version_read_from_solve_metadata(tmp_path):
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    (model_dir / "solve_metadata.json").write_text(
        json.dumps({"nempy_version": "3.1.2"}), encoding="utf-8"
    )

    out = _write(tmp_path)

    provenance = json.loads((out / "report.json").read_text(encoding="utf-8"))[
        "provenance"
    ]
    assert provenance["nempy_version"] == "3.1.2"


def test_report_json_nempy_version_none_when_unavailable(tmp_path):
    out = _write(tmp_path)

    provenance = json.loads((out / "report.json").read_text(encoding="utf-8"))[
        "provenance"
    ]
    assert provenance["nempy_version"] is None


@pytest.mark.parametrize("malformed", ["{not valid json", "[]"])
def test_malformed_solve_metadata_degrades_to_none(tmp_path, malformed):
    # solve_metadata.json is an optional convenience input (unlike required
    # git provenance) — a malformed file must degrade, not fail the render
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    (model_dir / "solve_metadata.json").write_text(malformed, encoding="utf-8")

    out = _write(tmp_path)

    provenance = json.loads((out / "report.json").read_text(encoding="utf-8"))[
        "provenance"
    ]
    assert provenance["nempy_version"] is None


def test_writer_fails_closed_on_git_error_without_partial_artifacts(
    tmp_path, monkeypatch
):
    # provenance-bearing artifacts must not render with silently-missing
    # provenance (same fail-closed rule as the manifest layer)
    def _raise(*args, **kwargs):
        raise RuntimeError("Cannot identify the generation-code commit: boom")

    monkeypatch.setattr(
        "pec_lab.validation.report.generation_code_commit", _raise
    )

    with pytest.raises(RuntimeError, match="generation-code commit"):
        _write(tmp_path)

    assert not (tmp_path / "validation").exists()


# ---------------------------------------------------------------------------
# NaN / inf / pandas-scalar sanitisation
# ---------------------------------------------------------------------------


def _non_finite_evidence() -> ValidationEvidence:
    """Evidence shaped like real degenerate cases: NaN metrics (SA1 absent,
    empty interconnector frame), inf metric (actual SA RRP of 0), a NaN table
    cell, a pd.NA cell, and Timestamp/NaT cells."""
    evidence = _evidence()
    evidence.metrics["sa_price_actual"] = float("nan")
    evidence.metrics["max_ic_delta_mw"] = float("nan")
    evidence.metrics["sa_price_delta_pct"] = float("inf")
    evidence.metrics["neg_inf_check"] = float("-inf")
    evidence.price_comparison.loc[1, "actual_rrp"] = float("nan")
    evidence.energy_balance["residual"] = pd.array(
        [pd.NA, 0.0], dtype="object"
    )
    evidence.marginal_analysis["as_at"] = pd.Series(
        [pd.Timestamp("2024-07-28T20:10:00"), pd.NaT]
    )
    return evidence


def test_report_json_sanitises_non_finite_and_pandas_values(tmp_path):
    out = _write(tmp_path, evidence=_non_finite_evidence())

    text = (out / "report.json").read_text(encoding="utf-8")

    def _reject_constant(token):  # bare NaN/Infinity tokens are not strict JSON
        raise AssertionError(f"non-strict JSON constant in report.json: {token}")

    payload = json.loads(text, parse_constant=_reject_constant)
    metrics = payload["metrics"]
    assert metrics["sa_price_actual"] is None  # NaN -> null (not evaluated)
    assert metrics["max_ic_delta_mw"] is None
    # inf is "infinitely wrong", the opposite of "not evaluated" — it must
    # be serialised distinguishably from null
    assert metrics["sa_price_delta_pct"] == "Infinity"
    assert metrics["neg_inf_check"] == "-Infinity"
    tables = payload["tables"]
    assert tables["price_comparison"][1]["actual_rrp"] is None  # NaN cell
    assert tables["energy_balance"][0]["residual"] is None  # pd.NA cell
    assert tables["marginal_analysis"][0]["as_at"] == "2024-07-28T20:10:00"
    assert tables["marginal_analysis"][1]["as_at"] is None  # NaT cell


def test_report_html_renders_non_finite_and_pandas_values(tmp_path):
    out = _write(tmp_path, evidence=_non_finite_evidence())

    html = (out / "report.html").read_text(encoding="utf-8")
    assert "\u2014" in html  # NaN / pd.NA / NaT cells render as em-dash
    assert "<td>Infinity</td>" in html  # inf clearly labelled, not bare "inf"
    assert "<td>-Infinity</td>" in html
    assert "<td>inf</td>" not in html
    assert "<td>-inf</td>" not in html
    assert "2024-07-28T20:10:00" in html  # Timestamp rendered as ISO string


# ---------------------------------------------------------------------------
# report.html
# ---------------------------------------------------------------------------


def test_report_html_is_self_contained(tmp_path):
    out = _write(tmp_path)

    html = (out / "report.html").read_text(encoding="utf-8")
    assert "Grade A" in html
    assert html.count("data:image/png;base64") >= 3
    assert "<script src=" not in html
    assert "http://" not in html
    assert "https://" not in html


def test_report_html_contains_required_sections(tmp_path):
    out = _write(tmp_path)

    html = (out / "report.html").read_text(encoding="utf-8")
    for heading in (
        "Regional prices",
        "DUID dispatch",
        "Interconnector flows",
        "Binding constraints",
        "Energy balance",
        "Marginal mechanism",
        "Metrics",
    ):
        assert heading in html, heading


def test_report_html_grade_banner_colours(tmp_path):
    fail_dir = tmp_path / "fail"
    fail_dir.mkdir()
    out_a = _write(tmp_path)
    out_fail = _write(fail_dir, grade=_grade("FAIL"))

    html_a = (out_a / "report.html").read_text(encoding="utf-8")
    html_fail = (out_fail / "report.html").read_text(encoding="utf-8")
    assert "#2e7d32" in html_a  # A -> green banner
    assert "#c62828" in html_fail  # FAIL -> red banner
    assert "Grade FAIL" in html_fail


def test_report_html_dispatch_delta_table_top_15_only(tmp_path):
    out = _write(tmp_path, evidence=_evidence(n_duids=20))

    html = (out / "report.html").read_text(encoding="utf-8")
    # deltas are 0.1*i so the 15 largest-|delta| units are UNIT05..UNIT19
    assert "UNIT19" in html
    assert "UNIT05" in html
    assert "UNIT04" not in html


# ---------------------------------------------------------------------------
# chart functions are pure and individually testable
# ---------------------------------------------------------------------------


def test_price_comparison_figure_is_pure_figure():
    figure = price_comparison_figure(_evidence())

    assert isinstance(figure, Figure)
    assert len(figure.axes) == 1
    # one actual + one model bar per region
    assert len(figure.axes[0].patches) == 2 * 3


def test_dispatch_scatter_figure_has_identity_line():
    figure = dispatch_scatter_figure(_evidence(n_duids=4))

    assert isinstance(figure, Figure)
    axis = figure.axes[0]
    assert len(axis.collections) == 1  # the scatter
    assert len(axis.collections[0].get_offsets()) == 4
    assert len(axis.lines) == 1  # the y = x reference line


def test_interconnector_flow_figure_paired_bars():
    figure = interconnector_flow_figure(_evidence())

    assert isinstance(figure, Figure)
    assert len(figure.axes[0].patches) == 2 * 2  # actual + model per interconnector


def test_figure_to_data_uri_prefix():
    uri = _figure_to_data_uri(price_comparison_figure(_evidence()))

    assert uri.startswith("data:image/png;base64,")
    assert len(uri) > 100
