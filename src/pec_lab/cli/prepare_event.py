from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from pec_lab.data.manifest import assert_clean_generation_inputs
from pec_lab.domain.time import EventWindow, parse_hhmm
from pec_lab.historical.event_loader import PrepareEventConfig, prepare_event


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Prepare a reproducible historical NEM event fixture")
    parser.add_argument("--date", required=True, help="Market date, YYYY-MM-DD")
    parser.add_argument("--event-id", required=True)
    parser.add_argument("--start", default="17:00")
    parser.add_argument("--end", default="21:00")
    parser.add_argument("--raw-root", type=Path, default=Path("data/raw"))
    parser.add_argument("--cache-root", type=Path, default=Path("data/cache"))
    parser.add_argument("--scenarios-root", type=Path, default=Path("scenarios"))
    parser.add_argument("--no-download", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    assert_clean_generation_inputs()
    window = EventWindow(date.fromisoformat(args.date), parse_hhmm(args.start), parse_hhmm(args.end))
    folder = prepare_event(PrepareEventConfig(
        event_id=args.event_id,
        window=window,
        raw_root=args.raw_root,
        cache_root=args.cache_root,
        scenarios_root=args.scenarios_root,
        allow_download=not args.no_download,
    ))
    print(f"Scenario fixture: {folder}")
    print((folder / "selection.json").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
