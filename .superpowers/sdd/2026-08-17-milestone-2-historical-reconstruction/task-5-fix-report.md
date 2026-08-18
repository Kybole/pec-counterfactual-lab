# Task 5 Fix Report: Verify solver database provenance before reuse

Fixes the Important review finding against commit `0b6a8a3`: `reconstruct_historical` reused `cache_root/solver/<day>/mms.db` on bare existence, then recorded whatever zip hashes happened to be on disk (or `null`) as if they had produced the database. Reuse is now allowed only when a sidecar manifest written at build time proves the database came from exactly the current source bytes; anything else rebuilds, and a raw zip that contradicts the scenario's frozen `source_manifest.json` fails the run closed.

## Design decisions

### Sidecar manifest (`mms.db.manifest.json`)

`build_solver_database` now writes a JSON sidecar next to the database recording:

- `event_day` (ISO date the market-day filter used);
- `solver_mms_tables` (the `SOLVER_MMS_TABLES` tuple in order);
- `source_zips`: per-table `{filename, sha256}` — each zip is hashed immediately before `parse_mms_zip` reads it, so the sidecar describes the same bytes the build consumed;
- `generation_code_commit` via `manifest.generation_code_commit()` (import stays data→data: `mms_db` imports `pec_lab.data.manifest`);
- `nempy_version` from `importlib.metadata` (`null` if the package is somehow not installed — cheap, so included per the brief's "optional").

**Crash-ordering rationale** (documented in a comment at the swap site): the temp database is fully built first, then the *stale sidecar is unlinked BEFORE `os.replace` swaps the new database in*, and the fresh sidecar is written (atomically, mkstemp + `os.replace`) only after the swap. Every crash window therefore leaves either the old consistent (database, sidecar) pair, or a database with no sidecar — which the reuse path treats as unverified and rebuilds. No window can pair a database with a sidecar describing different source bytes. I chose unlink-first over stage-both-then-double-swap because two sequential `os.replace` calls still have a window where the new database sits next to the old sidecar, which is exactly the poisoning the finding is about; deleting the sidecar first converts that window into a safe forced rebuild.

The sidecar deliberately does not record a hash of the database file itself: the ordering above already guarantees the pairing, hashing a multi-hundred-MB sqlite file on every reuse would be a real cost, and the review asked for an integrity link to the *source zips*, not tamper-detection on the cache file (the cache is regenerable by construction).

### Rebuild vs fail-closed split

Two different failure classes get two different treatments:

- **Unverifiable cache → rebuild, loudly recorded.** The cache is a derived artifact; the correct response to "I cannot prove this database matches the sources" is to regenerate it from the immutable sources. `verify_solver_database_reuse` (new, in `mms_db.py` so the sidecar format has a single owner) returns a rebuild reason: `database_missing`, `sidecar_missing`, `sidecar_unreadable` (bad JSON or missing/malformed keys), `event_day_mismatch`, `table_set_mismatch`, `zip_missing:<name>`, `zip_hash_mismatch:<name>` (covers both content and filename disagreement). The reason lands in `solve_metadata.json` as `db_reuse_verification: "verified" | "rebuilt:<reason>"`.
- **Mutated raw source → RuntimeError, fail closed.** Where a solver zip's filename also appears in the scenario's frozen `source_manifest.json` (five of the nine tables overlap), the current sha256 must match the frozen one. A mismatch is an AGENTS §3 violation (raw data is immutable) — rebuilding from mutated bytes would bake the corruption into a fresh, "verified" database, so the cross-check runs *before* any rebuild and raises with both hashes in the message. Zips absent from the frozen manifest (the four Milestone-2-only tables) and a scenario without an `artifacts` list are tolerated; the check matches by filename as specified.

`generation_code_commit` is *recorded* in the sidecar but not *verified* on reuse: verifying it would force a ~77s rebuild after any commit touching `src/pec_lab`, including changes unrelated to the database, while the recorded value still lets a human (or a later stricter policy) see exactly which code built a cache. The zip hashes + table set + event day are what determine the database contents for a given code version.

### Metadata changes

`solve_metadata.json.source_zips` is now always the verified current on-disk hashes (from the single hashing pass inside `verify_solver_database_reuse` — no double hashing). The `null` case is impossible on any path that reaches the solve: verified reuse requires every zip present and matching, and a rebuild just consumed the zips. New field `db_reuse_verification` as specified; `db_reused` retained.

`build_solver_database(zip_paths, db_path, event_day)` keeps its exact public signature and return value; the sidecar is purely additive. The pre-existing atomic mkstemp+`os.replace` behaviour for the database file is unchanged, and a failing rebuild still leaves both the old database *and its sidecar* byte-identical (regression test extended to assert the sidecar too).

## TDD

Red first, confirmed failing for the expected reason: all three test files failed collection with `ImportError: cannot import name 'solver_db_manifest_path'` before any implementation code was written. Tests unchanged after red.

## Test counts

- Focused (`tests/unit/test_mms_db.py` + `tests/unit/test_reconstruction.py` + `tests/integration/test_reconstruct_cli.py`): **28 passed** in 20.29s — 17 mms_db (10 new: sidecar contents, verify-accept, and one per rejection reason including mutate-then-rebuild recovery), 7 reconstruction (3 new: rebuild on missing sidecar, rebuild on hash mismatch, frozen-manifest fail-closed; verified-reuse test rewritten from the old null-hash behaviour), 4 CLI (happy path now installs zips + matching sidecar and asserts `db_reuse_verification == "verified"`).
- Full offline suite `.venv\Scripts\python.exe -m pytest tests/unit tests/integration -q`: **152 passed, 1 skipped** in 129.88s. The skip is the pre-existing env-gated live-AEMO smoke test (`PEC_LAB_RUN_REAL_AEMO=1`). The concurrent validation-task files were present and passing — no exclusions needed.

## Real-data verification

`tests/integration/test_mms_db_build.py::test_real_solver_database_is_readable_through_all_nempy_getters` ran (not skipped) inside the full suite against the real July 2024 MMSDM zips in `data/raw/` and passed — the real build now writes the sidecar and remains readable through all nempy getters. No changes to that file were needed; it exercises `build_solver_database` directly and the addition is backward-compatible.

## Surprises / notes

- No genuine surprises. One deliberate test-design point: the frozen-manifest fail-closed test monkeypatches `build_solver_database` to raise `AssertionError`, so it also pins the *ordering* guarantee (cross-check fires before any rebuild — a mutated zip can never be baked into a fresh database).
- The pre-existing `data/cache/solver/2024-07-28/mms.db` on this machine has no sidecar, so the next real `reconstruct` run will rebuild it once (recorded as `rebuilt:sidecar_missing`) and then verify cleanly thereafter. That is the intended migration behaviour, not a bug.
- Verification hashes the nine solver zips (~110 MB) once per reconstruct run (~1–2s) — negligible against the 77s rebuild it can avoid and the solve itself.
