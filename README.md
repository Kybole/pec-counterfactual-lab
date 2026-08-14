# PEC Counterfactual Lab

PEC Counterfactual Lab reconstructs selected historical National Electricity Market dispatch intervals from public AEMO data before testing Project EnergyConnect counterfactuals.

Milestone 1 prepares the 28 July 2024 SA scarcity event from 17:00–21:00 NEM time, selects a diagnostic five-minute interval, and freezes a reproducible scenario fixture. It does not solve a PEC counterfactual.

See `SPEC.md`, `AGENTS.md`, and `docs/superpowers/plans/` before implementation work.

## Milestone 1: prepare the 28 July 2024 event

Run the command from the repository root so the default raw, cache, and
scenario paths resolve to the project directories.

    python -m pec_lab.cli.prepare_event \
      --date 2024-07-28 \
      --event-id 2024-07-28-sa-scarcity \
      --start 17:00 \
      --end 21:00

The command downloads one AEMO NEMDE daily archive plus selected July MMSDM table archives, stores those bytes under `data/raw/`, extracts NEMDE interval files under `data/cache/`, calculates event-selection diagnostics for all 49 five-minute intervals, and writes one compact selected-interval fixture under `scenarios/`.

Raw AEMO archives and extraction caches are intentionally excluded from Git. The selected scenario manifest, selection metadata, and compact interval Parquet files are committed so the analytical input is reviewable without checking large archives into version control.

Use `--no-download` to require the immutable raw cache to already exist.
