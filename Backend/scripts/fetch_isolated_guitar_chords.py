"""Fetch the fixed 144-file real-audio holdout from Hugging Face.

Only the repository's Test WAV files for the 24 major/minor classes are
downloaded.  Train and Noise are intentionally excluded so this source remains
an untouched external check rather than another tuning set.  Every LFS SHA-256
and byte length from the fixed commit tree is verified after download.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import urllib.parse
import urllib.request


REPOSITORY = "severyn-k/isolated-guitar-chords"
REVISION = "873968c2499d528e57e9909001d4329917f3d677"
SOURCE_URL = f"https://huggingface.co/datasets/{REPOSITORY}/tree/{REVISION}"
LICENSE = "CC BY 4.0"


@dataclass(frozen=True)
class HoldoutFile:
    """One immutable LFS object in the fixed dataset revision."""

    path: str
    size: int
    sha256: str


def _read_json(url: str) -> object:
    with urllib.request.urlopen(url, timeout=60) as response:
        return json.load(response)


def load_holdout_index() -> list[HoldoutFile]:
    """Read the fixed commit tree and require exactly 24 classes x 6 files."""
    tree_url = (
        f"https://huggingface.co/api/datasets/{REPOSITORY}/tree/{REVISION}"
        "?recursive=true&expand=false&limit=1000"
    )
    payload = _read_json(tree_url)
    if not isinstance(payload, list):
        raise ValueError("unexpected Hugging Face tree response")
    files: list[HoldoutFile] = []
    class_counts: Counter[str] = Counter()
    for item in payload:
        if not isinstance(item, dict) or item.get("type") != "file":
            continue
        path = str(item.get("path", ""))
        parts = Path(path).parts
        if len(parts) != 4 or parts[:2] != ("data", "Test"):
            continue
        if parts[2] == "Noise" or not path.lower().endswith(".wav"):
            continue
        lfs = item.get("lfs")
        if not isinstance(lfs, dict) or not lfs.get("oid"):
            raise ValueError(f"missing LFS identity for {path}")
        files.append(
            HoldoutFile(
                path=path,
                size=int(item["size"]),
                sha256=str(lfs["oid"]),
            )
        )
        class_counts[parts[2]] += 1
    if (
        len(files) != 144
        or len(class_counts) != 24
        or set(class_counts.values()) != {6}
    ):
        raise ValueError(
            "fixed holdout must contain exactly 24 chord classes x 6 files; "
            f"got {len(files)} files and {dict(sorted(class_counts.items()))}"
        )
    return sorted(files, key=lambda item: item.path)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _verify(path: Path, expected: HoldoutFile) -> None:
    if path.stat().st_size != expected.size:
        raise ValueError(f"size mismatch for {expected.path}")
    actual = _sha256(path)
    if actual != expected.sha256:
        raise ValueError(
            f"SHA-256 mismatch for {expected.path}: expected "
            f"{expected.sha256}, got {actual}"
        )


def _download(root: Path, item: HoldoutFile) -> None:
    target = root / Path(item.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        try:
            _verify(target, item)
        except ValueError:
            target.unlink()
        else:
            return
    partial = target.with_suffix(target.suffix + ".part")
    encoded_path = urllib.parse.quote(item.path, safe="/")
    url = (
        f"https://huggingface.co/datasets/{REPOSITORY}/resolve/"
        f"{REVISION}/{encoded_path}?download=true"
    )
    try:
        with urllib.request.urlopen(url, timeout=60) as response, partial.open(
            "wb"
        ) as handle:
            shutil.copyfileobj(response, handle, length=1024 * 1024)
            handle.flush()
            os.fsync(handle.fileno())
        _verify(partial, item)
        os.replace(partial, target)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise


def fetch_holdout(root: Path) -> Path:
    """Download and verify the fresh holdout, then write its complete index."""
    root.mkdir(parents=True, exist_ok=True)
    files = load_holdout_index()
    for item in files:
        _download(root, item)
    metadata = {
        "dataset": "Isolated Guitar Chords Dataset",
        "repository": REPOSITORY,
        "revision": REVISION,
        "source_url": SOURCE_URL,
        "license": LICENSE,
        "selection": "Test major/minor WAV only; Train and Noise were not downloaded",
        "limitations": "single reported player and single Fender FA-15 3/4 acoustic guitar",
        "files": [asdict(item) for item in files],
    }
    metadata_path = root / "dataset_metadata.json"
    metadata_path.write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return metadata_path


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    return parser


def main() -> int:
    path = fetch_holdout(_parser().parse_args().output.resolve())
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
