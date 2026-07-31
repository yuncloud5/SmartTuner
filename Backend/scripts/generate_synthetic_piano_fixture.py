"""Generate deterministic synthetic piano notes for chain-only smoke testing."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import numpy as np
import soundfile as sf

from app.evaluation.manifest import MANIFEST_FIELDS
from app.music.note_converter import midi_to_frequency, midi_to_note_name

FIXTURE_MIDI_NOTES = (21, 33, 48, 60, 69, 84, 96, 108)
FIXTURE_SAMPLE_RATE = 16000
FIXTURE_DURATION_SECONDS = 1.5


def _synthesize_note(midi: int) -> np.ndarray:
    frame_count = int(FIXTURE_SAMPLE_RATE * FIXTURE_DURATION_SECONDS)
    time = np.arange(frame_count, dtype=np.float64) / FIXTURE_SAMPLE_RATE
    frequency = midi_to_frequency(midi)
    audio = (
        0.65 * np.sin(2 * np.pi * frequency * time)
        + 0.18 * np.sin(2 * np.pi * frequency * 2 * time)
        + 0.08 * np.sin(2 * np.pi * frequency * 3 * time)
    )
    fade_frames = int(0.02 * FIXTURE_SAMPLE_RATE)
    fade = np.linspace(0.0, 1.0, fade_frames, dtype=np.float64)
    audio[:fade_frames] *= fade
    audio[-fade_frames:] *= fade[::-1]
    peak = float(np.max(np.abs(audio)))
    return np.ascontiguousarray(0.8 * audio / peak, dtype=np.float32)


def generate_fixture(output_path: str | Path) -> Path:
    """Write a fresh generated fixture directory and return its manifest."""
    output = Path(output_path).resolve()
    if output == Path(output.anchor) or output == Path.home().resolve():
        raise ValueError("output must be an explicit non-root generated directory")
    if output.exists():
        raise FileExistsError(f"generated fixture directory already exists: {output}")
    output.mkdir(parents=True)

    rows: list[dict[str, str]] = []
    for midi in FIXTURE_MIDI_NOTES:
        label = midi_to_note_name(midi)
        filename = f"{midi:03d}-{label.replace('#', 'sharp')}.wav"
        sf.write(
            output / filename,
            _synthesize_note(midi),
            FIXTURE_SAMPLE_RATE,
            subtype="FLOAT",
        )
        rows.append(
            {
                "sample_id": f"synthetic-piano-{midi:03d}",
                "task": "single_note",
                "instrument": "piano",
                "split": "test",
                "source_kind": "synthetic",
                "group_id": f"generated-tone-{midi:03d}",
                "audio_path": filename,
                "label": label,
                "offset_seconds": "",
                "duration_seconds": "",
                "source_url": "",
                "license": "",
                "performer_id": "",
                "instrument_id": "deterministic-additive-synth-v1",
                "notes": (
                    "Generated smoke fixture; not real piano accuracy evidence."
                ),
            }
        )

    manifest = output / "manifest.csv"
    with manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return manifest


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    return parser


def main() -> int:
    manifest = generate_fixture(_parser().parse_args().output)
    print(manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
