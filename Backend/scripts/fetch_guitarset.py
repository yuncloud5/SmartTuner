"""Fetch the two pinned GuitarSet archives used by the Stage 4 experiment.

The downloader deliberately fixes the Zenodo record, byte sizes, and MD5
digests.  A successful HTTP response alone is not accepted as dataset evidence.
Extraction rejects absolute paths, traversal, and symbolic links before writing
anything, so a changed upstream archive cannot escape the selected data root.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import urllib.request
import uuid
import zipfile


RECORD_URL = "https://zenodo.org/records/3371780"
DOI_URL = "https://doi.org/10.5281/zenodo.3371780"
DATASET_VERSION = "1.1.0"
DATASET_LICENSE = "CC BY 4.0"


@dataclass(frozen=True)
class ArchiveSpec:
    """Immutable upstream identity for one archive."""

    name: str
    size: int
    md5: str
    extracted_directory: str

    @property
    def url(self) -> str:
        return "https://zenodo.org/api/records/3371780/files/" f"{self.name}/content"


ARCHIVES = {
    spec.name: spec
    for spec in (
        ArchiveSpec(
            name="annotation.zip",
            size=39_132_574,
            md5="b39b78e63d3446f2e54ddb7a54df9b10",
            extracted_directory="annotation",
        ),
        ArchiveSpec(
            name="audio_mono-mic.zip",
            size=656_927_981,
            md5="275966d6610ac34999b58426beb119c3",
            extracted_directory="audio_mono-mic",
        ),
    )
}


def file_md5(path: Path) -> str:
    """Hash one archive without loading hundreds of megabytes into memory."""
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_archive(path: Path, spec: ArchiveSpec) -> None:
    """Require both recorded length and digest before extraction."""
    actual_size = path.stat().st_size
    if actual_size != spec.size:
        raise ValueError(
            f"{path.name} size mismatch: expected {spec.size}, got {actual_size}"
        )
    actual_md5 = file_md5(path)
    if actual_md5 != spec.md5:
        raise ValueError(
            f"{path.name} MD5 mismatch: expected {spec.md5}, got {actual_md5}"
        )


def download_archive(path: Path, spec: ArchiveSpec) -> None:
    """Download to a .part file and resume only when the server honors Range."""
    if path.exists():
        try:
            verify_archive(path, spec)
        except ValueError:
            # A prior implementation could publish before verification.  A
            # known-corrupt cache entry is disposable and must not make every
            # later reproducibility run fail at the same point.
            path.unlink()
        else:
            return

    partial = path.with_name(path.name + ".part")
    offset = partial.stat().st_size if partial.exists() else 0
    if offset:
        try:
            verify_archive(partial, spec)
        except ValueError:
            if offset >= spec.size:
                partial.unlink()
                offset = 0
        else:
            os.replace(partial, path)
            return
    headers = {"Range": f"bytes={offset}-"} if offset else {}
    request = urllib.request.Request(spec.url, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        append = offset > 0 and response.status == 206
        if append:
            content_range = response.headers.get("Content-Range", "")
            if not content_range.startswith(f"bytes {offset}-"):
                partial.unlink(missing_ok=True)
                raise ValueError(
                    "resume response Content-Range does not start at requested offset"
                )
        mode = "ab" if append else "wb"
        with partial.open(mode) as handle:
            shutil.copyfileobj(response, handle, length=1024 * 1024)
            handle.flush()
            os.fsync(handle.fileno())
    try:
        verify_archive(partial, spec)
    except ValueError:
        # A complete but invalid response cannot be resumed safely.
        partial.unlink(missing_ok=True)
        raise
    os.replace(partial, path)


def _safe_members(archive: zipfile.ZipFile, destination: Path) -> list[zipfile.ZipInfo]:
    """Validate every member before the first extraction write."""
    root = destination.resolve()
    members = archive.infolist()
    for member in members:
        relative = Path(member.filename)
        unix_mode = member.external_attr >> 16
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"unsafe archive path: {member.filename!r}")
        if stat.S_ISLNK(unix_mode):
            raise ValueError(f"symbolic link is not allowed: {member.filename!r}")
        target = (root / relative).resolve()
        if not target.is_relative_to(root):
            raise ValueError(f"archive path escapes destination: {member.filename!r}")
    return members


def extract_archive(path: Path, destination: Path, spec: ArchiveSpec) -> None:
    """Extract once through a sibling temporary directory, then rename."""
    marker_name = ".smarttuner-source.json"
    if destination.exists():
        marker = destination / marker_name
        if not marker.is_file():
            raise FileExistsError(
                f"refusing unverified existing extraction directory: {destination}"
            )
        recorded = json.loads(marker.read_text(encoding="utf-8"))
        if recorded.get("archive_md5") != spec.md5:
            raise ValueError(f"extraction marker mismatch: {destination}")
        return

    temporary = destination.with_name(f".{destination.name}.tmp-{uuid.uuid4().hex}")
    temporary.mkdir(parents=False)
    try:
        with zipfile.ZipFile(path) as archive:
            members = _safe_members(archive, temporary)
            archive.extractall(temporary, members=members)
        marker = {
            "archive": spec.name,
            "archive_md5": spec.md5,
            "dataset_version": DATASET_VERSION,
            "source": RECORD_URL,
        }
        (temporary / marker_name).write_text(
            json.dumps(marker, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, destination)
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise


def write_metadata(root: Path) -> None:
    """Write a deterministic, reviewable provenance record beside the data."""
    metadata = {
        "dataset": "GuitarSet",
        "version": DATASET_VERSION,
        "doi": DOI_URL,
        "record_url": RECORD_URL,
        "license": DATASET_LICENSE,
        "archives": [
            asdict(ARCHIVES[name]) | {"url": ARCHIVES[name].url}
            for name in sorted(ARCHIVES)
        ],
        "evidence_boundary": (
            "The mono-microphone recordings are real acoustic guitar audio. "
            "The selected chord target is the score-intended major/minor label; "
            "performed extensions and omissions remain genuine failure cases."
        ),
    }
    (root / "dataset_metadata.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def fetch_dataset(root: Path, archive_names: list[str]) -> None:
    """Fetch, verify, extract, and describe the requested pinned archives."""
    root.mkdir(parents=True, exist_ok=True)
    for name in archive_names:
        spec = ARCHIVES[name]
        archive_path = root / spec.name
        download_archive(archive_path, spec)
        extract_archive(archive_path, root / spec.extracted_directory, spec)
    write_metadata(root)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--archives",
        nargs="+",
        choices=tuple(sorted(ARCHIVES)),
        default=list(sorted(ARCHIVES)),
    )
    return parser


def main() -> int:
    args = _parser().parse_args()
    fetch_dataset(args.output.resolve(), list(args.archives))
    print(args.output.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
