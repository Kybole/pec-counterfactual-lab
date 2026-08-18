# Task 7 Report: Validation report + HTML visualisation

## What was implemented

- `src/pec_lab/validation/report.py`
  - `write_validation_report(evidence, grade, result, scenario_dir, *, nempy_version=None) -> Path` writing `report.json` and `report.html` under `scenario_dir/validation/` and returning that directory.
  - `report.json`: keys `{grade, reasons, metrics, tables, provenance}`. `tables` holds all six evidence frames as `to_dict(orient="records")` under their `ValidationEvidence` field names. A `_jsonable` sanitiser converts numpy scalars to native types and NaN/inf to `null` (JSON written with `allow_nan=False` so the output is strictly valid JSON).
  - `provenance`: `project_commit` (via `generation_code_commit()`, `None` if git errors — a report render must not fail on git trouble), `nempy_version` (explicit argument wins, else read from `scenario_dir/model/solve_metadata.json` when present, else `null`), `solver_name`, `interval` (ISO), `over_constrained_rerun`, `generated_at_utc`.
  - `report.html`: self-contained — inline CSS only, three figures embedded as base64 PNG data URIs, no `<script`, no external URLs. Sections: colour-coded grade banner (A `#2e7d32` green, B `#afb42b` yellow-green, C `#ef6c00` orange, FAIL `#c62828` red) + reasons list, regional price bar chart + table, DUID dispatch scatter (with y=x line) + top-15 absolute-delta table, interconnector paired bars + table, binding-constraint agreement table, energy balance table, marginal mechanism table, metrics table, provenance footer.
  - Pure chart functions `price_comparison_figure`, `dispatch_scatter_figure`, `interconnector_flow_figure` (each `evidence -> matplotlib Figure`) plus one shared `_figure_to_data_uri(fig)` helper. Figures are built with `matplotlib.figure.Figure` directly (no pyplot global state); `matplotlib.use("Agg")` is set explicitly at module import.
  - No dispatch/pricing/constraint maths — the module only renders frames and metrics computed by `comparison.py`/`grading.py` (AGENTS.md §20 spirit).
- `pyproject.toml`: added `matplotlib>=3.8,<4` with the one-line justification comment (render validation diagnostics; standard scientific plotting; no second dataframe stack). matplotlib was pre-installed in `.venv` by the coordinator, so no pip install was run.
- `src/pec_lab/validation/__init__.py`: exports `write_validation_report` alongside the Task 6 names.

## TDD

Failing tests written first; the initial run failed with `ModuleNotFoundError: No module named 'pec_lab.validation.report'` (expected reason), then the implementation was added.

## Test results

- `tests/unit/test_validation_report.py`: **14 passed in 13.39s** — report.json keys/tables/provenance (6 tests incl. numpy-bool JSON conversion, solve_metadata read, explicit-argument override, null-when-absent), report.html self-containment (grade string, ≥3 data URIs, no `<script src=`/`http://`/`https://`), required section headings, A-vs-FAIL banner colours, top-15 delta-table truncation (UNIT04 of 20 excluded), and 4 pure-chart tests (bar counts, scatter point count + identity line, paired bars, data-URI prefix).
- Full offline suite `tests/unit tests/integration -q`: **interrupted — 2 collection errors** from Task 5's in-progress files (`tests/unit/test_reconstruction.py` imports `pec_lab.historical.reconstruction`, `tests/integration/test_reconstruct_cli.py` imports `pec_lab.cli.reconstruct`; neither module exists yet). Unrelated to this task.
- Rerun excluding those two: **1 failed, 124 passed, 1 skipped** — the failure is `tests/unit/test_scenario_builder.py::test_frozen_rerun_tolerates_model_and_validation_outputs`, a Task 5-owned in-progress TDD test requiring a `scenario_builder.py` change that has not landed. Also unrelated.
- Rerun excluding all three Task 5 test files: **118 passed, 1 skipped in 119.21s** (skip is the `PEC_LAB_RUN_REAL_AEMO`-gated live-AEMO smoke test). No failures attributable to this task.

## Deviations from the brief / judgement calls

1. **No pip install run**: matplotlib was pre-installed in `.venv` by the coordinator; the `pyproject.toml` constraint was still added as specified.
2. **`validation/__init__.py` touched** (not in the brief's file list): added the `write_validation_report` export for parity with Task 6's public names. No other agent owns this file.
3. **Return value**: the brief says `-> Path` without specifying which; the writer returns the `validation/` output directory (contains both artifacts), documented in the docstring.
4. **Provenance is broader than the brief's minimum** (project commit + nempy version): also records solver name, interval, over-constrained-rerun flag and a UTC generation timestamp — all render-side facts taken from `DispatchResult`, no new computation.
5. **git failure tolerance**: `generation_code_commit()` raising `RuntimeError` yields `project_commit: null` rather than failing the report write. Reviewer may prefer hard failure for frozen-scenario runs; the manifest layer already enforces cleanliness at freeze time.
6. **NaN handling**: NaN/inf metric or cell values become JSON `null` (and an em-dash in HTML). Real evidence can contain NaN (e.g. `sa_price_actual` when SA1 is absent), and strict JSON cannot carry NaN.

## Files touched (all owned by this task)

- `pyproject.toml` (matplotlib dependency)
- `src/pec_lab/validation/report.py` (new)
- `src/pec_lab/validation/__init__.py` (export added)
- `tests/unit/test_validation_report.py` (new)
- `.superpowers/sdd/2026-08-17-milestone-2-historical-reconstruction/task-7-report.md` (this report)

No Task 5 paths (`src/pec_lab/historical/reconstruction.py`, `src/pec_lab/cli/reconstruct.py`, `tests/unit/test_reconstruction.py`, `tests/unit/test_scenario_builder.py`, `tests/integration/test_reconstruct_cli.py`) were modified.
