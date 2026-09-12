"""Build the fixed-clip public-piano manifest without inspecting predictions."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import sys

import soundfile as sf

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.evaluation.manifest import (  # noqa: E402
    MANIFEST_FIELDS,
    audio_set_identity,
    load_manifest_snapshot,
)
from app.music.note_converter import note_name_to_midi  # noqa: E402
from scripts.iowa_piano_samples import (  # noqa: E402
    DATASET_ID,
    LICENSE,
    SAMPLES,
    SOURCE_PAGE_URL,
    source_url,
)


CLIP_OFFSET_SECONDS = 0.150
CLIP_DURATION_SECONDS = 0.512


def _register(label: str) -> str:
    midi = note_name_to_midi(label)
    if midi <= 47:
        return "low"
    if midi <= 83:
        return "middle"
    return "high"


def write_manifest(root: Path, overwrite: bool = False) -> tuple[Path, Path]:
    """Index one predefined attack-adjacent clip per pinned source file."""
    manifest = root / "manifest.csv"
    summary_path = root / "manifest_summary.json"
    if not overwrite and (manifest.exists() or summary_path.exists()):
        raise FileExistsError("manifest exists; pass --overwrite")

    rows: list[dict[str, str]] = []
    for sample in SAMPLES:
        audio_path = root / "audio" / f"{Path(sample.filename).stem}.flac"
        if not audio_path.is_file():
            raise FileNotFoundError(f"run fetch_iowa_piano.py first: {audio_path}")
        info = sf.info(audio_path)
        if info.duration < CLIP_OFFSET_SECONDS + CLIP_DURATION_SECONDS:
            raise ValueError(f"fixed clip exceeds {sample.filename}")
        rows.append(
            {
                "sample_id": f"iowa-{Path(sample.filename).stem}",
                "task": "single_note",
                "instrument": "piano",
                "split": "test",
                "source_kind": "public",
                "group_id": "iowa-steinway-b-evan-mazunik-2001",
                "audio_path": audio_path.relative_to(root).as_posix(),
                "label": sample.label,
                "offset_seconds": f"{CLIP_OFFSET_SECONDS:.3f}",
                "duration_seconds": f"{CLIP_DURATION_SECONDS:.3f}",
                "source_url": source_url(sample),
                "license": LICENSE,
                "performer_id": "iowa-evan-mazunik",
                "instrument_id": "iowa-steinway-model-b-2001",
                "notes": (
                    f"dynamic={sample.dynamic}; fixed clip chosen before prediction; "
                    "stereo, non-anechoic public recording"
                ),
            }
        )

    root.mkdir(parents=True, exist_ok=True)
    with manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    manifest_sha256 = hashlib.sha256(manifest.read_bytes()).hexdigest()
    snapshot = load_manifest_snapshot(manifest)
    identity = audio_set_identity(snapshot.path, list(snapshot.rows))
    summary = {
        "schema_version": "smarttuner-public-manifest-summary-v1",
        "dataset_id": DATASET_ID,
        "source_page_url": SOURCE_PAGE_URL,
        "license": LICENSE,
        "manifest_sha256": manifest_sha256,
        "sample_count": len(rows),
        "counts_by_dynamic": dict(Counter(sample.dynamic for sample in SAMPLES)),
        "counts_by_register": dict(
            Counter(_register(sample.label) for sample in SAMPLES)
        ),
        "clip_offset_seconds": CLIP_OFFSET_SECONDS,
        "clip_duration_seconds": CLIP_DURATION_SECONDS,
        "selection_boundary": (
            "One piano, performer, 2001 recording session, and fixed 33-file "
            "coverage subset. No prediction-dependent clip selection."
        ),
        "audio_sets": {
            "test": {
                "sha256": identity.sha256,
                "file_count": identity.file_count,
            }
        },
    }
    summary_path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return manifest, summary_path


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    manifest, summary = write_manifest(args.root.resolve(), args.overwrite)
    print(json.dumps({"manifest": str(manifest), "summary": str(summary)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
