"""Run the locked Stage 4 steady-chord evaluator through the shared contract."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

# ``python scripts/evaluate_stage4_chords.py`` starts with only the scripts
# directory on sys.path.  Add Backend explicitly for clean-environment runs.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.evaluation.cqt_chord import Stage4CqtChordEvaluator
from app.evaluation.registry import EvaluatorRegistry
from app.evaluation.runner import evaluate_manifest


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument(
        "--split",
        choices=("development", "test"),
        required=True,
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    registry = EvaluatorRegistry()
    registry.register(
        "chord",
        "guitar",
        lambda sample_rate: Stage4CqtChordEvaluator(sample_rate),
    )
    summary = evaluate_manifest(
        manifest_path=args.manifest,
        split=args.split,
        output_path=args.output,
        sample_rate=16_000,
        overwrite=args.overwrite,
        registry=registry,
        require_environment_lock=True,
    )
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 1 if summary["sample_counts"]["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
