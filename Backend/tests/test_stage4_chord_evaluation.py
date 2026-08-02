"""Tests for the locked Stage 4 steady-chord CQT evaluator."""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from app.evaluation.cqt_chord import (
    STAGE4_SAMPLE_RATE,
    STAGE4_WINDOW_SIZE,
    Stage4CqtChordEvaluator,
    Stage4CqtChromaExtractor,
)
from app.evaluation.manifest import MANIFEST_FIELDS
from app.evaluation.registry import EvaluatorRegistry
from app.evaluation.runner import evaluate_manifest


def _c_major() -> np.ndarray:
    time = np.arange(STAGE4_WINDOW_SIZE, dtype=np.float64) / STAGE4_SAMPLE_RATE
    audio = sum(
        np.sin(2.0 * np.pi * frequency * time)
        + 0.25 * np.sin(2.0 * np.pi * 2.0 * frequency * time)
        for frequency in (130.8128, 164.8138, 195.9977)
    )
    envelope = np.ones_like(audio)
    envelope[:256] = np.linspace(0.0, 1.0, 256, endpoint=False)
    envelope[-256:] = np.linspace(1.0, 0.0, 256, endpoint=False)
    return np.asarray(0.12 * audio * envelope, dtype=np.float32)


def test_cqt_extractor_is_locked_auditable_and_normalized() -> None:
    extractor = Stage4CqtChromaExtractor(STAGE4_SAMPLE_RATE)

    features = extractor.extract(_c_major())

    assert extractor.analysis_window_size == STAGE4_WINDOW_SIZE
    assert features.chroma.shape == (12,)
    assert np.linalg.norm(features.chroma) == pytest.approx(1.0)
    assert features.hop_length == 256
    assert features.bins_per_octave == 36
    with pytest.raises(ValueError, match="locked to 16000"):
        Stage4CqtChromaExtractor(48_000)


def test_locked_evaluator_recognizes_fixture_and_publishes_algorithm_config(
    tmp_path: Path,
) -> None:
    audio = _c_major()
    evaluator = Stage4CqtChordEvaluator()
    prediction = evaluator.predict("C_major", audio)

    assert prediction.predicted_label == "C_major"
    assert prediction.correct is True

    sf.write(tmp_path / "c-major.wav", audio, STAGE4_SAMPLE_RATE)
    manifest = tmp_path / "manifest.csv"
    row = {
        "sample_id": "c-major",
        "task": "chord",
        "instrument": "guitar",
        "split": "test",
        "source_kind": "synthetic",
        "group_id": "fixture",
        "audio_path": "c-major.wav",
        "label": "C_major",
        "offset_seconds": "",
        "duration_seconds": "",
        "source_url": "",
        "license": "",
        "performer_id": "",
        "instrument_id": "",
        "notes": "locked evaluator fixture",
    }
    with manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerow(row)
    registry = EvaluatorRegistry()
    registry.register(
        "chord",
        "guitar",
        lambda sample_rate: Stage4CqtChordEvaluator(sample_rate),
    )

    summary = evaluate_manifest(
        manifest,
        "test",
        tmp_path / "results",
        sample_rate=STAGE4_SAMPLE_RATE,
        registry=registry,
    )

    assert summary["algorithm_identifier"].endswith("stage4-steady-v1")
    assert summary["config"]["algorithm"]["evidence_scope"] == (
        "offline-steady-clip-not-realtime"
    )
    assert summary["config"]["algorithm"]["analysis_window_seconds"] == 0.768
