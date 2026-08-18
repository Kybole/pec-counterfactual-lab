# PEC Counterfactual Lab

PEC Counterfactual Lab reconstructs selected historical National Electricity Market dispatch intervals from public AEMO data before testing Project EnergyConnect counterfactuals.

Milestone 1 prepares the 28 July 2024 SA scarcity event from 17:00–21:00 NEM time, selects a diagnostic five-minute interval, and freezes a reproducible scenario fixture. It does not solve a PEC counterfactual.

See `SPEC.md`, `AGENTS.md`, and `docs/superpowers/plans/` before implementation work.

## Milestone 1: prepare the 28 July 2024 event

Run the command from the repository root so the default raw, cache, and
scenario paths resolve to the project directories.

    python -m pec_lab.cli.prepare_event --date 2024-07-28 --event-id 2024-07-28-sa-scarcity --start 17:00 --end 21:00

The command downloads one AEMO NEMDE daily archive plus selected July MMSDM table archives, stores those bytes under `data/raw/`, extracts NEMDE interval files under `data/cache/`, calculates event-selection diagnostics for all 49 five-minute intervals, and writes one compact selected-interval fixture under `scenarios/`.

Raw AEMO archives and extraction caches are intentionally excluded from Git. The selected scenario manifest, selection metadata, and compact interval Parquet files are committed so the analytical input is reviewable without checking large archives into version control.

Use `--no-download` to require the immutable raw cache to already exist.

## Milestone 2: reconstruct and validate the frozen interval

Run both commands from the repository root against a frozen scenario fixture
produced by Milestone 1. The raw archives and caches from the Milestone 1 run
must already be present.

    python -m pec_lab.cli.reconstruct --scenario scenarios/2024-07-28-sa-scarcity/2010
    python -m pec_lab.cli.validate --scenario scenarios/2024-07-28-sa-scarcity/2010

`reconstruct` builds (or verifiably reuses) the solver database under
`data/cache/solver/`, solves the frozen five-minute interval whole-NEM through
the Nempy dispatch engine, and writes model outputs plus `solve_metadata.json`
under the scenario's `model/` directory. `validate` compares those model
outputs against the frozen AEMO actuals (regional prices, per-DUID dispatch,
interconnector flows, binding constraints, energy balance, and the
price-setting mechanism) and writes a graded `report.json` and self-contained
`report.html` under the scenario's `validation/` directory.

Both commands refuse to run with uncommitted changes to the generation code
so recorded provenance always identifies the code that produced the outputs.
The 2024-07-28 20:10 interval validates at Grade A; the regression test
`tests/regression/test_historical_solve_2024_07_28.py` freezes that outcome.
