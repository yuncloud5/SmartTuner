"""Contract tests for the unseen Iowa piano holdout."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from app.evaluation.manifest import load_manifest
from app.music.note_converter import note_name_to_midi
from scripts.iowa_piano_holdout_samples import SAMPLES as HOLDOUT_SAMPLES
from scripts.iowa_piano_samples import SAMPLES as DEVELOPMENT_SAMPLES
from scripts.prepare_iowa_piano_holdout import (
    ONSET_GUARD_SECONDS,
    _label,
    _onset_start_samples,
    select_holdout,
    write_manifest,
)


def _load_holdout_samples() -> list[dict[str, object]]:
    namespace: dict[str, object] = {}
    module = Path(__file__).resolve().parents[1] / "scripts" / "iowa_piano_holdout_samples.py"
    exec(module.read_text(encoding="utf-8"), namespace)
    return list(namespace["SAMPLES"])  # type: ignore[arg-type]


def test_pinned_holdout_is_unique_spans_dynamics_and_registers() -> None:
    samples = _load_holdout_samples()
    assert len(samples) == 33
    assert len({sample["filename"] for sample in samples}) == 33
    assert {sample["dynamic"] for sample in samples} == {"pp", "mf", "ff"}
    assert {sample["dynamic"] for sample in samples}.issuperset({"pp", "mf", "ff"})
    midis = [note_name_to_midi(str(sample["label"])) for sample in samples]
    # A0 belongs to the development subset, so the holdout's lowest key is A#0.
    assert min(midis) == 22
    # C8 belongs to the development subset in all three dynamics, so the
    # holdout's highest key is B7.
    assert max(midis) == 107
    # The evenly spaced rule yields low 11 / middle 13 / high 9 by MIDI bucket;
    # the exact spread is a property of the rule, not a quota.
    assert sum(midi <= 47 for midi in midis) == 11
    assert sum(48 <= midi <= 83 for midi in midis) == 13
    assert sum(midi >= 84 for midi in midis) == 9
    assert all(
        isinstance(sample["sha256"], str) and len(sample["sha256"]) == 64
        for sample in samples
    )


def test_holdout_never_reuses_development_files_or_notes() -> None:
    holdout = _load_holdout_samples()
    development_files = {sample.filename for sample in DEVELOPMENT_SAMPLES}
    assert not development_files & {sample["filename"] for sample in holdout}

    development_by_dynamic: dict[str, set[str]] = {}
    for sample in DEVELOPMENT_SAMPLES:
        development_by_dynamic.setdefault(sample.dynamic, set()).add(sample.label)
    for sample in holdout:
        assert sample["label"] not in development_by_dynamic[sample["dynamic"]]


def test_selection_rule_is_deterministic() -> None:
    first = select_holdout()
    second = select_holdout()
    assert first == second
    assert len(first) == 33


def test_selection_rule_excludes_consumed_files() -> None:
    excluded = {f"Piano.ff.{note}.aiff" for note in ("A#0", "G1", "D2", "B2", "G3", "E4", "C#5", "A5", "F#6", "D7", "B7")}
    selected = select_holdout(excluded)
    filenames = {row["filename"] for row in selected}
    assert not filenames & excluded
    assert len(selected) == 33


def test_onset_detection_is_deterministic_and_prediction_independent(tmp_path: Path) -> None:
    """The clip offset rule depends only on the source energy envelope."""
    sample_rate = 16_000
    silence = np.zeros(sample_rate, dtype=np.float32)
    tone = 0.5 * np.sin(2 * np.pi * 220 * np.arange(sample_rate) / sample_rate).astype(np.float32)
    audio = np.concatenate([silence, tone]).astype(np.float32)
    first = _onset_start_samples(audio, sample_rate)
    second = _onset_start_samples(audio, sample_rate)
    assert first == second
    assert first == sample_rate  # onset exactly at 1 s
    assert ONSET_GUARD_SECONDS > 0


def test_manifest_uses_onset_aligned_clips_and_valid_schema(tmp_path: Path) -> None:
    audio_directory = tmp_path / "audio"
    audio_directory.mkdir()
    sample_rate = 44_100
    audio = np.zeros(sample_rate, dtype=np.float32)
    records = []
    for sample in _load_holdout_samples():
        stem = Path(str(sample["filename"])).stem
        sf.write(audio_directory / f"{stem}.flac", audio, sample_rate)
        records.append(
            {
                "filename": str(sample["filename"]),
                "label": str(sample["label"]),
                "dynamic": str(sample["dynamic"]),
                "flac": f"{stem}.flac",
                "flac_sha256": hashlib.sha256(b"fixture").hexdigest(),
                "offset_seconds": 1.5,
                "duration_seconds": 0.512,
                "source_size_bytes": 1,
                "source_sha256": hashlib.sha256(b"source").hexdigest(),
            }
        )

    write_manifest(
        tmp_path,
        records,
        "iowa-piano-2001-holdout-test",
        "iowa-steinway-b-evan-mazunik-2001-holdout-test",
        "test selection boundary",
    )

    rows = load_manifest(tmp_path / "manifest.csv")
    assert len(rows) == 33
    assert {row.task for row in rows} == {"single_note"}
    assert {row.split for row in rows} == {"test"}
    assert {row.instrument for row in rows} == {"piano"}
    assert all(row.offset_seconds == 1.5 for row in rows)
    assert all(row.duration_seconds == 0.512 for row in rows)
    assert all("onset-aligned" in row.notes for row in rows)

    summary = __import__("json").loads(
        (tmp_path / "manifest_summary.json").read_text(encoding="utf-8")
    )
    assert summary["sample_count"] == 33
    assert summary["counts_by_dynamic"] == {"ff": 11, "mf": 11, "pp": 11}
    assert summary["clip_offset_method"].startswith("onset-aligned")
