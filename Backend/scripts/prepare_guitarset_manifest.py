"""Build the pinned GuitarSet major/minor evaluation manifest.

Only comping recordings are selected.  Players 00-01 form development and
players 02-05 form the independent test set, so no performer's recordings
cross the tuning/evaluation boundary.  Performed annotations must retain the
same major/minor root-third family as the score target.  One 768 ms clip is
sampled from each selected midpoint; the longer clip also supports the Stage 4
realtime hop/stabilization experiment.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

# Direct script execution adds ``Backend/scripts`` to sys.path, but not
# ``Backend`` itself.  Add the package root so the documented ``python
# scripts/...`` command works in a clean shell as well as under pytest.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.chord.models import CHORD_LABELS
from app.evaluation.manifest import (  # noqa: E402
    MANIFEST_FIELDS,
    audio_set_identity,
    load_manifest_snapshot,
)


SOURCE_URL = "https://doi.org/10.5281/zenodo.3371780"
LICENSE = "CC BY 4.0"
CLIP_SECONDS = 0.768
DEVELOPMENT_PLAYERS = frozenset({"00", "01"})
TEST_PLAYERS = frozenset({"02", "03", "04", "05"})
ROOT_ALIASES = {
    "Db": "C#",
    "Eb": "D#",
    "Gb": "F#",
    "Ab": "G#",
    "Bb": "A#",
}


def _canonical_label(value: str) -> str | None:
    """Map only plain GuitarSet :maj/:min targets into the 24-class space."""
    if ":" not in value:
        return None
    root, quality = value.split(":", 1)
    if quality not in {"maj", "min"}:
        return None
    root = ROOT_ALIASES.get(root, root)
    label = f"{root}_{'major' if quality == 'maj' else 'minor'}"
    return label if label in CHORD_LABELS else None


def _chord_event_pairs(
    document: dict[str, Any], source_name: str
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Pair score targets with the manually verified performed annotation."""
    chord_annotations = [
        annotation
        for annotation in document.get("annotations", [])
        if annotation.get("namespace") == "chord"
    ]
    intended = [
        annotation
        for annotation in chord_annotations
        if not annotation.get("annotation_metadata", {}).get("data_source")
    ]
    performed = [
        annotation
        for annotation in chord_annotations
        if annotation.get("annotation_metadata", {}).get("data_source")
    ]
    if len(intended) != 1 or len(performed) != 1:
        raise ValueError(
            f"{source_name}: expected one intended and one performed chord annotation"
        )
    intended_events = intended[0].get("data")
    performed_events = performed[0].get("data")
    if not isinstance(intended_events, list) or not isinstance(performed_events, list):
        raise ValueError(f"{source_name}: chord annotation data must be arrays")
    if len(intended_events) != len(performed_events):
        raise ValueError(f"{source_name}: intended/performed event counts differ")
    pairs = list(zip(intended_events, performed_events))
    for index, (target, actual) in enumerate(pairs):
        if (
            abs(float(target["time"]) - float(actual["time"])) > 1e-6
            or abs(float(target["duration"]) - float(actual["duration"])) > 1e-6
        ):
            raise ValueError(
                f"{source_name}: intended/performed timing differs at event {index}"
            )
    return pairs


def _performed_family(value: str) -> str | None:
    """Reduce performed extensions only when a major/minor third is present.

    Major/minor sixths, sevenths, ninths, and inversions retain the requested
    24-class root/third quality.  Suspended, power, augmented, omitted-third,
    or otherwise unsupported sonorities are excluded instead of relabelled.
    """
    match = re.match(r"^([A-G](?:#|b)?):([^/]+)", value)
    if match is None:
        return None
    root, descriptor = match.groups()
    if "*3" in descriptor:
        return None
    base_quality = descriptor.split("(", 1)[0]
    if base_quality.startswith("maj") or base_quality in {"7", "9", "11", "13"}:
        quality = "major"
    elif base_quality.startswith("min"):
        quality = "minor"
    else:
        return None
    root = ROOT_ALIASES.get(root, root)
    label = f"{root}_{quality}"
    return label if label in CHORD_LABELS else None


def _split_for_player(player: str) -> str:
    if player in DEVELOPMENT_PLAYERS:
        return "development"
    if player in TEST_PLAYERS:
        return "test"
    raise ValueError(f"unexpected GuitarSet player id: {player!r}")


def build_rows(
    dataset_root: Path,
) -> tuple[list[dict[str, object]], Counter[str]]:
    """Return deterministic manifest rows after validating every source file."""
    annotation_dir = dataset_root / "annotation"
    audio_dir = dataset_root / "audio_mono-mic"
    annotation_paths = sorted(annotation_dir.glob("*_comp.jams"))
    if len(annotation_paths) != 180:
        raise ValueError(
            f"expected 180 GuitarSet comp annotations, found {len(annotation_paths)}"
        )

    rows: list[dict[str, object]] = []
    label_counts: dict[str, Counter[str]] = defaultdict(Counter)
    selection_counts: Counter[str] = Counter()
    for annotation_path in annotation_paths:
        player = annotation_path.name[:2]
        split = _split_for_player(player)
        audio_path = audio_dir / f"{annotation_path.stem}_mic.wav"
        if not audio_path.is_file():
            raise FileNotFoundError(
                f"missing GuitarSet mono microphone audio: {audio_path}"
            )
        document = json.loads(annotation_path.read_text(encoding="utf-8"))
        for event_index, (intended_event, performed_event) in enumerate(
            _chord_event_pairs(document, annotation_path.name)
        ):
            label = _canonical_label(str(intended_event.get("value", "")))
            if label is None:
                selection_counts["excluded_non_target_intended_chord"] += 1
                continue
            performed_label = _performed_family(str(performed_event.get("value", "")))
            if performed_label is None:
                selection_counts["excluded_performed_without_supported_third"] += 1
                continue
            if performed_label != label:
                selection_counts["excluded_performed_family_mismatch"] += 1
                continue
            selection_counts["selected"] += 1
            onset = float(intended_event["time"])
            event_duration = float(intended_event["duration"])
            if event_duration < CLIP_SECONDS:
                raise ValueError(
                    f"{annotation_path.name} event {event_index} shorter than {CLIP_SECONDS}s"
                )
            offset = onset + (event_duration - CLIP_SECONDS) / 2.0
            relative_audio = audio_path.relative_to(dataset_root).as_posix()
            rows.append(
                {
                    "sample_id": f"guitarset-{annotation_path.stem}-{event_index:03d}",
                    "task": "chord",
                    "instrument": "guitar",
                    "split": split,
                    "source_kind": "public",
                    "group_id": f"guitarset-player-{player}",
                    "audio_path": relative_audio,
                    "label": label,
                    "offset_seconds": f"{offset:.9f}",
                    "duration_seconds": f"{CLIP_SECONDS:.3f}",
                    "source_url": SOURCE_URL,
                    "license": LICENSE,
                    "performer_id": f"guitarset-player-{player}",
                    "instrument_id": "guitarset-acoustic-guitar-unspecified",
                    "notes": (
                        "GuitarSet v1.1.0 mono microphone comping; "
                        "performed annotation reduced to matching major/minor "
                        "root-third family; midpoint clip"
                    ),
                }
            )
            label_counts[split][label] += 1

    expected = set(CHORD_LABELS)
    for split in ("development", "test"):
        missing = expected - set(label_counts[split])
        if missing:
            raise ValueError(f"{split} split misses labels: {sorted(missing)}")
    return rows, selection_counts


def write_manifest(dataset_root: Path, overwrite: bool = False) -> tuple[Path, Path]:
    """Write the strict CSV plus a compact deterministic index summary."""
    manifest = dataset_root / "manifest.csv"
    summary_path = dataset_root / "manifest_summary.json"
    if not overwrite and (manifest.exists() or summary_path.exists()):
        raise FileExistsError("manifest outputs already exist; pass --overwrite")

    rows, selection_counts = build_rows(dataset_root)
    temporary = manifest.with_suffix(".csv.tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, manifest)

    snapshot = load_manifest_snapshot(manifest)
    audio_sets = {}
    for split in ("development", "test"):
        identity = audio_set_identity(
            snapshot.path,
            [row for row in snapshot.rows if row.split == split],
        )
        audio_sets[split] = {
            "sha256": identity.sha256,
            "file_count": identity.file_count,
        }

    split_counts = Counter(str(row["split"]) for row in rows)
    label_counts: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        label_counts[str(row["split"])][str(row["label"])] += 1
    summary = {
        "dataset": "GuitarSet",
        "version": "1.1.0",
        "source_url": SOURCE_URL,
        "license": LICENSE,
        "clip_seconds": CLIP_SECONDS,
        "selection": (
            "comping recordings whose performed annotation retains the same "
            "major/minor root-third family as the score target"
        ),
        "selection_counts": dict(sorted(selection_counts.items())),
        "performed_label_reduction": (
            "major/minor 6/7/9/11/13 extensions and inversions reduce to the "
            "24-class family; suspended, power, augmented, omitted-third, "
            "unsupported, and family-mismatched events are excluded"
        ),
        "split_policy": {
            "development": sorted(DEVELOPMENT_PLAYERS),
            "test": sorted(TEST_PLAYERS),
            "isolation_unit": "performer",
        },
        "sample_counts": dict(sorted(split_counts.items())),
        "label_counts": {
            split: dict(sorted(counts.items()))
            for split, counts in sorted(label_counts.items())
        },
        "audio_sets": audio_sets,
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
    manifest, summary = write_manifest(args.dataset_root.resolve(), args.overwrite)
    print(manifest)
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
