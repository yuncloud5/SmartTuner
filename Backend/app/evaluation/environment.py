"""Auditable runtime identity for Stage 4 public-audio evidence."""

from __future__ import annotations

import hashlib
from pathlib import Path
import platform
from typing import Any


BACKEND_ROOT = Path(__file__).resolve().parents[2]
STAGE4_LOCK_PATH = BACKEND_ROOT / "requirements-stage4-lock.txt"


def stage4_environment_identity() -> dict[str, Any]:
    """Return the committed lock identity recorded beside evaluator results."""
    raw = STAGE4_LOCK_PATH.read_bytes()
    return {
        "python_implementation": platform.python_implementation(),
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "lock_file": "Backend/requirements-stage4-lock.txt",
        "lock_sha256": hashlib.sha256(raw).hexdigest(),
    }
