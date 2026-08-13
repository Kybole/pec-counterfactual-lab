# Task 10 Report: 28 July 2024 Acceptance Workflow

## Status

BLOCKED: live AEMO access failed before the first source archive could be downloaded. The failure was `urllib.error.URLError: <urlopen error [WinError 10061] No connection could be made because the target machine actively refused it>` while opening the 28 July 2024 NEMDE archive.

Controller rerun command (with network escalation):

    py -3.11 -m pec_lab.cli.prepare_event --date 2024-07-28 --event-id 2024-07-28-sa-scarcity --start 17:00 --end 21:00

## Selected interval and reason

Not available. The event preparation command did not download the first source artifact, so it could not calculate diagnostics or select an interval. No scenario folder was created.

## Source artifacts used

None. The pipeline was configured to retrieve these eight immutable source contracts: one `NemSpdOutputs_20240728_loaded.zip` NEMDE daily archive and July 2024 MMSDM archives for `DISPATCHPRICE`, `DISPATCHINTERCONNECTORRES`, `DISPATCHCONSTRAINT`, `DISPATCHLOAD`, `DISPATCHREGIONSUM`, `DUDETAILSUMMARY`, and `INTERCONNECTOR`.

## Acceptance script output

Not run because no selected scenario fixture exists. Assertions were not edited or weakened.

## No-download rerun result

Not run because the immutable raw cache does not contain the required live artifacts.

## Tests

`py -3.11 -m pytest -m "not real_aemo" -v` passed: 30 passed, 1 deselected.

The opt-in smoke test was added exactly as specified at `tests/integration/test_real_aemo_catalog_smoke.py`, but its live run was not attempted after the event-preparation request demonstrated the environment's blocked AEMO connection.

## Git status and raw/cache check

`git status --short` shows only `README.md` and `tests/integration/test_real_aemo_catalog_smoke.py`. No files under `data/raw/` or `data/cache/` are tracked; `git ls-files` lists only `data/raw/.gitkeep` and `data/cache/.gitkeep`. The failed download left only ignored empty directory structure under `data/raw/aemo/nemde/2024-07-28/`.

## Files changed

- `README.md`
- `tests/integration/test_real_aemo_catalog_smoke.py`
- `.superpowers/sdd/2026-08-13-milestone-1-event-ingestion/task-10-report.md`

## Self-review

The new smoke test matches the task brief verbatim. The README usage and data-volume notes match the required command and cache policy. No raw AEMO bytes, cache files, solver code, validation grades, PEC behaviour, or downstream milestone behaviour were added.

## Concerns

The real acceptance run, frozen scenario, live smoke test, cached reproducibility check, and required freeze commit cannot be completed until the controller reruns the command with network access. The source cache remains intentionally uncommitted.

## Fix Addendum: MMSDM Live Source Contract

### Status

FIXED: `src/pec_lab/data/mms.py` now maps each approved Milestone 1 catalog key to AEMO's observed `(record class, record type)` pair and requires both fields when reading `I` and `D` records. `INTERCONNECTOR.REGIONFROM` and `INTERCONNECTOR.REGIONTO` are normalised to the existing canonical `fromregion` and `toregion` output columns.

### Files changed

- `src/pec_lab/data/mms.py`
- `tests/unit/test_mms.py`
- `tests/fixtures/mms/sample_dispatchprice.zip`
- `tests/fixtures/mms/sample_dispatchinterconnectorres.zip`
- `tests/fixtures/mms/sample_dispatchconstraint.zip`
- `tests/fixtures/mms/sample_dispatchload.zip`
- `tests/fixtures/mms/sample_dispatchregionsum.zip`
- `tests/fixtures/mms/sample_dudetailsummary.zip`
- `tests/fixtures/mms/sample_interconnector.zip`
- `.superpowers/sdd/2026-08-13-milestone-1-event-ingestion/task-10-report.md`

The compact test ZIPs were mechanically updated to mirror the observed live MMSDM section/table headers; no `data/raw` or `data/cache` source bytes were modified.

### RED test command/output summary

    py -3.11 -m pytest tests/unit/test_mms.py::test_parse_mms_zip_accepts_live_mmsdm_record_contracts -v

Result: 5 failed and 2 passed. The five dispatch catalog keys failed with `ValueError: No I record found for <catalog key>`, reproducing the live `DISPATCHPRICE` mismatch. `DUDETAILSUMMARY` and `INTERCONNECTOR` initially passed because their record types match their catalog keys; a regression assertion was added to require their observed record classes too.

### GREEN command/output summary

    py -3.11 -m pytest tests/unit/test_mms.py tests/integration/test_prepare_event_pipeline.py -v

Result: 12 passed. Coverage includes all seven observed MMSDM record contracts, metadata-section discrimination, `REGIONFROM`/`REGIONTO` canonicalisation, and the offline event-preparation pipeline.

### Prepare-event result

    py -3.11 -m pec_lab.cli.prepare_event --date 2024-07-28 --event-id 2024-07-28-sa-scarcity --start 17:00 --end 21:00 --no-download

The cached live run produced no parser error or output but exceeded both a 120-second run and a subsequent 600-second run, each ending with command timeout. It therefore did not complete the acceptance fixture within the available execution bound.

### Concerns

The MMS parser/schema mismatch is covered and fixed. The full cached real acceptance still needs a controller run with a longer execution allowance (or profiling of NEMDE extraction) before scenario creation can be asserted. Raw archives and caches remain uncommitted.
