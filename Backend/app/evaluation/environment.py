"""Auditable runtime identity for Stage 4 public-audio evidence."""

from __future__ import annotations

import hashlib
from importlib import metadata
from pathlib import Path
import platform
import struct
from typing import Any


BACKEND_ROOT = Path(__file__).resolve().parents[2]
STAGE4_LOCK_PATH = BACKEND_ROOT / "requirements-stage4-lock.txt"
EXPECTED_PYTHON = "3.12.3"
EXPECTED_SYSTEM = "Windows"
EXPECTED_POINTER_BITS = 64


def stage4_locked_packages() -> dict[str, str]:
    packages: dict[str, str] = {}
    for line in STAGE4_LOCK_PATH.read_text(encoding="utf-8").splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        name, separator, expected = entry.partition("==")
        if not separator or not name or not expected:
            raise ValueError(f"invalid exact lock entry: {entry!r}")
        packages[name] = expected
    return packages


def stage4_environment_identity() -> dict[str, Any]:
    """Return the active runtime plus an actual lock conformance report."""
    raw = STAGE4_LOCK_PATH.read_bytes()
    expected_packages = stage4_locked_packages()
    installed_packages: dict[str, str] = {}
    mismatches: list[str] = []
    python_implementation = platform.python_implementation()
    python_version = platform.python_version()
    system = platform.system()
    pointer_bits = struct.calcsize("P") * 8
    if python_implementation != "CPython":
        mismatches.append(
            f"python implementation: expected CPython, got {python_implementation}"
        )
    if python_version != EXPECTED_PYTHON:
        mismatches.append(f"python: expected {EXPECTED_PYTHON}, got {python_version}")
    if system != EXPECTED_SYSTEM:
        mismatches.append(f"system: expected {EXPECTED_SYSTEM}, got {system}")
    if pointer_bits != EXPECTED_POINTER_BITS:
        mismatches.append(
            f"pointer width: expected {EXPECTED_POINTER_BITS}, got {pointer_bits}"
        )
    for name, expected in expected_packages.items():
        try:
            actual = metadata.version(name)
        except metadata.PackageNotFoundError:
            actual = "<missing>"
        installed_packages[name] = actual
        if actual != expected:
            mismatches.append(f"{name}: expected {expected}, got {actual}")
    return {
        "python_implementation": python_implementation,
        "python_version": python_version,
        "expected_python_version": EXPECTED_PYTHON,
        "system": system,
        "pointer_bits": pointer_bits,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "lock_file": "Backend/requirements-stage4-lock.txt",
        "lock_sha256": hashlib.sha256(raw).hexdigest(),
        "package_count": len(expected_packages),
        "installed_packages": installed_packages,
        "environment_matches_lock": not mismatches,
        "mismatches": mismatches,
    }


def require_stage4_environment() -> dict[str, Any]:
    """Fail closed unless the active interpreter matches the evidence lock."""
    identity = stage4_environment_identity()
    if not identity["environment_matches_lock"]:
        details = "; ".join(identity["mismatches"])
        raise RuntimeError(f"active environment differs from Stage 4 lock: {details}")
    return identity
