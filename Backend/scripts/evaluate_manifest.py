"""CLI for the reproducible SmartTuner manifest evaluator."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

# Direct CLI execution should not depend on a caller remembering PYTHONPATH.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.evaluation.runner import evaluate_manifest


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument(
        "--split",
        choices=("development", "test", "acceptance"),
        required=True,
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sample-rate", type=int, default=16000)
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="replace only known generated result files in an existing directory",
    )
    parser.add_argument(
        "--require-stage4-environment-lock",
        action="store_true",
        help="fail unless CPython and installed packages match the Stage 4 lock",
    )
    return parser


def main() -> int:
    args = _parser().parse_args()
    summary = evaluate_manifest(
        manifest_path=args.manifest,
        split=args.split,
        output_path=args.output,
        sample_rate=args.sample_rate,
        overwrite=args.overwrite,
        require_environment_lock=args.require_stage4_environment_lock,
    )
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 1 if summary["sample_counts"]["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
