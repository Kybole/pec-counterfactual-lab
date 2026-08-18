# Task 2 Report: Nempy-compatible MMS sqlite builder

## What I implemented

- Added `SOLVER_MMS_TABLES` with the exact amended nine-table contract, including `DISPATCHINTERCONNECTORRES`.
- Added `build_solver_database(zip_paths, db_path, event_day)`, which deterministically rebuilds a sqlite cache, creates Nempy's declared tables, derives every inserted column list from Nempy's table objects, parses only local immutable MMSDM zips, and returns the database path.
- Filtered `DISPATCHLOAD`, `DISPATCHREGIONSUM`, and `DISPATCHINTERCONNECTORRES` inclusively from event-day midnight through 04:00 the following day.
- Normalised `SETTLEMENTDATE`, `START_DATE`, `END_DATE`, and `EFFECTIVEDATE` to Nempy's exact `%Y/%m/%d %H:%M:%S` text representation. The formatter uses Python datetimes so AEMO's `2999/12/31` sentinel remains valid outside pandas' nanosecond range.
- Preserved all real loss-model rows despite incomplete primary keys in Nempy 3.0.3. Nempy omits `LOSSSEGMENT` from the `LOSSMODEL` key and `REGIONID` from the `LOSSFACTORMODEL` key; the builder recreates those two tables with Nempy's declared columns/types but without the invalid uniqueness constraints, matching the effective schema produced by Nempy's own `set_data(...)/to_sql(if_exists="replace")` path.
- Added four new C/I/D synthetic fixture zips and extended the existing timed/unit fixtures with the selected interval, market-day boundaries, and the 2999 end-date sentinel.
- Added fixture-driven unit tests and a skip-if-missing real-AEMO integration test that exercises all eight Nempy getters used by `RawInputsLoader`.

## What I tested + results

- Focused unit suite: `.venv\Scripts\python.exe -m pytest tests\unit\test_mms_db.py -q` — **4 passed in 3.68s**.
- Real-data integration: `.venv\Scripts\python.exe -m pytest tests\integration\test_mms_db_build.py -q --durations=1` — **1 passed in 67.95s**; the test body took **66.90s**. It ran against all nine local July 2024 zips and was not skipped.
- Full offline suite: `.venv\Scripts\python.exe -m pytest -m "not real_aemo" -q` — **68 passed, 2 deselected in 18.59s**.
- Fresh post-commit complete suite: `.venv\Scripts\python.exe -m pytest -q --durations=1` — **69 passed, 1 expected live-network smoke test skipped in 87.07s**; the real database integration ran again and took **66.71s**.
- Test output contained no pytest warnings or application errors. The known PowerShell harness `Add-Content : Stream was not readable` noise occurred after successful commands and was ignored per the brief.

## TDD Evidence

### RED

1. Command: `.venv\Scripts\python.exe -m pytest tests\unit\test_mms_db.py -q`
   - Result: collection failed with `ModuleNotFoundError: No module named 'pec_lab.data.mms_db'`.
   - Expected because the requested module and interfaces did not yet exist.
2. Command: `.venv\Scripts\python.exe -m pytest tests\integration\test_mms_db_build.py -q --durations=1`
   - Result: failed with `OutOfBoundsDatetime: 2999/12/31 00:00:00`.
   - Expected regression signal after real AEMO data exposed pandas' datetime range limitation.
3. Command after adding the 2999 fixture regression: `.venv\Scripts\python.exe -m pytest tests\unit\test_mms_db.py -q`
   - Result: 3 failed with the same `OutOfBoundsDatetime`, proving the focused fixture reproduced the real-data failure.

### GREEN

1. Initial fixture behavior: focused suite passed **4 tests in 3.48s** after the minimal builder implementation.
2. Future-date fix: focused suite passed **4 tests in 3.68s** after replacing pandas datetime conversion with exact Python datetime parsing/formatting.
3. Real-data integration passed **1 test in 67.95s**, followed by the full offline suite passing **68 tests** with **2 real-AEMO tests deselected**.

## Files changed

- `src/pec_lab/data/mms_db.py`
- `tests/unit/test_mms_db.py`
- `tests/integration/test_mms_db_build.py`
- `tests/fixtures/mms/sample_mnsp_interconnector.zip`
- `tests/fixtures/mms/sample_interconnectorconstraint.zip`
- `tests/fixtures/mms/sample_lossmodel.zip`
- `tests/fixtures/mms/sample_lossfactormodel.zip`
- `tests/fixtures/mms/sample_dispatchload.zip`
- `tests/fixtures/mms/sample_dispatchregionsum.zip`
- `tests/fixtures/mms/sample_dispatchinterconnectorres.zip`
- `tests/fixtures/mms/sample_dudetailsummary.zip`
- `.superpowers/sdd/2026-08-17-milestone-2-historical-reconstruction/task-2-report.md`

## Notes on Nempy query semantics relied on

- `DISPATCHREGIONSUM`, `DISPATCHLOAD`, and supporting `DISPATCHINTERCONNECTORRES`: exact text equality on `SETTLEMENTDATE`.
- `DUDETAILSUMMARY`: installed Nempy 3.0.3 filters only `START_DATE <= interval`, sorts by start date, and keeps the latest row per DUID. It does not apply the documented `END_DATE` filter.
- `INTERCONNECTOR`: no interval filtering; returns the whole table.
- `MNSP_INTERCONNECTOR`: takes rows effective on or before the interval, chooses the highest version per effective date, then the latest effective date for each `INTERCONNECTORID`/`LINKID`.
- `INTERCONNECTORCONSTRAINT`, `LOSSMODEL`, and `LOSSFACTORMODEL`: apply latest-effective-date/highest-version selection, then inner-join the selected rows to exact-interval `DISPATCHINTERCONNECTORRES` interconnector IDs.
- All date comparisons are sqlite text comparisons, so exact zero-padded slash-formatted timestamps are required.

## Self-review findings

- Completeness: every amended brief requirement is covered, including the load-bearing names, all nine local sources, the 04:00 inclusive boundary, deterministic rebuild, dynamic Nempy columns, exact text dates, real getter path, and local-archive skip gate.
- Quality: connections close in `finally`; input raw files are only read; the generated database is the only mutable artifact; missing required mappings fail explicitly through dictionary lookup.
- YAGNI: the module contains only database construction and the two compatibility helpers required by real July 2024 data. No downloader, solver, canonical model, or unrelated abstraction was added.
- Test fidelity: tests use actual sqlite and Nempy readers without mocks. Fixtures include repeated loss segments/factors, a future sentinel date, exact selected-interval rows, and both sides of the market-day cutoff.
- Pristine output: focused, integration, and offline suites passed without test warnings.

## Issues/concerns

- No unresolved blocker. The Nempy 3.0.3 loss-table primary-key defect is handled explicitly and regression-tested; later Nempy upgrades should re-check whether this compatibility step remains necessary.
- The updated brief still says "8 solver tables" in a few prose/docstring locations even though its load-bearing tuple and amended behavior contain nine; implementation follows the amended nine-table contract.
- Unrelated pre-existing untracked scripts/text files remain untouched.

## Fix round 1

### What changed

- Timed dispatch tables now filter `INTERVENTION` numerically to case `0` before Nempy's column projection, preventing intervention/non-intervention primary-key collisions and ensuring the non-intervention run is loaded.
- Database rebuilds now occur in a unique temporary sqlite file in the destination directory. The connection is closed and `os.replace` publishes the completed database atomically; parsing/build failures delete only the temporary file and leave any existing database byte-identical.
- The Nempy loss-table compatibility workaround now inspects each installed table object's declared `table_columns` and `table_primary_keys`. It relaxes a table only when `LOSSSEGMENT` or `REGIONID` exists but is missing from the respective primary key, and skips future Nempy schemas that declare complete keys.
- Added regression tests for dual intervention rows, failed-build preservation, and loss-workaround version gating.

### Tests run

- RED intervention test: `.venv\Scripts\python.exe -m pytest tests\unit\test_mms_db.py -q` — **1 failed, 4 passed** with the expected duplicate `DISPATCHLOAD` primary-key error.
- GREEN intervention test: same command — **5 passed in 4.97s**.
- RED atomic rebuild test: same command — **1 failed, 5 passed** because the existing database bytes changed after a corrupt-zip failure.
- GREEN atomic rebuild test: same command — **6 passed in 5.42s**.
- RED workaround gate test: same command — **1 failed, 6 passed** because unconditional table recreation removed marker indexes.
- Final focused unit suite: same command — **7 passed in 4.84s** after the final test-structure review.
- Real-data integration: `.venv\Scripts\python.exe -m pytest tests\integration\test_mms_db_build.py -q --durations=1` — **1 passed in 78.19s**; test body **77.24s**.
- Full offline suite: `.venv\Scripts\python.exe -m pytest -m "not real_aemo" -q` — **71 passed, 2 deselected in 20.29s**.
