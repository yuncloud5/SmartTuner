"""Index the untouched 24-class Isolated Guitar Chords Test split."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
import os
from pathlib import Path
import sys

import soundfile as sf

# Keep direct ``python scripts/...`` execution independent of PYTHONPATH.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.chord.models import CHORD_LABELS
from app.evaluation.manifest import (  # noqa: E402
    MANIFEST_FIELDS,
    audio_set_identity,
    load_manifest_snapshot,
)
from scripts.fetch_isolated_guitar_chords import LICENSE, REVISION, SOURCE_URL


CLIP_SECONDS = 0.768


def canonical_label(directory_name: str) -> str:
    """Map A/Am/A#/A#m style directories to SmartTuner labels."""
    quality = "minor" if directory_name.endswith("m") else "major"
    root = directory_name[:-1] if quality == "minor" else directory_name
    label = f"{root}_{quality}"
    if label not in CHORD_LABELS:
        raise ValueError(f"unsupported chord directory: {directory_name!r}")
    return label


def write_manifest(root: Path, overwrite: bool = False) -> tuple[Path, Path]:
    """Create one midpoint clip per holdout WAV without inspecting Train."""
    manifest = root / "manifest.csv"
    summary_path = root / "manifest_summary.json"
    if not overwrite and (manifest.exists() or summary_path.exists()):
        raise FileExistsError("manifest outputs already exist; pass --overwrite")
    paths = sorted((root / "data" / "Test").glob("*/*.wav"))
    paths = [path for path in paths if path.parent.name != "Noise"]
    counts = Counter(path.parent.name for path in paths)
    if len(paths) != 144 or len(counts) != 24 or set(counts.values()) != {6}:
        raise ValueError("holdout must contain 24 chord classes x 6 WAV files")

    rows: list[dict[str, object]] = []
    label_counts: Counter[str] = Counter()
    for path in paths:
        label = canonical_label(path.parent.name)
        info = sf.info(path)
        duration = info.frames / info.samplerate
        if duration < CLIP_SECONDS:
            raise ValueError(f"holdout file is shorter than {CLIP_SECONDS}s: {path}")
        offset = (duration - CLIP_SECONDS) / 2.0
        relative = path.relative_to(root).as_posix()
        rows.append(
            {
                "sample_id": f"isolated-{path.parent.name}-{path.stem}",
                "task": "chord",
                "instrument": "guitar",
                "split": "test",
                "source_kind": "public",
                "group_id": "isolated-guitar-chords-single-recording-setup",
                "audio_path": relative,
                "label": label,
                "offset_seconds": f"{offset:.9f}",
                "duration_seconds": f"{CLIP_SECONDS:.3f}",
                "source_url": SOURCE_URL,
                "license": LICENSE,
                "performer_id": "isolated-guitar-chords-player-unknown-01",
                "instrument_id": "fender-fa-15-three-quarter-acoustic",
                "notes": (
                    f"fixed revision {REVISION}; repository Test split; midpoint clip"
                ),
            }
        )
        label_counts[label] += 1
    if set(label_counts) != set(CHORD_LABELS) or set(label_counts.values()) != {6}:
        raise ValueError("canonical holdout labels must cover all 24 classes x 6")

    temporary = manifest.with_suffix(".csv.tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, manifest)
    snapshot = load_manifest_snapshot(manifest)
    identity = audio_set_identity(snapshot.path, list(snapshot.rows))
    summary = {
        "dataset": "Isolated Guitar Chords Dataset",
        "revision": REVISION,
        "source_url": SOURCE_URL,
        "license": LICENSE,
        "sample_count": len(rows),
        "label_counts": dict(sorted(label_counts.items())),
        "split": "upstream Test only",
        "clip_policy": "center 0.768 seconds",
        "training_boundary": "upstream Train not used or indexed",
        "limitations": "single reported player and single acoustic guitar",
        "audio_sets": {
            "test": {
                "sha256": identity.sha256,
                "file_count": identity.file_count,
            }
        },
    }
    summary_path.write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest, summary_path


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    manifest, summary = write_manifest(
        args.dataset_root.resolve(), overwrite=args.overwrite
    )
    print(manifest)
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
