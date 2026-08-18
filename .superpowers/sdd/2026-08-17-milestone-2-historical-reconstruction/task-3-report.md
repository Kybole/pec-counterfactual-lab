# Task 3 Report: DispatchResult domain type + DispatchEngine interface

**Status:** COMPLETE  
**Branch:** `milestone-2-historical-reconstruction`  
**Commit:** `6ced4ee` — feat: add DispatchEngine interface and DispatchResult domain type

## What was implemented

### `src/pec_lab/domain/results.py`
- **`HistoricalCaseSource`** — frozen dataclass locating inputs for one historical dispatch interval (`interval`, `xml_cache_dir`, `mms_db_path`, default 5-region tuple).
- **`interval_string()`** — formats NEM wall-clock time as nempy `'%Y/%m/%d %H:%M:%S'`; converts tz-aware datetimes via `NEM_TZ`, treats naive datetimes as NEM wall time without conversion.
- **`DispatchResult`** — frozen dataclass holding engine-agnostic solve outputs (energy prices, unit dispatch, interconnector flows, region summary, FCAS prices, generic constraint sets, solver metadata).

### `src/pec_lab/engine/interface.py`
- **`DispatchEngine`** — `Protocol` with `solve_historical(case: HistoricalCaseSource) -> DispatchResult`.

### `src/pec_lab/engine/__init__.py`
- Empty package init (mirrors brief; only top-level `pec_lab/__init__.py` existed before — other subpackages also omit `__init__.py`, but brief explicitly required this one).

### `tests/unit/test_results.py`
- Six unit tests covering interval formatting, timezone conversion, naive handling, frozen immutability (both dataclasses), and default regions.

## TDD evidence

| Phase | Command | Result |
|-------|---------|--------|
| **RED** | `pytest tests/unit/test_results.py -v` (before implementation) | `ModuleNotFoundError: No module named 'pec_lab.domain.results'` |
| **GREEN** | `pytest tests/unit/test_results.py -v` (after implementation) | **6 passed** in 0.98s |

## Test results (full offline suite)

```
pytest -m "not real_aemo" -v
====================== 77 passed, 2 deselected in 20.72s ======================
```

(2 deselected = `real_aemo`-marked integration tests)

## Files changed

| File | Action |
|------|--------|
| `src/pec_lab/domain/results.py` | Created |
| `src/pec_lab/engine/__init__.py` | Created |
| `src/pec_lab/engine/interface.py` | Created |
| `tests/unit/test_results.py` | Created |

## Self-review

### Completeness vs brief
- All load-bearing signatures match the brief verbatim.
- `interval_string()` behaviour requirements satisfied (NEM tz, foreign tz conversion, naive passthrough).
- Frozen dataclasses verified via `FrozenInstanceError`.
- No nempy imports in domain or engine interface.
- No solver/PEC/counterfactual logic added.

### YAGNI
- Minimal implementation: one formatting helper, two dataclasses, one Protocol.
- No re-exports from `engine/__init__.py` (empty as specified).
- Brief showed unused `field` import — omitted.

### Tests verify real behaviour
- Brief's four named tests all present.
- Two additional tests added for explicit brief behaviour not in the named list: naive datetime handling (`test_interval_string_naive_treats_as_nem_wall_time`) and `HistoricalCaseSource` frozen check (`test_historical_case_source_is_frozen`).

### Pristine output
- No temp scripts or test artefacts left in repo.
- Commit via Windows `.cmd` workaround succeeded.

## Concerns

- **`DispatchEngine` Protocol untested directly** — acceptable for Task 3; Task 4 (Nempy adapter) will provide structural conformance. Could add a stub-engine test later if desired.
- **`engine/__init__.py` only subpackage init** — consistent with brief but differs from `data/`/`historical/` pattern; intentional per task spec.

## Ready for downstream tasks

Task 4 can implement `NempyDispatchEngine(DispatchEngine)` importing `HistoricalCaseSource`, `DispatchResult`, and calling `case.interval_string()` for nempy interval lookup.
