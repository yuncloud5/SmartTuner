"""Index the Guitar-TECHS amplifier-microphone chord holdout (P1, maj/min sets).

This dataset ships no upstream manifest, so the metadata is generated from the
files themselves. Audio and MIDI checksums are recorded so the holdout can be
re-verified without committing the multi-hundred-megabyte archives.

Only provenance and per-file identity are produced here. A schema-valid
``manifest.csv`` requires segmenting the per-string MIDI ground truth into
chord spans, which needs an explicit, reviewed segmentation policy; that step
is intentionally not performed by this script.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys

import soundfile as sf

DATASET_ID = "guitar-techs-14963133-p1-chords-holdout"
SOURCE_URL = "https://zenodo.org/records/14963133"
LICENSE = "CC BY 4.0"
DOI = "10.1109/ICASSP49660.2025.10887996"
SOURCE_RELEASE = {
    "archive": "P1_chords.zip",
    "archive_size_bytes": 981741162,
    "archive_md5": "be9ef8bbdceb1912d565254e607a6d94",
    "zenodo_record": 14963133,
    "zenodo_parent_record": 14963132,
    "version": "v1",
    "publication_date": "2025-04-06",
}
CITATION = (
    "Pedroza, Hegel, et al. \"Guitar-TECHS: An Electric Guitar Dataset Covering "
    "Techniques, Musical Excerpts, Chords and Scales Using a Diverse Array of "
    "Hardware.\" ICASSP 2025 - 2025 IEEE International Conference on Acoustics, "
    "Speech and Signal Processing (ICASSP). IEEE, 2025."
)
NAME_PATTERN = re.compile(r"^micamp_Set([1-4])_(maj|min)\.wav$")
EXPECTED_FILES = 8
EXPECTED_SAMPLE_RATE = 48000
EXPECTED_CHANNELS = 1
DURATION_TOLERANCE_SECONDS = 0.05


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_varint(data: bytes, pos: int) -> tuple[int, int]:
    value = 0
    while True:
        byte = data[pos]
        pos += 1
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            return value, pos


def midi_summary(path: Path) -> dict[str, object]:
    """Return note counts and pitch span without decoding chord labels."""
    data = path.read_bytes()
    if data[:4] != b"MThd":
        raise ValueError(f"not a MIDI file: {path}")
    _, track_count, division = struct.unpack(">HHH", data[8:14])
    pos = 14
    pitches: set[int] = set()
    note_on_count = 0
    max_tick = 0
    tempo_events = 0
    microseconds_per_quarter: int | None = None
    while pos < len(data) - 8:
        if data[pos : pos + 4] != b"MTrk":
            break
        length = struct.unpack(">I", data[pos + 4 : pos + 8])[0]
        body = data[pos + 8 : pos + 8 + length]
        pos += 8 + length
        cursor = 0
        tick = 0
        running: int | None = None
        while cursor < len(body):
            delta, cursor = _read_varint(body, cursor)
            tick += delta
            status = body[cursor]
            if status < 0x80:
                status = running
                if status is None:
                    break
            else:
                cursor += 1
            if status == 0xFF:
                meta = body[cursor]
                cursor += 1
                size, cursor = _read_varint(body, cursor)
                payload = body[cursor : cursor + size]
                cursor += size
                if meta == 0x51 and size == 3:
                    tempo_events += 1
                    if microseconds_per_quarter is None:
                        microseconds_per_quarter = int.from_bytes(payload, "big")
                continue
            if status in (0xF0, 0xF7):
                size, cursor = _read_varint(body, cursor)
                cursor += size
                continue
            running = status
            kind = status & 0xF0
            if kind in (0x80, 0x90, 0xA0, 0xB0, 0xE0):
                first, second = body[cursor], body[cursor + 1]
                cursor += 2
                if kind == 0x90 and second > 0:
                    note_on_count += 1
                    pitches.add(first)
            else:
                cursor += 1
            max_tick = max(max_tick, tick)
    if not pitches:
        raise ValueError(f"MIDI file exposes no note-on events: {path}")
    if division <= 0:
        raise ValueError(f"MIDI file declares an unusable division: {path}")
    tempo = microseconds_per_quarter or 500000
    return {
        "track_count": track_count,
        "ticks_per_quarter": division,
        "tempo_event_count": tempo_events,
        "microseconds_per_quarter": tempo,
        "note_on_count": note_on_count,
        "distinct_pitch_count": len(pitches),
        "midi_pitch_min": min(pitches),
        "midi_pitch_max": max(pitches),
        "last_event_tick": max_tick,
        "midi_span_seconds": round(max_tick / division * (tempo / 1_000_000), 3),
    }


def build_metadata(root: Path) -> dict[str, object]:
    if not root.is_dir():
        raise FileNotFoundError(f"dataset root does not exist: {root}")
    audio_paths = sorted(root.glob("*.wav"))
    if len(audio_paths) != EXPECTED_FILES:
        raise ValueError(
            f"expected {EXPECTED_FILES} holdout WAV files, found {len(audio_paths)}"
        )

    samples: list[dict[str, object]] = []
    seen_keys: set[tuple[str, str]] = set()
    for audio_path in audio_paths:
        match = NAME_PATTERN.match(audio_path.name)
        if match is None:
            raise ValueError(f"unexpected holdout filename: {audio_path.name}")
        performance_set, quality = match.group(1), match.group(2)
        if (performance_set, quality) in seen_keys:
            raise ValueError(f"duplicate performance set and quality: {audio_path.name}")
        seen_keys.add((performance_set, quality))

        midi_path = root / f"midi_Set{performance_set}_{quality}.mid"
        if not midi_path.is_file():
            raise ValueError(f"missing synchronized MIDI for {audio_path.name}")

        info = sf.info(audio_path)
        if info.samplerate != EXPECTED_SAMPLE_RATE or info.channels != EXPECTED_CHANNELS:
            raise ValueError(
                f"{audio_path.name} must be {EXPECTED_SAMPLE_RATE} Hz mono, "
                f"found {info.samplerate} Hz / {info.channels} channel(s)"
            )
        audio_duration = info.frames / info.samplerate
        summary = midi_summary(midi_path)
        midi_duration = float(summary["midi_span_seconds"])
        if abs(midi_duration - audio_duration) > DURATION_TOLERANCE_SECONDS:
            raise ValueError(
                f"{midi_path.name} span {midi_duration:.3f}s does not match "
                f"{audio_path.name} duration {audio_duration:.3f}s"
            )

        samples.append(
            {
                "sample_id": f"guitar-techs-p1-set{performance_set}-{quality}",
                "performance_set": f"Set{performance_set}",
                "quality_family": quality,
                "audio_filename": audio_path.name,
                "audio_size_bytes": audio_path.stat().st_size,
                "audio_sha256": sha256(audio_path),
                "format": info.format,
                "subtype": info.subtype,
                "sample_rate": info.samplerate,
                "channels": info.channels,
                "frames": info.frames,
                "duration_seconds": round(audio_duration, 3),
                "midi_filename": midi_path.name,
                "midi_size_bytes": midi_path.stat().st_size,
                "midi_sha256": sha256(midi_path),
                **summary,
            }
        )

    samples.sort(key=lambda item: str(item["sample_id"]))
    return {
        "schema_version": "smarttuner-public-dataset-v1",
        "dataset_id": DATASET_ID,
        "source_page_url": SOURCE_URL,
        "license": LICENSE,
        "doi": DOI,
        "citation": CITATION,
        "source_release": SOURCE_RELEASE,
        "selection": (
            "All eight amplifier-microphone performances of chord Sets 1-4 in the "
            "P1 (first performer) chord package, limited to the major and minor "
            "quality families. Direct-input, egocentric, and exocentric microphone "
            "signals, the remaining chord qualities, and performers P2/P3 are not "
            "included."
        ),
        "source_recording": (
            "Electric guitar performed by professional player P1, captured at the "
            "amplifier microphone, 48 kHz mono PCM 16-bit. Per-string MIDI ground "
            "truth was recorded with a Fishman Triple Play Connect pickup."
        ),
        "synchronization": {
            "synchronized": True,
            "declared_misalignment_ms": 100,
            "note": (
                "Upstream states signals may exhibit up to 100 ms of misalignment "
                "against the MIDI labels. Frame-level evaluation must apply an "
                "alignment correction before scoring."
            ),
        },
        "midi_label_semantics": (
            "Note-on events are emitted per string and therefore arrive in quick "
            "succession rather than at one instant, matching a strummed chord. "
            "Chord spans must be derived with an explicit segmentation policy "
            "instead of naive simultaneous-onset grouping."
        ),
        "sample_count": len(samples),
        "samples": samples,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    root = args.dataset_root.resolve()
    output = args.output or root / "dataset_metadata.json"
    if output.exists() and not args.overwrite:
        raise FileExistsError(f"{output} already exists; pass --overwrite")

    metadata = build_metadata(root)
    temporary = output.with_suffix(output.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, output)
    print(f"wrote {output}")
    print(
        f"indexed {metadata['sample_count']} performances, "
        f"{sum(int(item['note_on_count']) for item in metadata['samples'])} note-on events"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
