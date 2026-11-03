"""Build an onset-aligned development diagnostic manifest for the Iowa 33.

The frozen iowa-piano-2001 development subset keeps its historical fixed
0.150 s clip manifest.  This script derives a development-only variant
with the same onset-aligned clip policy as the holdout protocol so the
protocol effect can be measured on already-seen files without touching
the frozen development manifest or the historical 0.4848 evidence.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import soundfile as sf

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.evaluation.manifest import audio_set_identity, load_manifest  # noqa: E402

ONSET_GUARD_SECONDS = 0.020
CLIP_DURATION_SECONDS = 0.512
ONSET_FRAME_SECONDS = 0.010
ONSET_RELATIVE_DB = -40.0


def onset_start_samples(mono: np.ndarray, sample_rate: int) -> int:
    frame = max(1, int(ONSET_FRAME_SECONDS * sample_rate))
    peak = float(np.abs(mono).max())
    if peak <= 0:
        return 0
    threshold = peak * 10 ** (ONSET_RELATIVE_DB / 20)
    for start in range(0, len(mono) - frame + 1, frame):
        if float(np.sqrt(np.mean(mono[start : start + frame] ** 2))) >= threshold:
            return start
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    rows = load_manifest(args.source_manifest)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    audio_output = args.output_dir / "audio"
    audio_output.mkdir(exist_ok=True)

    fieldnames = [
        "sample_id", "task", "instrument", "split", "source_kind", "group_id",
        "audio_path", "label", "offset_seconds", "duration_seconds", "source_url",
        "license", "performer_id", "instrument_id", "notes",
    ]
    output_rows = []
    for row in rows:
        source_audio = (args.dataset_root / row.audio_path).resolve()
        audio, sample_rate = sf.read(str(source_audio), dtype="float32", always_2d=True)
        mono = audio.mean(axis=1).astype(np.float64)
        onset = onset_start_samples(mono, sample_rate)
        offset = (onset + ONSET_GUARD_SECONDS * sample_rate) / sample_rate

        # Re-encode the full recording as FLAC so the diagnostic manifest is
        # self-contained and byte-pinned like the holdout.
        flac_name = source_audio.name
        sf.write(audio_output / flac_name, audio, sample_rate, format="FLAC", subtype="PCM_16")
        output_rows.append(
            {
                "sample_id": row.sample_id,
                "task": row.task,
                "instrument": row.instrument,
                "split": row.split,
                "source_kind": row.source_kind,
                "group_id": row.group_id + "-onset-diagnostic",
                "audio_path": f"audio/{flac_name}",
                "label": row.label,
                "offset_seconds": f"{offset:.6f}",
                "duration_seconds": f"{CLIP_DURATION_SECONDS:.6f}",
                "source_url": row.source_url,
                "license": row.license,
                "performer_id": row.performer_id,
                "instrument_id": row.instrument_id,
                "notes": row.notes.replace(
                    "fixed clip chosen before prediction",
                    "onset-aligned development diagnostic clip (-40 dBFS + 20 ms guard)",
                ),
            }
        )

    manifest_path = args.output_dir / "manifest.csv"
    with manifest_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(output_rows)

    identity = audio_set_identity(manifest_path, load_manifest(manifest_path))
    summary = {
        "schema_version": "smarttuner-public-manifest-summary-v1",
        "dataset_id": "iowa-piano-2001-onset-diagnostic",
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "sample_count": len(output_rows),
        "clip_offset_method": "onset-aligned (-40 dBFS peak-relative 10 ms frames + 20 ms guard)",
        "selection_boundary": (
            "Development-only re-clip of the frozen 33-file iowa-piano-2001 subset; "
            "not an independent test."
        ),
        "audio_sets": {
            "test": {
                "sha256": identity.sha256,
                "file_count": identity.file_count,
            }
        },
    }
    (args.output_dir / "manifest_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"wrote onset-aligned development diagnostic manifest with {len(output_rows)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
