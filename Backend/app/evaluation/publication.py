"""Transactional directory publication for reproducible report artifacts."""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
from typing import Iterator
import uuid


OWNERSHIP_MARKER = ".smarttuner-artifact-owner.json"
OWNERSHIP_SCHEMA = "smarttuner-generated-artifact-directory-v1"


def validate_output_directory(output: str | Path, workspace_root: Path) -> Path:
    """Resolve a generated-artifact target and reject protected locations."""
    raw = str(output).strip()
    if raw in {"", ".", ".."}:
        raise ValueError("output must be an explicit non-root artifact directory")
    candidate = Path(output)
    if candidate.is_symlink():
        raise ValueError(f"output symlink is not allowed: {candidate}")
    resolved = candidate.resolve()
    protected = {
        Path(resolved.anchor),
        Path.cwd().resolve(),
        Path.home().resolve(),
        workspace_root.resolve(),
    }
    if resolved in protected:
        raise ValueError("output must be an explicit non-root artifact directory")
    if resolved.exists() and not resolved.is_dir():
        raise ValueError(f"output must be a regular directory path: {resolved}")
    return resolved


def _expected_ownership(generator: str) -> dict[str, str]:
    normalized = generator.strip()
    if not normalized:
        raise ValueError("generator identity must not be empty")
    return {"schema": OWNERSHIP_SCHEMA, "generator": normalized}


def _require_owned_target(target: Path, expected: dict[str, str]) -> None:
    marker = target / OWNERSHIP_MARKER
    if marker.is_symlink() or not marker.is_file():
        raise PermissionError(
            f"refusing to overwrite unowned artifact directory: {target}"
        )
    try:
        actual = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise PermissionError(f"invalid artifact ownership marker: {marker}") from error
    if actual != expected:
        raise PermissionError(
            f"artifact directory is owned by a different generator: {target}"
        )


@contextmanager
def staged_output_directory(
    output: str | Path,
    *,
    overwrite: bool,
    workspace_root: Path,
    generator: str,
) -> Iterator[Path]:
    """Build in a sibling directory, then replace the complete artifact set."""
    target = validate_output_directory(output, workspace_root)
    ownership = _expected_ownership(generator)
    target_existed = target.exists()
    if target.exists() and not overwrite:
        raise FileExistsError(f"output exists: {target}; pass --overwrite")
    target_identity: tuple[int, int] | None = None
    if target.exists():
        _require_owned_target(target, ownership)
        stat = target.stat()
        target_identity = (stat.st_dev, stat.st_ino)
    target.parent.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    staging = target.with_name(f".{target.name}.staging-{token}")
    backup = target.with_name(f".{target.name}.backup-{token}")
    staging.mkdir()
    published = False
    try:
        yield staging
        marker = staging / OWNERSHIP_MARKER
        if marker.exists() or marker.is_symlink():
            raise ValueError(f"generator must not write reserved marker: {marker}")
        marker.write_text(
            json.dumps(ownership, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        if target_existed:
            os.replace(target, backup)
            try:
                stat = backup.stat()
                if (stat.st_dev, stat.st_ino) != target_identity:
                    raise PermissionError(
                        "artifact directory changed identity during generation"
                    )
                _require_owned_target(backup, ownership)
            except BaseException:
                if not target.exists():
                    os.replace(backup, target)
                raise
        elif target.exists():
            raise FileExistsError(
                f"output was created during artifact generation: {target}"
            )
        try:
            os.replace(staging, target)
            published = True
        except BaseException:
            if backup.exists() and not target.exists():
                os.replace(backup, target)
            raise
        if backup.exists():
            shutil.rmtree(backup)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        if backup.exists() and not published and not target.exists():
            os.replace(backup, target)
