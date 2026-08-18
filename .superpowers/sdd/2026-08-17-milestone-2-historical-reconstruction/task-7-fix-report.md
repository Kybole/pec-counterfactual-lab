# Task 7 Fix Report: report provenance fail-closed + non-finite sanitisation

Fixes for two Important review findings (I1, I2) plus Minor M2 against Task 7's
validation report writer (review context commit `764f89f`; verified unchanged in
the working tree before starting despite `fa79556`/`60c0385` landing since).

## Finding I1 — git-error provenance now fails closed

`src/pec_lab/validation/report.py`:

- Removed the `try/except RuntimeError -> project_commit = None` wrapper around
  `generation_code_commit()` in `_build_provenance`. Git errors now propagate as
  `RuntimeError`, matching the fail-closed precedent in
  `src/pec_lab/data/manifest.py` (which itself still returns `None` only in
  genuinely git-unavailable environments, i.e. no git binary — that established
  nullable behaviour is retained unchanged by calling it directly).
- No opt-in render-without-git parameter was added: the review notes no
  legitimate context exists today, so none was invented.
- `write_validation_report` now renders both artifacts fully in memory
  (`report.json` text and `report.html` text) **before** creating
  `scenario_dir/validation/` or writing anything, so a provenance or rendering
  failure leaves no partial artifacts (not even an empty `validation/` dir).

## Finding I2 — NaN/inf/pandas-scalar sanitisation implemented and tested

- `_jsonable` now handles:
  - `pd.NA` / `pd.NaT` -> `null`;
  - `pd.Timestamp` -> ISO-8601 string;
  - NaN -> `null` (unchanged: "not evaluated");
  - **inf/-inf -> string sentinels `"Infinity"` / `"-Infinity"`** — previously
    inf collapsed to `null`, making "infinitely wrong" (e.g.
    `sa_price_delta_pct` when actual SA RRP is 0) indistinguishable from
    "not evaluated". Output remains strict JSON (`allow_nan=False` retained).
- `_format_cell` (HTML) now renders:
  - NaN / `pd.NA` / `pd.NaT` / `None` -> em-dash (NA/NaT previously fell
    through to `str()`, rendering `<NA>`/`NaT`);
  - inf -> labelled `Infinity` / `-Infinity` cell (previously bare `inf`);
  - `pd.Timestamp` -> ISO string, consistent with the JSON output.

## Minor M2 — malformed solve_metadata.json degrades to None

`_read_solve_metadata_nempy_version` wraps the read/parse in
`try/except (OSError, json.JSONDecodeError)` and rejects non-dict payloads,
returning `None` instead of raising. This is deliberate asymmetry with I1:
solve metadata is an optional convenience input; git provenance is required.

## TDD

Failing tests written first and verified red for the expected reasons:

- git-error test failed with `DID NOT RAISE` (writer swallowed the error);
- sanitisation tests failed with `TypeError: Object of type Timestamp is not
  JSON serializable` at dump time;
- malformed-metadata tests failed with `JSONDecodeError` / `AttributeError`.

Red run: `5 failed, 14 passed`. Then implemented; green.

## New tests (tests/unit/test_validation_report.py)

1. `test_writer_fails_closed_on_git_error_without_partial_artifacts` —
   monkeypatches `report.generation_code_commit` to raise `RuntimeError`,
   asserts the writer raises and `scenario_dir/validation/` does not exist.
2. `test_malformed_solve_metadata_degrades_to_none` (x2, parametrised over
   `"{not valid json"` and `"[]"`) — asserts `nempy_version: null`, no raise.
3. `test_report_json_sanitises_non_finite_and_pandas_values` — evidence with
   NaN metrics (`sa_price_actual`, `max_ic_delta_mw`), inf and -inf metrics,
   a NaN table cell, a `pd.NA` cell, and `pd.Timestamp`/`pd.NaT` cells;
   asserts strict-JSON parse (bare `NaN`/`Infinity` tokens rejected via
   `parse_constant`), NaN/NA/NaT -> `null`, inf -> `"Infinity"`/`"-Infinity"`,
   Timestamp -> ISO string.
4. `test_report_html_renders_non_finite_and_pandas_values` — em-dash present,
   `<td>Infinity</td>`/`<td>-Infinity</td>` present, bare `<td>inf</td>`
   absent, ISO timestamp present.

Tests do not depend on `grading.py` reason/metric shapes (grades are
constructed directly), so the recent BDOF binding-coverage changes (`60c0385`)
are unaffected and unasserted here.

## Test results

- `tests/unit/test_validation_report.py`: **19 passed** (14 pre-existing + 5 new).
- Full offline suite `.venv\Scripts\python.exe -m pytest tests/unit
  tests/integration -q`: **157 passed, 1 skipped** (baseline 152 passed,
  1 skipped, + 5 new; skip is the `PEC_LAB_RUN_REAL_AEMO`-gated live smoke test).

## Deviations / notes

- None from the fix brief. Explicitly left alone as instructed: hardcoded
  `_TABLE_NAMES`, the `matplotlib.use("Agg")` import side effect, and all
  other modules.
- Files touched: `src/pec_lab/validation/report.py`,
  `tests/unit/test_validation_report.py`, this report.
