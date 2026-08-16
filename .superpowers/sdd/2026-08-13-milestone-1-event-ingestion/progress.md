# SDD ledger - plan: docs/superpowers/plans/2026-08-13-milestone-1-event-ingestion.md
Task 1: BLOCKED - no Python 3.11 interpreter is available; default Python is 3.13 and bundled Codex Python is 3.12.13, while the approved Task 1 pyproject requires >=3.11,<3.12. Existing partial RED test file tests/unit/test_time.py is uncommitted.
Task 1: complete (commits e0ec854..72198be, review clean)
Task 2: fix round 1/5 (1 addressed, 0 open - unavailable git returns None; commits c50d16b..fd33a28)
Task 2: complete (commits 72198be..fd33a28, review clean)
Task 3: fix round 1/5 (2 addressed, 1 open - hard-link portability regression; commits c2e6a36..a1d7555)
Task 3: fix round 2/5 (1 addressed, 2 open - fallback overwrite race and stale lock hang; commits a1d7555..a88a870)
Task 3: fix round 3/5 (1 addressed, 2 open - POSIX replace-capable rename and stale-lock cleanup race; commits a88a870..65a51b5)
Task 3: fix round 4/5 (2 addressed, 1 open - partial final artifact visible during fallback copy; commits 65a51b5..42b151e)
Task 3: fix round 5/5 (partial-artifact issue addressed, 1 open - os.replace can overwrite a target created after existence check; commits 42b151e..688b9bd)
Task 3: BLOCKED - load-bearing immutable raw-cache defect remains after breaker: fallback uses os.replace(publish, target), so a target created between existence check and replace can be overwritten. Later ingestion must not build on this downloader.
Task 3: human ruling - approved amendment after breaker: immutable publication must use completed same-directory staged file plus os.link(staged, target) as the only atomic no-clobber publication operation; destination-exists requires checksum comparison; conflicting existing target raises explicit raw-cache conflict; unsupported hard-link publication fails closed with explicit publication error; no os.replace/rename/copy-to-target fallback or file-lock abstraction.
Task 3: approved amendment implemented (commit c3dbdcd, review clean - immutable os.link no-clobber publication contract)
Task 3: complete (commits fd33a28..c3dbdcd, review clean after approved amendment)
Task 4: minor (deferred): add in-window INTERVENTION == 1 fixture row/assertion so intervention exclusion test fails if filter is removed.
Task 4: deferred minor resolved during final whole-branch review (commit 54ff657 - in-window intervention regression added)
Task 4: complete (commits c3dbdcd..e6fc8e1, review clean with 1 deferred minor)
Task 5: complete (commits e6fc8e1..4115b72, review clean)
Task 6: fix round 1/5 (2 addressed, 0 open - required interconnector/value errors and second-interval coverage; commits 853d95f..e7d1806)
Task 6: complete (commits 4115b72..e7d1806, review clean)
Task 7: complete (commits e7d1806..faeb3b5, review clean)
Task 8: fix round 1/5 (3 addressed, 0 open - frozen-tree equality, top-five cap, rerun/conflict coverage; commits 7630001..b4b0344)
Task 8: complete (commits faeb3b5..b4b0344, review clean)
Task 9: complete (commits b4b0344..889d98a, review clean)
Task 10: fix round 1/5 (2 addressed - cwd-safe generation provenance and required Nempy version; commits bb7b1b6..83dfe90)
Task 10: fix round 2/5 (1 addressed - post-root Git failures now fail closed; commits 83dfe90..b92fa4d)
Task 10: complete (commits 889d98a..b92fa4d, review clean)
Milestone 1 final review round 1: 4 gaps addressed in 54ff657 (sub-minute event boundaries, intervention regression, Windows README command, duplicate ledger entry); generated provenance updated in e749ae2.
Milestone 1 final review round 2: 1 Important and 1 Minor open at e749ae2 (direct prepare_event API bypassed dirty-generation guard; report/ledger evidence stale).
Milestone 1 final review round 2 fixes: direct preparation boundary now fails closed and has RED/GREEN regression coverage (5620c82); compact manifest mechanically updated after isolated byte comparison; audit evidence refreshed (390a356).
Milestone 1 final review round 3: no Critical or Important issues; final Minor live-smoke chronology resolved by a fresh post-code smoke pass; Milestone 1 review clean and ready to merge.
