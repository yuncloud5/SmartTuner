"""Verify the active interpreter against the exact Stage 4 evidence lock."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.evaluation.environment import (  # noqa: E402
    stage4_environment_identity,
)


def verify() -> dict[str, object]:
    identity = stage4_environment_identity()
    return {**identity, "matches": identity["environment_matches_lock"]}


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    result = verify()
    print(json.dumps(result, sort_keys=True))
    return 0 if result["matches"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
