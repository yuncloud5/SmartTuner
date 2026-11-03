"""Prepare the unseen Iowa piano holdout for the Stage 4 piano re-test.

Discipline enforced by this script:

1. The 33-file development subset (``iowa-piano-2001``) is frozen as a
   development diagnostic; this holdout uses files never predicted on.
2. Selection is a deterministic, prediction-independent rule fixed before
   any download: for each dynamic, take the available notes not used by
   the development subset, sort them chromatically, and pick 11 evenly
   spaced by index (round(i * (n - 1) / 10), i = 0..10).
3. Downloaded bytes are pinned by size + SHA-256 into
   ``iowa_piano_holdout_samples.py`` on the first run and verified on
   every later run.
4. Clip offsets are onset-aligned with a fixed, prediction-independent
   energy rule (-40 dBFS peak-relative 10 ms frames, +20 ms guard) so
   the historical "fixed 0.150 s clip" artifact (leading silence differs
   per file) does not suppress real notes.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys
from urllib.request import urlopen

import soundfile as sf

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

SOURCE_PAGE_URL = "https://theremin.music.uiowa.edu/MISPiano.html"
SOURCE_DIRECTORY_URL = (
    "https://theremin.music.uiowa.edu/sound%20files/MIS/Piano_Other/piano"
)
LICENSE = "University of Iowa MIS: downloadable and usable without restrictions"
DEFAULT_DATASET_ID = "iowa-piano-2001-holdout-v1"
PERFORMER_ID = "iowa-evan-mazunik"
INSTRUMENT_ID = "iowa-steinway-model-b-2001"
GROUP_ID = "iowa-steinway-b-evan-mazunik-2001-holdout"

# Available notes per dynamic as listed on the upstream page (checked
# 2026-11-03): pp spans Bb0..C8 without A0, mf spans B0..C8 without A0 and
# Bb0, ff spans the full A0..C8.
UPSTREAM_NOTES = {
    "pp": (
        "Bb0 B0 C1 Db1 D1 Eb1 E1 F1 Gb1 G1 Ab1 A1 Bb1 B1 C2 Db2 D2 Eb2 E2 F2 "
        "Gb2 G2 Ab2 A2 Bb2 B2 C3 Db3 D3 Eb3 E3 F3 Gb3 G3 Ab3 A3 Bb3 B3 C4 Db4 "
        "D4 Eb4 E4 F4 Gb4 G4 Ab4 A4 Bb4 B4 C5 Db5 D5 Eb5 E5 F5 Gb5 G5 Ab5 A5 "
        "Bb5 B5 C6 Db6 D6 Eb6 E6 F6 Gb6 G6 Ab6 A6 Bb6 B6 C7 Db7 D7 Eb7 E7 F7 "
        "Gb7 G7 Ab7 A7 Bb7 B7 C8"
    ).split(),
    "mf": (
        "B0 C1 Db1 D1 Eb1 E1 F1 Gb1 G1 Ab1 A1 Bb1 B1 C2 Db2 D2 Eb2 E2 F2 Gb2 "
        "G2 Ab2 A2 Bb2 B2 C3 Db3 D3 Eb3 E3 F3 Gb3 G3 Ab3 A3 Bb3 B3 C4 Db4 D4 "
        "Eb4 E4 F4 Gb4 G4 Ab4 A4 Bb4 B4 C5 Db5 D5 Eb5 E5 F5 Gb5 G5 Ab5 A5 Bb5 "
        "B5 C6 Db6 D6 Eb6 E6 F6 Gb6 G6 Ab6 A6 Bb6 B6 C7 Db7 D7 Eb7 E7 F7 G7 "
        "Ab7 A7 Bb7 B7 C8"
    ).split(),
    "ff": (
        "A0 Bb0 B0 C1 Db1 D1 Eb1 E1 F1 Gb1 G1 Ab1 A1 Bb1 B1 C2 Db2 D2 Eb2 E2 "
        "F2 Gb2 G2 Ab2 A2 Bb2 B2 C3 Db3 D3 Eb3 E3 F3 Gb3 G3 Ab3 A3 Bb3 B3 C4 "
        "Db4 D4 Eb4 E4 F4 Gb4 G4 Ab4 A4 Bb4 B4 C5 Db5 D5 Eb5 E5 F5 Gb5 G5 Ab5 "
        "A5 Bb5 B5 C6 Db6 D6 Eb6 E6 F6 Gb6 G6 Ab6 A6 Bb6 B6 C7 Db7 D7 Eb7 E7 "
        "F7 Gb7 G7 Ab7 A7 Bb7 B7 C8"
    ).split(),
}

# The development subset's notes per dynamic (frozen diagnostics).
DEVELOPMENT_NOTES = {
    "pp": {"A#0", "G1", "E2", "C#3", "A#3", "G4", "E5", "C#6", "A#6", "G7", "C8"},
    "mf": {"B0", "G#1", "F2", "D3", "B3", "G#4", "F5", "D6", "B6", "G#7", "C8"},
    "ff": {"A0", "F#1", "D#2", "C3", "A3", "F#4", "D#5", "C6", "A6", "F#7", "C8"},
}

# Filename spelling uses flats; manifest labels use sharps.
FLAT_TO_SHARP = {
    "Db": "C#",
    "Eb": "D#",
    "Gb": "F#",
    "Ab": "G#",
    "Bb": "A#",
}

ONSET_GUARD_SECONDS = 0.020
CLIP_DURATION_SECONDS = 0.512
ONSET_FRAME_SECONDS = 0.010
ONSET_RELATIVE_DB = -40.0


def _label(note: str) -> str:
    for flat, sharp in FLAT_TO_SHARP.items():
        if note.startswith(flat):
            return sharp + note[len(flat) :]
    return note


def select_holdout(excluded_filenames: set[str] | None = None) -> list[dict[str, str]]:
    """Apply the fixed selection rule; returns rows sorted by dynamic then pitch.

    ``excluded_filenames`` are source AIFF filenames already consumed by
    earlier splits (development subset, first holdout); they are removed
    from the candidate pool before the evenly spaced pick.
    """
    excluded = excluded_filenames or set()
    selected: list[dict[str, str]] = []
    for dynamic in ("pp", "mf", "ff"):
        development_labels = {
            _label_from_sharp(note) for note in DEVELOPMENT_NOTES[dynamic]
        }
        available = [
            note
            for note in UPSTREAM_NOTES[dynamic]
            if _label(note) not in development_labels
            and f"Piano.{dynamic}.{note}.aiff" not in excluded
        ]
        count = len(available)
        if count < 11:
            raise ValueError(f"not enough available {dynamic} notes: {count}")
        indices = [round(index * (count - 1) / 10) for index in range(11)]
        chosen = [available[position] for position in indices]
        if len(set(chosen)) != 11:
            raise ValueError(f"selection produced duplicates for {dynamic}: {chosen}")
        for note in chosen:
            selected.append(
                {
                    "filename": f"Piano.{dynamic}.{note}.aiff",
                    "label": _label(note),
                    "dynamic": dynamic,
                }
            )
    return selected


def _label_from_sharp(sharp_label: str) -> str:
    return sharp_label


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _download(filename: str, target: Path, attempts: int = 6) -> None:
    """Download one source file with retries; the upstream server drops
    long sessions intermittently, so each attempt re-opens the connection."""
    import time
    from urllib.parse import quote

    url = f"{SOURCE_DIRECTORY_URL}/{quote(filename)}"
    temporary = target.with_suffix(target.suffix + ".part")
    last_error: Exception | None = None
    for attempt in range(attempts):
        temporary.unlink(missing_ok=True)
        try:
            with urlopen(url, timeout=180) as response, temporary.open("xb") as handle:
                while True:
                    block = response.read(1024 * 1024)
                    if not block:
                        break
                    handle.write(block)
            temporary.replace(target)
            return
        except Exception as error:  # retried below, then re-raised
            last_error = error
            if attempt < attempts - 1:
                time.sleep(min(2 ** attempt, 16))
        finally:
            temporary.unlink(missing_ok=True)
    raise RuntimeError(f"failed to download {filename}: {last_error}")


def _onset_start_samples(mono, sample_rate: int) -> int:
    import numpy as np

    frame = max(1, int(ONSET_FRAME_SECONDS * sample_rate))
    peak = float(np.abs(mono).max())
    if peak <= 0:
        return 0
    threshold = peak * 10 ** (ONSET_RELATIVE_DB / 20)
    for start in range(0, len(mono) - frame + 1, frame):
        if float(np.sqrt(np.mean(mono[start : start + frame] ** 2))) >= threshold:
            return start
    return 0


def prepare(root: Path, dataset_id: str, samples_module: Path, excluded_filenames: set[str]) -> dict[str, object]:
    import numpy as np
    from scipy.signal import resample_poly

    source_directory = root / "source"
    audio_directory = root / "audio"
    source_directory.mkdir(parents=True, exist_ok=True)
    audio_directory.mkdir(parents=True, exist_ok=True)

    pinned: dict[str, dict[str, object]] = {}
    if samples_module.exists():
        namespace: dict[str, object] = {}
        exec(samples_module.read_text(encoding="utf-8"), namespace)
        for sample in namespace["SAMPLES"]:
            pinned[sample["filename"]] = sample

    selected = select_holdout(excluded_filenames)
    records: list[dict[str, object]] = []
    for item in selected:
        filename = item["filename"]
        source_path = source_directory / filename
        if not source_path.exists():
            _download(filename, source_path)
        size = source_path.stat().st_size
        digest = _sha256(source_path)
        previous = pinned.get(filename)
        if previous is not None:
            if previous["size_bytes"] != size or previous["sha256"] != digest:
                raise ValueError(f"pinned bytes changed for {filename}")
        else:
            pinned[filename] = {
                "filename": filename,
                "label": item["label"],
                "dynamic": item["dynamic"],
                "size_bytes": size,
                "sha256": digest,
            }

        flac_path = audio_directory / f"{source_path.stem}.flac"
        audio, sample_rate = sf.read(str(source_path), dtype="float32", always_2d=True)
        if not flac_path.exists():
            sf.write(flac_path, audio, sample_rate, format="FLAC", subtype="PCM_16")
        mono = audio.mean(axis=1).astype(np.float64)
        onset = _onset_start_samples(mono, sample_rate)
        offset = (onset + ONSET_GUARD_SECONDS * sample_rate) / sample_rate
        records.append(
            {
                "filename": filename,
                "label": item["label"],
                "dynamic": item["dynamic"],
                "flac": flac_path.name,
                "flac_sha256": _sha256(flac_path),
                "offset_seconds": round(offset, 6),
                "duration_seconds": CLIP_DURATION_SECONDS,
                "source_size_bytes": size,
                "source_sha256": digest,
            }
        )

    if not samples_module.exists():
        lines = [
            '"""Pinned unseen Iowa piano holdout shared by Stage 4 piano re-test scripts."""',
            "",
            "from __future__ import annotations",
            "",
            "# Deterministic, prediction-independent selection fixed on 2026-11-03:",
            "# per dynamic, the 11 evenly spaced notes among upstream files not used by",
            "# the frozen iowa-piano-2001 development subset. Hashes pin the exact public",
            "# AIFF bytes downloaded on 2026-11-03.",
            "SAMPLES = (",
        ]
        for filename in sorted(pinned):
            sample = pinned[filename]
            lines.append("    {")
            lines.append(f'        "filename": "{sample["filename"]}",')
            lines.append(f'        "label": "{sample["label"]}",')
            lines.append(f'        "dynamic": "{sample["dynamic"]}",')
            lines.append(f'        "size_bytes": {sample["size_bytes"]},')
            lines.append(f'        "sha256": "{sample["sha256"]}",')
            lines.append("    },")
        lines.append(")")
        lines.append("")
        samples_module.write_text("\n".join(lines), encoding="utf-8")

    return {"records": records}


def _note_sort_key(label: str) -> tuple[int, int]:
    order = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}
    pitch = label[:-1]
    octave = int(label[-1])
    return (octave, order[pitch])


def write_manifest(
    root: Path,
    records: list[dict[str, object]],
    dataset_id: str,
    group_id: str,
    selection_boundary: str,
) -> None:
    rows = []
    for record in sorted(records, key=lambda item: (_note_sort_key(str(item["label"])), str(item["dynamic"]))):
        rows.append(
            {
                "sample_id": f"iowa-holdout-Piano.{record['dynamic']}.{record['filename'].split('.')[2]}",
                "task": "single_note",
                "instrument": "piano",
                "split": "test",
                "source_kind": "public",
                "group_id": group_id,
                "audio_path": f"audio/{record['flac']}",
                "label": record["label"],
                "offset_seconds": f"{record['offset_seconds']:.6f}",
                "duration_seconds": f"{record['duration_seconds']:.6f}",
                "source_url": f"{SOURCE_DIRECTORY_URL}/{record['filename']}",
                "license": LICENSE,
                "performer_id": PERFORMER_ID,
                "instrument_id": INSTRUMENT_ID,
                "notes": (
                    f"dynamic={record['dynamic']}; unseen holdout file never predicted on; "
                    "onset-aligned clip (-40 dBFS peak-relative 10 ms frames + 20 ms guard); "
                    "stereo, non-anechoic public recording"
                ),
            }
        )

    fieldnames = [
        "sample_id", "task", "instrument", "split", "source_kind", "group_id",
        "audio_path", "label", "offset_seconds", "duration_seconds", "source_url",
        "license", "performer_id", "instrument_id", "notes",
    ]
    manifest_path = root / "manifest.csv"
    with manifest_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    manifest_bytes = manifest_path.read_bytes()

    from app.evaluation.manifest import audio_set_identity, load_manifest

    identity = audio_set_identity(manifest_path, load_manifest(manifest_path))
    audio_digest = identity.sha256
    audio_file_count = identity.file_count

    counts_by_dynamic: dict[str, int] = {}
    counts_by_register = {"low": 0, "middle": 0, "high": 0}
    for record in records:
        counts_by_dynamic[str(record["dynamic"])] = counts_by_dynamic.get(str(record["dynamic"]), 0) + 1
        octave = int(str(record["label"])[-1])
        if octave <= 2:
            counts_by_register["low"] += 1
        elif octave <= 5:
            counts_by_register["middle"] += 1
        else:
            counts_by_register["high"] += 1

    metadata = {
        "schema_version": "smarttuner-public-dataset-v1",
        "dataset_id": dataset_id,
        "source_page_url": SOURCE_PAGE_URL,
        "license": LICENSE,
        "selection": (
            "Unseen holdout: 33 files (11 pp, 11 mf, 11 ff) selected by a fixed "
            "prediction-independent rule - per dynamic, the 11 evenly spaced notes "
            "among upstream files not used by the frozen iowa-piano-2001 development "
            "subset. Clips are onset-aligned with the deterministic -40 dBFS "
            "peak-relative 10 ms frame rule plus a 20 ms guard."
        ),
        "source_recording": (
            "Steinway & Sons model B, Evan Mazunik, November 2001, stereo 16-bit/44.1 kHz, "
            "non-anechoic. Same instrument, performer and session as the development subset."
        ),
        "selection_boundary": (
            "Deterministic evenly spaced selection over non-development files; "
            "no prediction-dependent selection; hashes pin the exact public bytes."
        ),
        "clip_policy": {
            "method": "onset-aligned",
            "onset_rule": "first 10 ms frame at or above peak -40 dBFS",
            "guard_seconds": ONSET_GUARD_SECONDS,
            "duration_seconds": CLIP_DURATION_SECONDS,
        },
        "development_subset_exclusion": {
            dynamic: sorted(notes) for dynamic, notes in DEVELOPMENT_NOTES.items()
        },
        "sample_count": len(records),
        "samples": [
            {
                "sample_id": row["sample_id"],
                "label": row["label"],
                "dynamic": record["dynamic"],
                "audio_filename": record["flac"],
                "audio_sha256": record["flac_sha256"],
                "source_filename": record["filename"],
                "source_size_bytes": record["source_size_bytes"],
                "source_sha256": record["source_sha256"],
                "offset_seconds": record["offset_seconds"],
                "duration_seconds": record["duration_seconds"],
            }
            for row, record in zip(rows, records)
        ],
    }
    (root / "dataset_metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    summary = {
        "schema_version": "smarttuner-public-manifest-summary-v1",
        "dataset_id": dataset_id,
        "source_page_url": SOURCE_PAGE_URL,
        "license": LICENSE,
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "sample_count": len(records),
        "counts_by_dynamic": counts_by_dynamic,
        "counts_by_register": counts_by_register,
        "clip_offset_method": "onset-aligned (-40 dBFS peak-relative 10 ms frames + 20 ms guard)",
        "selection_boundary": selection_boundary,
        "audio_sets": {
            "test": {
                "sha256": audio_digest,
                "file_count": audio_file_count,
            }
        },
    }
    (root / "manifest_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def _excluded_filenames(manifest_paths: list[Path]) -> set[str]:
    import csv

    excluded: set[str] = set()
    for manifest_path in manifest_paths:
        for row in csv.DictReader(manifest_path.open(encoding="utf-8")):
            flac = Path(row["audio_path"]).stem
            excluded.add(f"{flac}.aiff")
    return excluded


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--dataset-id", default=DEFAULT_DATASET_ID)
    parser.add_argument("--group-id", default=GROUP_ID)
    parser.add_argument(
        "--samples-module",
        type=Path,
        default=BACKEND_ROOT / "scripts" / "iowa_piano_holdout_samples.py",
    )
    parser.add_argument(
        "--exclude-manifest",
        type=Path,
        action="append",
        default=[],
        help="manifest whose audio files must leave the candidate pool",
    )
    parser.add_argument(
        "--selection-boundary",
        default=(
            "Evenly spaced selection over non-development files per dynamic; "
            "fixed before any prediction."
        ),
    )
    args = parser.parse_args()

    excluded = _excluded_filenames(list(args.exclude_manifest))
    result = prepare(args.dataset_root, args.dataset_id, args.samples_module, excluded)
    write_manifest(
        args.dataset_root,
        result["records"],
        args.dataset_id,
        args.group_id,
        args.selection_boundary,
    )
    print(f"prepared {len(result['records'])} holdout files at {args.dataset_root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
