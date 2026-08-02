"""Contract tests for the pinned public Iowa piano subset."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from app.evaluation.manifest import load_manifest_snapshot
from app.music.note_converter import note_name_to_midi
from scripts.fetch_iowa_piano import validate_source
from scripts.iowa_piano_samples import IowaPianoSample, SAMPLES, source_url
from scripts.prepare_iowa_piano_manifest import write_manifest


def test_pinned_subset_is_unique_and_spans_dynamics_and_registers() -> None:
    assert len(SAMPLES) == 33
    assert len({sample.filename for sample in SAMPLES}) == len(SAMPLES)
    assert {sample.dynamic for sample in SAMPLES} == {"pp", "mf", "ff"}
    midis = [note_name_to_midi(sample.label) for sample in SAMPLES]
    assert min(midis) == 21
    assert max(midis) == 108
    assert sum(midi <= 47 for midi in midis) == 9
    assert sum(48 <= midi <= 83 for midi in midis) == 12
    assert sum(midi >= 84 for midi in midis) == 12
    assert all(
        url.startswith("https://") and " " not in url
        for url in map(source_url, SAMPLES)
    )


def test_source_validator_checks_size_and_sha256(tmp_path: Path) -> None:
    payload = b"pinned-public-audio"
    path = tmp_path / "fixture.aiff"
    path.write_bytes(payload)
    sample = IowaPianoSample(
        path.name,
        "A4",
        "mf",
        len(payload),
        hashlib.sha256(payload).hexdigest(),
    )

    validate_source(path, sample)
    path.write_bytes(payload + b"changed")
    with pytest.raises(ValueError, match="size mismatch"):
        validate_source(path, sample)


def test_manifest_uses_fixed_public_clips_and_valid_schema(tmp_path: Path) -> None:
    audio_directory = tmp_path / "audio"
    audio_directory.mkdir()
    audio = np.zeros(44_100, dtype=np.float32)
    for sample in SAMPLES:
        sf.write(audio_directory / f"{Path(sample.filename).stem}.flac", audio, 44_100)

    manifest, _ = write_manifest(tmp_path)
    snapshot = load_manifest_snapshot(manifest)

    assert len(snapshot.rows) == 33
    assert {row.source_kind for row in snapshot.rows} == {"public"}
    assert {row.split for row in snapshot.rows} == {"test"}
    assert {row.offset_seconds for row in snapshot.rows} == {0.15}
    assert {row.duration_seconds for row in snapshot.rows} == {0.512}
    assert all("without restrictions" in row.license for row in snapshot.rows)
