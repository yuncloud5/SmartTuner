"""Verify the active interpreter against the exact Stage 4 evidence lock."""

from __future__ import annotations

import argparse
from importlib import metadata
import json
from pathlib import Path
import platform
import sys


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.evaluation.environment import (  # noqa: E402
    STAGE4_LOCK_PATH,
    stage4_environment_identity,
)


EXPECTED_PYTHON = "3.12.3"


def verify() -> dict[str, object]:
    mismatches: list[str] = []
    if platform.python_version() != EXPECTED_PYTHON:
        mismatches.append(
            f"python: expected {EXPECTED_PYTHON}, got {platform.python_version()}"
        )
    checked = 0
    for line in STAGE4_LOCK_PATH.read_text(encoding="utf-8").splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        name, separator, expected = entry.partition("==")
        if not separator or not name or not expected:
            raise ValueError(f"invalid exact lock entry: {entry!r}")
        checked += 1
        try:
            actual = metadata.version(name)
        except metadata.PackageNotFoundError:
            actual = "<missing>"
        if actual != expected:
            mismatches.append(f"{name}: expected {expected}, got {actual}")
    return {
        **stage4_environment_identity(),
        "package_count": checked,
        "matches": not mismatches,
        "mismatches": mismatches,
    }


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    result = verify()
    print(json.dumps(result, sort_keys=True))
    return 0 if result["matches"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
