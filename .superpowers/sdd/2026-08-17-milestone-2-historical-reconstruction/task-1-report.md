# Task 1 Report: Catalog + record contracts for loss/interconnector MMS tables

## Status

DONE

Commit: `0aea3bf feat: add solver-input MMS tables to catalog`

## What I implemented

- Added `MILESTONE2_MMS_TABLES` with exactly the four new MMSDM table names:
  `MNSP_INTERCONNECTOR`, `INTERCONNECTORCONSTRAINT`, `LOSSMODEL`, and
  `LOSSFACTORMODEL`.
- Added `milestone2_archive_specs(day)`, returning monthly AEMO MMSDM archive
  specs for exactly the eight nempy `RawInputsLoader` tables, in the order
  specified by the task brief.
- Extended `MMS_RECORD_CONTRACTS` for the four new tables.
- Downloaded the four July 2024 archives through `download_immutable`; they are
  cached under `data/raw/aemo/mmsdm/2024-07/` and remain ignored immutable raw
  artifacts.
- Verified each real archive parses to a non-empty DataFrame with
  `INTERCONNECTORID`; also verified `LOSSMODEL` contains `LOSSSEGMENT` and
  `MWBREAKPOINT`.

## What I tested

- Focused unit suite:
  - Command: `.venv\Scripts\python.exe -m pytest tests\unit\test_catalog.py tests\unit\test_mms.py -q`
  - Result: `22 passed in 1.98s`
- Real archive contract/column discovery:
  - Parsed rows: `MNSP_INTERCONNECTOR=76`,
    `INTERCONNECTORCONSTRAINT=225`, `LOSSMODEL=18087`,
    `LOSSFACTORMODEL=411`.
  - All non-empty and all required columns present.
- Full offline suite:
  - Command: `.venv\Scripts\python.exe -m pytest -q`
  - Result: `64 passed, 1 skipped in 21.06s`
  - The one skip was the opt-in `real_aemo` catalog smoke test because
    `PEC_LAB_RUN_REAL_AEMO` was not set. The task's four real archives were
    nevertheless downloaded and checked directly.

## TDD evidence

### RED: initial feature contract

Command:

`.\.venv\Scripts\python.exe -m pytest .\tests\unit\test_catalog.py .\tests\unit\test_mms.py -q`

Result: `8 failed, 14 passed in 2.60s`.

Expected failures showed that `MILESTONE2_MMS_TABLES` and
`milestone2_archive_specs` did not exist and that the four table keys were
absent from `MMS_RECORD_CONTRACTS` (`AttributeError`/`KeyError`).

### GREEN: initial implementation

Command:

`.\.venv\Scripts\python.exe -m pytest .\tests\unit\test_catalog.py .\tests\unit\test_mms.py -q`

Result: `22 passed in 2.50s`.

### RED: real-contract correction

Contract discovery showed the brief's hypothesis for `MNSP_INTERCONNECTOR` was
not the live record ID. I changed the test expectation first, then ran:

`.\.venv\Scripts\python.exe -m pytest .\tests\unit\test_mms.py -q`

Result: `2 failed, 14 passed in 4.27s`. Both failures showed production still
expected `MARKET_CONFIG` rather than the observed `PARTICIPANT_REGISTRATION`.

### GREEN: corrected live contracts

Commands:

- `.\.venv\Scripts\python.exe -m pytest .\tests\unit\test_catalog.py .\tests\unit\test_mms.py -q`
- Real-archive parser/column assertion script using `.venv\Scripts\python.exe`

Results:

- `22 passed in 1.98s`
- All four real archives parsed successfully with the row counts listed above.

## Files changed

- `src/pec_lab/data/catalog.py`
- `src/pec_lab/data/mms.py`
- `tests/unit/test_catalog.py`
- `tests/unit/test_mms.py`
- This report (coordination artifact, not included in the implementation
  commit)

## Contract discovery results

Observed `I` record IDs in the downloaded July 2024 archives:

- `MNSP_INTERCONNECTOR`:
  `("PARTICIPANT_REGISTRATION", "MNSP_INTERCONNECTOR")`
- `INTERCONNECTORCONSTRAINT`:
  `("MARKET_CONFIG", "INTERCONNECTORCONSTRAINT")`
- `LOSSMODEL`: `("MARKET_CONFIG", "LOSSMODEL")`
- `LOSSFACTORMODEL`: `("MARKET_CONFIG", "LOSSFACTORMODEL")`

The first value differs from the task brief's hypothesis and was corrected in
both production and tests. The other three hypotheses matched reality.

## Self-review findings

- Completeness: the constant has exactly four names; the archive function has
  exactly the eight required monthly tables and no NEMDE archive; all four
  contracts are present and verified against source files.
- Quality: implementation follows existing catalog/parser patterns and keeps
  immutable downloads on the existing `download_immutable` path.
- YAGNI: no sqlite build, nempy downloader, PEC logic, new abstraction, or
  dependency was added.
- Test quality: tests exercise the public catalog output, exact filenames/order,
  AEMO DVD URL construction, contract mappings, and parser behavior using real
  parser inputs. Direct source checks additionally exercised all four downloaded
  archives and required columns.
- Pristine output: the redirected full-suite output contained only pytest
  progress/summary and the expected skip reason.

## Issues / concerns

None. The brief's `MNSP_INTERCONNECTOR` record-class hypothesis was the only
discrepancy; source discovery resolved it to `PARTICIPANT_REGISTRATION`.
