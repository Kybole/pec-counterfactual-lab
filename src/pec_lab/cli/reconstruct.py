from __future__ import annotations

import argparse
from pathlib import Path

from pec_lab.data.manifest import assert_clean_generation_inputs
from pec_lab.historical.reconstruction import (
    ReconstructionConfig,
    reconstruct_historical,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Reconstruct the historical dispatch solve for a frozen scenario fixture"
    )
    parser.add_argument(
        "--scenario",
        required=True,
        type=Path,
        help="Frozen scenario directory, e.g. scenarios/2024-07-28-sa-scarcity/2010",
    )
    parser.add_argument("--raw-root", type=Path, default=Path("data/raw"))
    parser.add_argument("--cache-root", type=Path, default=Path("data/cache"))
    return parser


def main() -> int:
    args = build_parser().parse_args()
    assert_clean_generation_inputs()
    model_dir = reconstruct_historical(ReconstructionConfig(
        scenario_dir=args.scenario,
        raw_root=args.raw_root,
        cache_root=args.cache_root,
    ))
    print(f"Model outputs: {model_dir}")
    print((model_dir / "solve_metadata.json").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
