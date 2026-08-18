from __future__ import annotations

import argparse
from pathlib import Path

from pec_lab.data.manifest import assert_clean_generation_inputs
from pec_lab.historical.reconstruction import load_model_result
from pec_lab.validation import (
    build_validation_evidence,
    grade_validation,
    write_validation_report,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Validate a reconstructed historical solve against the frozen "
            "AEMO actuals and write the graded report"
        )
    )
    parser.add_argument(
        "--scenario",
        required=True,
        type=Path,
        help="Frozen scenario directory with saved model/ outputs, "
        "e.g. scenarios/2024-07-28-sa-scarcity/2010",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    assert_clean_generation_inputs()
    result = load_model_result(args.scenario / "model")
    evidence = build_validation_evidence(result, args.scenario)
    grade = grade_validation(evidence)
    output_dir = write_validation_report(evidence, grade, result, args.scenario)
    print(f"Validation outputs: {output_dir}")
    print(f"Grade {grade.grade}")
    for reason in grade.reasons:
        print(f"- {reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
