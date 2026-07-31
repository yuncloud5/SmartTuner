"""Contract tests for the reusable offline evaluation framework."""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest
import soundfile as sf

from app.evaluation.audio import load_audio
from app.evaluation.manifest import (
    MANIFEST_FIELDS,
    ManifestValidationError,
    load_manifest,
)
from app.evaluation.metrics import classification_metrics
from app.evaluation.piano import PianoEvaluator
from app.evaluation.registry import EvaluatorRegistry, UnsupportedEvaluatorError
from app.evaluation.runner import GENERATED_RESULT_FILES, evaluate_manifest
from app.music.note_converter import NoteInfo, midi_to_frequency, midi_to_note_name
from scripts.generate_synthetic_piano_fixture import generate_fixture


def _write_wav(path: Path, *, sample_rate: int = 8000) -> None:
    samples = np.arange(sample_rate, dtype=np.float64)
    audio = (0.25 * np.sin(2 * np.pi * 440.0 * samples / sample_rate)).astype(
        np.float32
    )
    sf.write(path, audio, sample_rate, subtype="FLOAT")


def _row(**updates: str) -> dict[str, str]:
    row = {
        "sample_id": "sample-a4",
        "task": "single_note",
        "instrument": "piano",
        "split": "test",
        "source_kind": "synthetic",
        "group_id": "recording-1",
        "audio_path": "a4.wav",
        "label": "A4",
        "offset_seconds": "",
        "duration_seconds": "",
        "source_url": "",
        "license": "",
        "performer_id": "",
        "instrument_id": "synthetic-piano",
        "notes": "",
    }
    row.update(updates)
    return row


def _write_manifest(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def test_manifest_validation_accepts_v1_and_rejects_duplicate_and_split_leak(
    tmp_path: Path,
) -> None:
    _write_wav(tmp_path / "a4.wav")
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, [_row()])

    rows = load_manifest(manifest)

    assert rows[0].sample_id == "sample-a4"
    assert rows[0].label == "A4"

    _write_manifest(manifest, [_row(), _row()])
    with pytest.raises(ManifestValidationError, match="duplicate sample_id"):
        load_manifest(manifest)

    _write_manifest(
        manifest,
        [
            _row(sample_id="one", split="development"),
            _row(sample_id="two", split="test"),
        ],
    )
    with pytest.raises(ManifestValidationError, match="split leak"):
        load_manifest(manifest)


@pytest.mark.parametrize(
    ("updates", "message"),
    [
        ({"audio_path": "missing.wav"}, "does not exist"),
        ({"label": "C9"}, "piano label"),
        ({"offset_seconds": "-0.1"}, "offset_seconds"),
        ({"duration_seconds": "0"}, "duration_seconds"),
        ({"source_kind": "public"}, "source_url"),
    ],
)
def test_manifest_rejects_invalid_rows(
    tmp_path: Path, updates: dict[str, str], message: str
) -> None:
    _write_wav(tmp_path / "a4.wav")
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, [_row(**updates)])

    with pytest.raises(ManifestValidationError, match=message):
        load_manifest(manifest)


def test_audio_loading_downmixes_clips_resamples_and_returns_contiguous_float32(
    tmp_path: Path,
) -> None:
    sample_rate = 8000
    left = np.linspace(-1.0, 1.0, sample_rate, dtype=np.float32)
    right = np.linspace(1.0, -1.0, sample_rate, dtype=np.float32) * 0.5
    sf.write(
        tmp_path / "stereo.wav",
        np.column_stack([left, right]),
        sample_rate,
        subtype="FLOAT",
    )
    manifest = tmp_path / "manifest.csv"
    _write_manifest(
        manifest,
        [
            _row(
                audio_path="stereo.wav",
                offset_seconds="0.25",
                duration_seconds="0.5",
            )
        ],
    )
    row = load_manifest(manifest)[0]

    audio = load_audio(row, manifest, target_sample_rate=16000)

    expected_start = sample_rate // 4
    expected_mono = np.mean(
        np.column_stack([left, right])[expected_start : expected_start + 4000],
        axis=1,
        dtype=np.float64,
    )
    assert audio.dtype == np.float32
    assert audio.ndim == 1
    assert audio.flags.c_contiguous
    assert audio.size == 8000
    assert audio[100] == pytest.approx(expected_mono[50], abs=5e-4)


def test_classification_metrics_cover_correct_wrong_reject_and_empty() -> None:
    records = [
        {
            "expected_label": "A4",
            "predicted_label": "A4",
            "recognized": True,
            "correct": True,
            "cents_error": -2.0,
            "processing_time_ms": 1.0,
        },
        {
            "expected_label": "A4",
            "predicted_label": "C5",
            "recognized": True,
            "correct": False,
            "cents_error": 4.0,
            "processing_time_ms": 2.0,
        },
        {
            "expected_label": "C5",
            "predicted_label": "",
            "recognized": False,
            "correct": False,
            "cents_error": None,
            "processing_time_ms": 3.0,
        },
    ]

    metrics = classification_metrics(records)

    assert metrics["note_accuracy"] == pytest.approx(1 / 3)
    assert metrics["recognition_coverage"] == pytest.approx(2 / 3)
    assert metrics["recognized_only_accuracy"] == pytest.approx(1 / 2)
    assert metrics["mean_absolute_cents_error"] == 2.0
    assert metrics["macro_f1"] == pytest.approx(1 / 3)
    assert metrics["p95_processing_time_ms"] == pytest.approx(2.9)
    assert metrics["evaluated_labels"] == ["A4", "C5"]

    empty = classification_metrics([])
    for key in (
        "note_accuracy",
        "recognition_coverage",
        "recognized_only_accuracy",
        "mean_absolute_cents_error",
        "macro_f1",
        "p95_processing_time_ms",
    ):
        assert empty[key] is None


class _Recognizer:
    def __init__(self, result: NoteInfo | None = None, error: Exception | None = None):
        self.result = result
        self.error = error

    def process(self, audio: np.ndarray) -> NoteInfo | None:
        if self.error is not None:
            raise self.error
        return self.result


def _note(midi: int, cents: float = 0.0) -> NoteInfo:
    target = midi_to_frequency(midi)
    return NoteInfo(
        midi_note=midi,
        note_name=midi_to_note_name(midi),
        octave=midi // 12 - 1,
        frequency=target * 2 ** (cents / 1200.0),
        target_frequency=target,
        cents_error=cents,
    )


@pytest.mark.parametrize(
    ("recognizer", "recognized", "correct", "reason"),
    [
        (_Recognizer(_note(69, 1.5)), True, True, ""),
        (_Recognizer(_note(72)), True, False, ""),
        (_Recognizer(None), False, False, "unrecognized"),
        (_Recognizer(error=RuntimeError("boom")), False, False, "RuntimeError: boom"),
    ],
)
def test_piano_evaluator_reports_correct_wrong_reject_and_error(
    recognizer: _Recognizer,
    recognized: bool,
    correct: bool,
    reason: str,
) -> None:
    evaluator = PianoEvaluator(sample_rate=16000, recognizer=recognizer)

    prediction = evaluator.predict(
        expected_label="A4", audio=np.ones(4096, dtype=np.float32)
    )

    assert prediction.recognized is recognized
    assert prediction.correct is correct
    assert prediction.error_reason == reason
    assert prediction.processing_time_ms >= 0


def test_registry_has_clear_unsupported_task_error() -> None:
    with pytest.raises(UnsupportedEvaluatorError, match="chord/guitar"):
        EvaluatorRegistry().create("chord", "guitar", sample_rate=16000)


def test_runner_separates_source_split_and_register_metrics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("low.wav", "middle.wav", "high.wav"):
        _write_wav(tmp_path / name)
    manifest = tmp_path / "manifest.csv"
    rows = [
        _row(sample_id="low", group_id="low", audio_path="low.wav", label="A0"),
        _row(
            sample_id="middle",
            group_id="middle",
            audio_path="middle.wav",
            label="A4",
            source_kind="public",
            source_url="https://example.test/piano-a4",
            license="CC0-1.0",
        ),
        _row(
            sample_id="high",
            group_id="high",
            audio_path="high.wav",
            label="C8",
            source_kind="real",
        ),
    ]
    _write_manifest(manifest, rows)

    predictions = iter([_note(21), _note(69), None])
    recognizer = _Recognizer()

    def next_prediction(audio: np.ndarray) -> NoteInfo | None:
        return next(predictions)

    recognizer.process = next_prediction  # type: ignore[method-assign]
    monkeypatch.setattr(
        "app.evaluation.piano.PianoRecognizer",
        lambda sample_rate: recognizer,
    )

    output = tmp_path / "results"
    summary = evaluate_manifest(
        manifest_path=manifest,
        split="test",
        output_path=output,
        sample_rate=16000,
    )

    assert summary["sample_counts"]["all"] == 3
    assert set(summary["metrics_by_register"]) == {"low", "middle", "high"}
    assert set(summary["metrics_by_source_kind"]) == {
        "synthetic",
        "public",
        "real",
    }
    assert set(summary["metrics_by_split"]["test"]) == {
        "synthetic",
        "public",
        "real",
    }
    assert summary["note_accuracy"] is None
    assert summary["aggregate_metrics_source_kind"] is None
    assert summary["aggregate_metrics_suppressed_reason"]
    assert summary["metrics_by_register"]["high"]["real"][
        "recognition_coverage"
    ] == 0.0
    assert set(path.name for path in output.iterdir()) == set(GENERATED_RESULT_FILES)


def test_runner_refuses_existing_output_and_overwrite_preserves_unknown_files(
    tmp_path: Path,
) -> None:
    _write_wav(tmp_path / "a4.wav", sample_rate=16000)
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, [_row()])
    output = tmp_path / "results"
    output.mkdir()
    keep = output / "keep.txt"
    keep.write_text("owned by caller", encoding="utf-8")

    with pytest.raises(FileExistsError, match="--overwrite"):
        evaluate_manifest(manifest, "test", output)

    evaluate_manifest(manifest, "test", output, overwrite=True)

    assert keep.read_text(encoding="utf-8") == "owned by caller"
    assert all((output / name).is_file() for name in GENERATED_RESULT_FILES)


def test_runner_rejects_root_like_output_targets(tmp_path: Path) -> None:
    _write_wav(tmp_path / "a4.wav", sample_rate=16000)
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, [_row()])

    with pytest.raises(ValueError, match="non-root"):
        evaluate_manifest(manifest, "test", Path.cwd(), overwrite=True)


def test_synthetic_generator_and_cli_end_to_end(tmp_path: Path) -> None:
    generated = tmp_path / "generated-fixture"
    result = tmp_path / "generated-results"
    manifest = generate_fixture(generated)

    with manifest.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert {"A0", "A4", "C8"}.issubset({row["label"] for row in rows})
    assert {row["source_kind"] for row in rows} == {"synthetic"}

    backend = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(backend)
    completed = subprocess.run(
        [
            sys.executable,
            str(backend / "scripts" / "evaluate_manifest.py"),
            "--manifest",
            str(manifest),
            "--split",
            "test",
            "--output",
            str(result),
            "--sample-rate",
            "16000",
        ],
        cwd=backend,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    summary = json.loads((result / "summary.json").read_text(encoding="utf-8"))
    assert summary["sample_counts"]["all"] >= 6
    assert set(summary["metrics_by_source_kind"]) == {"synthetic"}
    assert summary["aggregate_metrics_source_kind"] == "synthetic"
    assert summary["note_accuracy"] == summary["metrics_by_source_kind"][
        "synthetic"
    ]["note_accuracy"]
