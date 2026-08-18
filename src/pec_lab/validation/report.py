"""Graded validation report rendering (Milestone 2 visualisation deliverable).

This layer only *renders* the evidence computed by
:mod:`pec_lab.validation.comparison` and the grade from
:mod:`pec_lab.validation.grading` — no dispatch, pricing or constraint maths
happens here (AGENTS.md section 20 spirit). Outputs under
``scenario_dir/validation/``:

- ``report.json`` — machine-readable grade, reasons, metrics, per-check
  tables and provenance;
- ``report.html`` — fully self-contained (inline CSS, figures embedded as
  base64 PNG data URIs, no scripts, no external URLs).

Chart-generation functions are pure (``evidence -> matplotlib Figure``) and
individually unit-testable.
"""

from __future__ import annotations

import base64
import html
import io
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")  # explicit non-GUI backend; report rendering is headless

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from pec_lab.data.manifest import generation_code_commit
from pec_lab.domain.results import DispatchResult
from pec_lab.validation.comparison import ValidationEvidence
from pec_lab.validation.grading import ValidationGrade

TOP_DISPATCH_DELTAS = 15

_GRADE_COLOURS = {
    "A": "#2e7d32",  # green
    "B": "#afb42b",  # yellow-green
    "C": "#ef6c00",  # orange
    "FAIL": "#c62828",  # red
}

_TABLE_NAMES = (
    "price_comparison",
    "dispatch_comparison",
    "interconnector_comparison",
    "constraint_comparison",
    "energy_balance",
    "marginal_analysis",
)


# ---------------------------------------------------------------------------
# chart functions (pure: evidence -> Figure)
# ---------------------------------------------------------------------------


def price_comparison_figure(evidence: ValidationEvidence) -> Figure:
    """Actual-vs-model regional price bar chart (log-friendly linear scale)."""
    frame = evidence.price_comparison
    figure = Figure(figsize=(6.4, 3.2))
    axis = figure.add_subplot(111)
    positions = np.arange(len(frame))
    width = 0.38
    axis.bar(positions - width / 2, frame["actual_rrp"], width, label="Actual RRP",
             color="#455a64")
    axis.bar(positions + width / 2, frame["model_price"], width, label="Model price",
             color="#1e88e5")
    axis.set_xticks(positions)
    axis.set_xticklabels(frame["region"])
    axis.set_ylabel("$/MWh")
    axis.set_title("Regional prices: actual vs model")
    axis.legend()
    return figure


def dispatch_scatter_figure(evidence: ValidationEvidence) -> Figure:
    """Per-DUID dispatch scatter (actual vs model) with a y = x line."""
    frame = evidence.dispatch_comparison
    figure = Figure(figsize=(4.8, 4.8))
    axis = figure.add_subplot(111)
    axis.scatter(frame["actual_mw"], frame["model_mw"], s=12, alpha=0.6,
                 color="#1e88e5")
    values = pd.concat([frame["actual_mw"], frame["model_mw"]])
    low = float(min(0.0, values.min())) if not values.empty else 0.0
    high = float(values.max()) if not values.empty else 1.0
    axis.plot([low, high], [low, high], color="#c62828", linewidth=1.0,
              label="y = x")
    axis.set_xlabel("Actual MW (TOTALCLEARED)")
    axis.set_ylabel("Model MW")
    axis.set_title("DUID dispatch: actual vs model")
    axis.legend()
    return figure


def interconnector_flow_figure(evidence: ValidationEvidence) -> Figure:
    """Paired actual/model bars per interconnector (sign = direction)."""
    frame = evidence.interconnector_comparison
    figure = Figure(figsize=(6.4, 3.2))
    axis = figure.add_subplot(111)
    positions = np.arange(len(frame))
    width = 0.38
    axis.bar(positions - width / 2, frame["actual_flow"], width,
             label="Actual MWFLOW", color="#455a64")
    axis.bar(positions + width / 2, frame["model_flow"], width,
             label="Model flow", color="#1e88e5")
    axis.axhline(0.0, color="#000000", linewidth=0.6)
    axis.set_xticks(positions)
    axis.set_xticklabels(frame["id"], rotation=20, ha="right")
    axis.set_ylabel("MW")
    axis.set_title("Interconnector flows: actual vs model")
    axis.legend()
    return figure


def _figure_to_data_uri(figure: Figure) -> str:
    """Render a figure to an embedded base64 PNG data URI."""
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", dpi=110, bbox_inches="tight")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


# ---------------------------------------------------------------------------
# report.json
# ---------------------------------------------------------------------------


def _jsonable(value: Any) -> Any:
    """Convert numpy/pandas scalars and non-finite floats to JSON-native
    values, recursively.

    NaN and pandas missing markers (``pd.NA``/``pd.NaT``) mean "not
    evaluated" and map to ``null``. Infinity means "infinitely wrong" — the
    opposite signal — so it is kept distinguishable as the string sentinels
    ``"Infinity"``/``"-Infinity"``. Timestamps become ISO strings.
    """
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float):
        if math.isnan(value):
            return None
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
    return value


def _read_solve_metadata_nempy_version(scenario_dir: Path) -> str | None:
    """Best-effort read of an *optional* convenience input; malformed or
    unreadable metadata degrades to ``None`` (unlike required git provenance,
    which fails closed)."""
    metadata_path = scenario_dir / "model" / "solve_metadata.json"
    if not metadata_path.is_file():
        return None
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(metadata, dict):
        return None
    version = metadata.get("nempy_version")
    return str(version) if version is not None else None


def _build_provenance(
    result: DispatchResult, scenario_dir: Path, nempy_version: str | None
) -> dict[str, Any]:
    if nempy_version is None:
        nempy_version = _read_solve_metadata_nempy_version(scenario_dir)
    # Fail closed on git errors, matching the manifest layer's precedent:
    # a provenance-bearing artifact must not render with silently-missing
    # provenance. `generation_code_commit()` itself returns None only in
    # git-unavailable environments and raises on actual git failures.
    project_commit = generation_code_commit()
    return {
        "project_commit": project_commit,
        "nempy_version": nempy_version,
        "solver_name": result.solver_name,
        "interval": result.interval.isoformat(),
        "over_constrained_rerun": result.over_constrained_rerun,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def _build_report_payload(
    evidence: ValidationEvidence,
    grade: ValidationGrade,
    result: DispatchResult,
    scenario_dir: Path,
    nempy_version: str | None,
) -> dict[str, Any]:
    tables = {
        name: getattr(evidence, name).to_dict(orient="records")
        for name in _TABLE_NAMES
    }
    return _jsonable(
        {
            "grade": grade.grade,
            "reasons": list(grade.reasons),
            "metrics": evidence.metrics,
            "tables": tables,
            "provenance": _build_provenance(result, scenario_dir, nempy_version),
        }
    )


# ---------------------------------------------------------------------------
# report.html
# ---------------------------------------------------------------------------

_CSS = """
body { font-family: Segoe UI, Arial, sans-serif; margin: 2em auto; max-width: 70em;
       color: #212121; }
h1 { font-size: 1.4em; } h2 { font-size: 1.15em; margin-top: 1.6em; }
.banner { color: #ffffff; padding: 0.8em 1.2em; border-radius: 6px;
          font-size: 1.5em; font-weight: bold; }
.reasons { background: #f5f5f5; border-left: 4px solid #9e9e9e; padding: 0.6em 1em; }
table { border-collapse: collapse; margin: 0.6em 0; }
th, td { border: 1px solid #bdbdbd; padding: 0.25em 0.7em; text-align: right; }
th { background: #eceff1; } td:first-child, th:first-child { text-align: left; }
img { max-width: 100%; border: 1px solid #e0e0e0; margin: 0.4em 0; }
.provenance { color: #616161; font-size: 0.85em; margin-top: 2em; }
"""


def _format_cell(value: Any) -> str:
    if (
        value is None
        or value is pd.NA
        or value is pd.NaT
        or (isinstance(value, float) and math.isnan(value))
    ):
        return "—"
    if isinstance(value, (bool, np.bool_)):
        return "yes" if value else "no"
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, (float, np.floating)):
        if math.isinf(value):
            # label infinity explicitly, consistent with the JSON sentinel
            return "Infinity" if value > 0 else "-Infinity"
        return f"{value:,.2f}"
    return html.escape(str(value))


def _table_html(frame: pd.DataFrame) -> str:
    headers = "".join(f"<th>{html.escape(str(col))}</th>" for col in frame.columns)
    rows = []
    for _, row in frame.iterrows():
        cells = "".join(f"<td>{_format_cell(value)}</td>" for value in row)
        rows.append(f"<tr>{cells}</tr>")
    return f"<table><thead><tr>{headers}</tr></thead><tbody>{''.join(rows)}</tbody></table>"


def _metrics_table_html(metrics: dict[str, float]) -> str:
    frame = pd.DataFrame(
        {"metric": list(metrics.keys()), "value": list(metrics.values())}
    )
    return _table_html(frame)


def _top_dispatch_deltas(evidence: ValidationEvidence) -> pd.DataFrame:
    frame = evidence.dispatch_comparison
    order = frame["delta"].abs().sort_values(ascending=False).index
    return frame.loc[order].head(TOP_DISPATCH_DELTAS).reset_index(drop=True)


def _render_html(
    evidence: ValidationEvidence,
    grade: ValidationGrade,
    provenance: dict[str, Any],
) -> str:
    colour = _GRADE_COLOURS.get(grade.grade, _GRADE_COLOURS["FAIL"])
    reasons = "".join(f"<li>{html.escape(reason)}</li>" for reason in grade.reasons)
    provenance_items = ", ".join(
        f"{html.escape(str(key))}: {html.escape(str(value))}"
        for key, value in provenance.items()
    )
    sections = [
        "<!DOCTYPE html>",
        "<html><head><meta charset='utf-8'>",
        "<title>Historical validation report</title>",
        f"<style>{_CSS}</style></head><body>",
        "<h1>Historical validation report</h1>",
        f"<div class='banner' style='background:{colour}'>"
        f"Grade {html.escape(grade.grade)}</div>",
        f"<div class='reasons'><ul>{reasons}</ul></div>",
        "<h2>Regional prices</h2>",
        f"<img alt='Regional price comparison' "
        f"src='{_figure_to_data_uri(price_comparison_figure(evidence))}'>",
        _table_html(evidence.price_comparison),
        "<h2>DUID dispatch</h2>",
        f"<img alt='DUID dispatch scatter' "
        f"src='{_figure_to_data_uri(dispatch_scatter_figure(evidence))}'>",
        f"<h3>Top {TOP_DISPATCH_DELTAS} absolute dispatch deltas</h3>",
        _table_html(_top_dispatch_deltas(evidence)),
        "<h2>Interconnector flows</h2>",
        f"<img alt='Interconnector flow comparison' "
        f"src='{_figure_to_data_uri(interconnector_flow_figure(evidence))}'>",
        _table_html(evidence.interconnector_comparison),
        "<h2>Binding constraints</h2>",
        _table_html(evidence.constraint_comparison),
        "<h2>Energy balance</h2>",
        _table_html(evidence.energy_balance),
        "<h2>Marginal mechanism</h2>",
        _table_html(evidence.marginal_analysis),
        "<h2>Metrics</h2>",
        _metrics_table_html(evidence.metrics),
        f"<p class='provenance'>{provenance_items}</p>",
        "</body></html>",
    ]
    return "\n".join(sections)


# ---------------------------------------------------------------------------
# entry point
# ---------------------------------------------------------------------------


def write_validation_report(
    evidence: ValidationEvidence,
    grade: ValidationGrade,
    result: DispatchResult,
    scenario_dir: Path,
    *,
    nempy_version: str | None = None,
) -> Path:
    """Write ``report.json`` and ``report.html`` under ``scenario_dir/validation/``.

    ``nempy_version`` may be passed explicitly; otherwise it is read from
    ``scenario_dir/model/solve_metadata.json`` when that file exists. Returns
    the ``validation/`` output directory containing both files.

    Raises :class:`RuntimeError` when git provenance cannot be established
    (fail closed, per the manifest-layer precedent). Both artifacts are
    fully rendered in memory before anything is written, so a provenance or
    rendering failure leaves no partial output behind.
    """
    scenario_dir = Path(scenario_dir)
    output_dir = scenario_dir / "validation"

    payload = _build_report_payload(evidence, grade, result, scenario_dir, nempy_version)
    json_text = json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n"
    html_text = _render_html(evidence, grade, payload["provenance"])

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "report.json").write_text(json_text, encoding="utf-8")
    (output_dir / "report.html").write_text(html_text, encoding="utf-8")
    return output_dir
