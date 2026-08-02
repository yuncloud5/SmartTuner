"""Transactional directory publication for reproducible report artifacts."""

from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import shutil
from typing import Iterator
import uuid


def _validated_output(output: str | Path, workspace_root: Path) -> Path:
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


@contextmanager
def staged_output_directory(
    output: str | Path,
    *,
    overwrite: bool,
    workspace_root: Path,
) -> Iterator[Path]:
    """Build in a sibling directory, then replace the complete artifact set."""
    target = _validated_output(output, workspace_root)
    if target.exists() and not overwrite:
        raise FileExistsError(f"output exists: {target}; pass --overwrite")
    target.parent.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    staging = target.with_name(f".{target.name}.staging-{token}")
    backup = target.with_name(f".{target.name}.backup-{token}")
    staging.mkdir()
    published = False
    try:
        yield staging
        if target.exists():
            os.replace(target, backup)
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
