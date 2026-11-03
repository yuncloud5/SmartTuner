"""Contract tests for the reusable offline evaluation framework."""

from __future__ import annotations

import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest
import soundfile as sf

from app.chord.classifier import ChordTemplateClassifier
from app.chord.models import ChordResult, rejected_chord_result
from app.evaluation.chord import ChordEvaluator
from app.evaluation import environment as environment_module
from app.evaluation import runner as runner_module
from app.evaluation.audio import load_audio
from app.evaluation.errors import AudioLoadError, RecoverablePredictionError
from app.evaluation.manifest import (
    MANIFEST_FIELDS,
    ManifestValidationError,
    audio_set_identity,
    load_manifest,
    load_manifest_snapshot,
    verified_audio_set_identity,
)
from app.evaluation.metrics import classification_metrics
from app.evaluation.piano import PianoEvaluator
from app.evaluation.protocol import Prediction
from app.evaluation.registry import EvaluatorRegistry, UnsupportedEvaluatorError
from app.evaluation.result_validation import load_validated_result
from app.evaluation.runner import GENERATED_RESULT_FILES, evaluate_manifest
from app.music.note_converter import NoteInfo, midi_to_frequency, midi_to_note_name
from scripts.generate_synthetic_piano_fixture import generate_fixture


def _locked_stage4_identity() -> dict[str, object]:
    """Build a canonical evidence identity for validator-focused unit tests."""
    packages = environment_module.stage4_locked_packages()
    return {
        "python_implementation": "CPython",
        "python_version": environment_module.EXPECTED_PYTHON,
        "expected_python_version": environment_module.EXPECTED_PYTHON,
        "system": environment_module.EXPECTED_SYSTEM,
        "pointer_bits": environment_module.EXPECTED_POINTER_BITS,
        "platform": "unit-test-stage4-lock",
        "machine": "AMD64",
        "processor": "unit-test",
        "lock_file": "Backend/requirements-stage4-lock.txt",
        "lock_sha256": hashlib.sha256(
            environment_module.STAGE4_LOCK_PATH.read_bytes()
        ).hexdigest(),
        "package_count": len(packages),
        "installed_packages": packages,
        "environment_matches_lock": True,
        "mismatches": [],
    }


def _write_wav(path: Path, *, sample_rate: int = 8000) -> None:
    samples = np.arange(sample_rate, dtype=np.float64)
    audio = (0.25 * np.sin(2 * np.pi * 440.0 * samples / sample_rate)).astype(
        np.float32
    )
    sf.write(path, audio, sample_rate, subtype="FLOAT")


def _write_chord_wav(path: Path, *, sample_rate: int = 16000) -> None:
    sample_count = 4096
    time = np.arange(sample_count, dtype=np.float64) / sample_rate
    frequencies = (261.625565, 329.627557, 391.995436)
    audio = sum(np.sin(2 * np.pi * frequency * time) for frequency in frequencies)
    audio = (0.8 * audio / np.max(np.abs(audio))).astype(np.float32)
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
        ({"task": "chord", "label": "Cm"}, "chord label"),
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


@pytest.mark.parametrize(
    "updates",
    [
        {"sample_id": " sample-a4"},
        {"group_id": "recording-1 "},
        {"offset_seconds": " 0.1"},
        {"performer_id": " performer"},
    ],
)
def test_manifest_rejects_schema_field_whitespace(
    tmp_path: Path, updates: dict[str, str]
) -> None:
    _write_wav(tmp_path / "a4.wav")
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, [_row(**updates)])

    with pytest.raises(ManifestValidationError, match="whitespace"):
        load_manifest(manifest)


def test_manifest_preserves_notes_verbatim(tmp_path: Path) -> None:
    _write_wav(tmp_path / "a4.wav")
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, [_row(notes="  keep this note exactly  ")])

    assert load_manifest(manifest)[0].notes == "  keep this note exactly  "


def test_manifest_rejects_reordered_header(tmp_path: Path) -> None:
    _write_wav(tmp_path / "a4.wav")
    manifest = tmp_path / "manifest.csv"
    fields = list(MANIFEST_FIELDS)
    fields[0], fields[1] = fields[1], fields[0]
    with manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerow(_row())

    with pytest.raises(ManifestValidationError, match="unsupported manifest schema"):
        load_manifest(manifest)


def test_manifest_rejects_malformed_csv_and_invalid_utf8(tmp_path: Path) -> None:
    _write_wav(tmp_path / "a4.wav")
    malformed = tmp_path / "malformed.csv"
    row = _row()
    malformed.write_text(
        ",".join(MANIFEST_FIELDS)
        + "\n"
        + ",".join(row[field] for field in MANIFEST_FIELDS[:-1])
        + ',"unterminated',
        encoding="utf-8",
    )
    with pytest.raises(ManifestValidationError, match="invalid CSV"):
        load_manifest(malformed)

    invalid_utf8 = tmp_path / "invalid-utf8.csv"
    invalid_utf8.write_bytes(b"\xff\xfe\x80")
    with pytest.raises(ManifestValidationError, match="UTF-8"):
        load_manifest(invalid_utf8)


def test_manifest_rejects_absolute_and_escaping_audio_paths(tmp_path: Path) -> None:
    manifest_directory = tmp_path / "manifest"
    manifest_directory.mkdir()
    inside = manifest_directory / "a4.wav"
    outside = tmp_path / "outside.wav"
    _write_wav(inside)
    _write_wav(outside)
    manifest = manifest_directory / "manifest.csv"

    _write_manifest(manifest, [_row(audio_path=str(inside.resolve()))])
    with pytest.raises(ManifestValidationError, match="relative"):
        load_manifest(manifest)

    _write_manifest(manifest, [_row(audio_path="../outside.wav")])
    with pytest.raises(ManifestValidationError, match="escapes"):
        load_manifest(manifest)


def test_manifest_rejects_public_row_without_license(tmp_path: Path) -> None:
    _write_wav(tmp_path / "a4.wav")
    manifest = tmp_path / "manifest.csv"
    _write_manifest(
        manifest,
        [
            _row(
                source_kind="public",
                source_url="https://example.test/a4.wav",
                license="",
            )
        ],
    )

    with pytest.raises(ManifestValidationError, match="license"):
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
            "processing_time_ms": None,
        },
    ]

    metrics = classification_metrics(records)

    assert metrics["note_accuracy"] == pytest.approx(1 / 3)
    assert metrics["recognition_coverage"] == pytest.approx(2 / 3)
    assert metrics["recognized_only_accuracy"] == pytest.approx(1 / 2)
    assert metrics["mean_absolute_cents_error"] == 2.0
    assert metrics["macro_f1"] == pytest.approx(1 / 3)
    assert metrics["p95_processing_time_ms"] == pytest.approx(1.95)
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
    ("recognizer", "recognized", "correct", "reason", "stage"),
    [
        (_Recognizer(_note(69, 1.5)), True, True, "", ""),
        (_Recognizer(_note(72)), True, False, "", ""),
        (_Recognizer(None), False, False, "unrecognized", ""),
        (
            _Recognizer(error=RecoverablePredictionError("boom")),
            False,
            False,
            "RecoverablePredictionError: boom",
            "prediction",
        ),
    ],
)
def test_piano_evaluator_reports_correct_wrong_reject_and_error(
    recognizer: _Recognizer,
    recognized: bool,
    correct: bool,
    reason: str,
    stage: str,
) -> None:
    evaluator = PianoEvaluator(sample_rate=16000, recognizer=recognizer)

    prediction = evaluator.predict(
        expected_label="A4", audio=np.ones(4096, dtype=np.float32)
    )

    assert prediction.recognized is recognized
    assert prediction.correct is correct
    assert prediction.error_reason == reason
    assert prediction.error_stage == stage
    assert prediction.processing_time_ms is not None
    assert prediction.processing_time_ms >= 0


def test_registry_has_clear_unsupported_task_error() -> None:
    with pytest.raises(UnsupportedEvaluatorError, match="single_note/guitar"):
        EvaluatorRegistry().create("single_note", "guitar", sample_rate=16000)


def test_piano_evaluator_publishes_product_yin_configuration() -> None:
    config = PianoEvaluator(sample_rate=16000).evaluation_config

    assert config["pitch_algorithm"] == "librosa.yin"
    assert config["sample_rate"] == 16000
    assert config["frame_length_samples"] == 4096
    assert config["center"] is False
    # Piano-specific gate since the 2026-11-03 pp-coverage workstream.
    assert config["raw_rms_silence_threshold"] == pytest.approx(5e-4)
    assert config["high_register_assist"] is True
    assert config["high_register_floor_hz"] == 1500.0
    assert config["subharmonic_guard_ratio"] == 0.30
    assert config["midi_min"] == 21
    assert config["midi_max"] == 108


class _ProductChordRecognizer:
    def __init__(self, result: ChordResult) -> None:
        self.result = result

    def process(self, audio: np.ndarray) -> ChordResult:
        return self.result


def test_chord_evaluator_adapts_product_result_and_rejection() -> None:
    recognized = ChordTemplateClassifier().classify(
        np.array([1, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0], dtype=np.float64)
    )
    prediction = ChordEvaluator(recognizer=_ProductChordRecognizer(recognized)).predict(
        "C_major", np.ones(4096, dtype=np.float32)
    )
    rejected = ChordEvaluator(
        recognizer=_ProductChordRecognizer(rejected_chord_result("ambiguous"))
    ).predict("C_major", np.ones(4096, dtype=np.float32))

    assert prediction.predicted_label == "C_major"
    assert prediction.expected_midi is None
    assert prediction.predicted_midi is None
    assert prediction.recognized is True
    assert prediction.correct is True
    assert prediction.cents_error is None
    assert rejected.predicted_label == ""
    assert rejected.recognized is False
    assert rejected.error_reason == "ambiguous"


@pytest.mark.parametrize("instrument", ["piano", "guitar"])
def test_default_registry_runs_product_chord_evaluator(
    tmp_path: Path,
    instrument: str,
) -> None:
    _write_chord_wav(tmp_path / "c-major.wav")
    manifest = tmp_path / "manifest.csv"
    _write_manifest(
        manifest,
        [
            _row(
                task="chord",
                instrument=instrument,
                label="C_major",
                audio_path="c-major.wav",
                sample_id=f"{instrument}-c-major",
                group_id=f"{instrument}-c-major",
            )
        ],
    )

    summary = evaluate_manifest(
        manifest,
        "test",
        tmp_path / "results",
    )

    assert summary["algorithm_identifier"] == "chord-major-minor-stft-template-v1"
    assert summary["evaluated_labels"] == ["C_major"]
    metrics = summary["metrics_by_source_kind"]["synthetic"]
    # The v1 shared schema keeps the historical task-neutral numerator under
    # ``note_accuracy``; Stage 2 deliberately does not mutate result shape.
    assert metrics["note_accuracy"] == 1.0
    assert metrics["macro_f1"] == 1.0


class _ChordEvaluator:
    algorithm_identifier = "test-chord-v1"
    canonical_labels = ("C_major", "C_minor")

    def predict(self, expected_label: str, audio: np.ndarray) -> Prediction:
        return Prediction(
            expected_label=expected_label,
            expected_midi=None,
            predicted_label="C_major",
            predicted_midi=None,
            recognized=True,
            correct=expected_label == "C_major",
            cents_error=None,
            processing_time_ms=4.0,
            error_reason="",
            error_stage="",
        )


def test_runner_rejects_selected_split_with_mixed_evaluator_pairs(
    tmp_path: Path,
) -> None:
    _write_wav(tmp_path / "a4.wav", sample_rate=16000)
    manifest = tmp_path / "manifest.csv"
    _write_manifest(
        manifest,
        [
            _row(sample_id="note", group_id="note"),
            _row(
                sample_id="chord",
                task="chord",
                group_id="chord",
                label="C_major",
            ),
        ],
    )

    with pytest.raises(ValueError, match="mixes.*task/instrument"):
        evaluate_manifest(manifest, "test", tmp_path / "results")

    assert not (tmp_path / "results").exists()


def test_registered_chord_only_manifest_keeps_shared_contract(
    tmp_path: Path,
) -> None:
    _write_wav(tmp_path / "a4.wav", sample_rate=16000)
    manifest = tmp_path / "manifest.csv"
    _write_manifest(
        manifest,
        [_row(task="chord", label="C_major", sample_id="chord")],
    )
    registry = EvaluatorRegistry()
    registry.register("chord", "piano", lambda sample_rate: _ChordEvaluator())

    summary = evaluate_manifest(
        manifest,
        "test",
        tmp_path / "results",
        registry=registry,
    )

    assert summary["algorithm_identifier"] == "test-chord-v1"
    assert summary["evaluated_labels"] == ["C_major"]
    assert (
        summary["metrics_by_chord_quality"]["major"]["synthetic"]["note_accuracy"]
        == 1.0
    )
    with (tmp_path / "results" / "predictions.csv").open(
        encoding="utf-8", newline=""
    ) as handle:
        prediction = next(csv.DictReader(handle))
    assert prediction["expected_midi"] == ""
    assert prediction["error_stage"] == ""


def test_chord_quality_metrics_group_by_expected_not_predicted_label(
    tmp_path: Path,
) -> None:
    for name in ("major.wav", "minor.wav"):
        _write_wav(tmp_path / name, sample_rate=16000)
    manifest = tmp_path / "manifest.csv"
    _write_manifest(
        manifest,
        [
            _row(
                task="chord",
                label="C_major",
                sample_id="major",
                group_id="major",
                audio_path="major.wav",
            ),
            _row(
                task="chord",
                label="C_minor",
                sample_id="minor",
                group_id="minor",
                audio_path="minor.wav",
            ),
        ],
    )
    registry = EvaluatorRegistry()
    registry.register("chord", "piano", lambda sample_rate: _ChordEvaluator())

    summary = evaluate_manifest(
        manifest,
        "test",
        tmp_path / "quality-results",
        registry=registry,
    )

    quality = summary["metrics_by_chord_quality"]
    assert quality["major"]["synthetic"]["note_accuracy"] == 1.0
    assert quality["minor"]["synthetic"]["note_accuracy"] == 0.0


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
    assert summary["metrics_by_register"]["high"]["real"]["recognition_coverage"] == 0.0
    assert summary["metrics_by_chord_quality"] is None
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


def _seed_prior_results(output: Path) -> dict[str, bytes]:
    output.mkdir()
    prior = {name: f"prior-{name}".encode("utf-8") for name in GENERATED_RESULT_FILES}
    for name, content in prior.items():
        (output / name).write_bytes(content)
    (output / "keep.txt").write_text("caller-owned", encoding="utf-8")
    return prior


def _assert_prior_results(output: Path, prior: dict[str, bytes]) -> None:
    assert {
        name: (output / name).read_bytes() for name in GENERATED_RESULT_FILES
    } == prior
    assert (output / "keep.txt").read_text(encoding="utf-8") == "caller-owned"
    assert {path.name for path in output.iterdir()} == {
        *GENERATED_RESULT_FILES,
        "keep.txt",
    }


def _evaluation_fixture(tmp_path: Path) -> tuple[Path, Path]:
    _write_wav(tmp_path / "a4.wav", sample_rate=16000)
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, [_row()])
    output = tmp_path / "results"
    return manifest, output


def test_overwrite_serialization_failure_preserves_prior_complete_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest, output = _evaluation_fixture(tmp_path)
    prior = _seed_prior_results(output)

    def fail_serialization(*args: object, **kwargs: object) -> dict[str, bytes]:
        raise RuntimeError("injected serialization failure")

    monkeypatch.setattr(runner_module, "_serialize_artifacts", fail_serialization)

    with pytest.raises(RuntimeError, match="serialization failure"):
        evaluate_manifest(manifest, "test", output, overwrite=True)

    _assert_prior_results(output, prior)


def test_overwrite_temp_write_failure_preserves_prior_complete_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest, output = _evaluation_fixture(tmp_path)
    prior = _seed_prior_results(output)
    real_write = runner_module._write_temp_file
    call_count = 0

    def fail_second_write(path: Path, content: bytes) -> None:
        nonlocal call_count
        call_count += 1
        if call_count == 2:
            raise OSError("injected temp write failure")
        real_write(path, content)

    monkeypatch.setattr(runner_module, "_write_temp_file", fail_second_write)

    with pytest.raises(OSError, match="temp write failure"):
        evaluate_manifest(manifest, "test", output, overwrite=True)

    _assert_prior_results(output, prior)


def test_overwrite_failure_after_one_replacement_rolls_back_prior_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest, output = _evaluation_fixture(tmp_path)
    prior = _seed_prior_results(output)
    real_replace = runner_module._atomic_replace
    replacement_count = 0

    def fail_second_new_replacement(source: Path, destination: Path) -> None:
        nonlocal replacement_count
        if ".tmp-" in source.name:
            replacement_count += 1
            if replacement_count == 2:
                raise OSError("injected replace failure")
        real_replace(source, destination)

    monkeypatch.setattr(runner_module, "_atomic_replace", fail_second_new_replacement)

    with pytest.raises(OSError, match="replace failure"):
        evaluate_manifest(manifest, "test", output, overwrite=True)

    assert replacement_count == 2
    _assert_prior_results(output, prior)


@pytest.mark.parametrize(
    "interruption",
    [KeyboardInterrupt(), SystemExit(17)],
    ids=["keyboard-interrupt", "system-exit"],
)
def test_base_exception_after_real_replacement_rolls_back_attempted_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    interruption: BaseException,
) -> None:
    manifest, output = _evaluation_fixture(tmp_path)
    prior = _seed_prior_results(output)
    real_replace = runner_module._atomic_replace
    interrupted = False

    def replace_then_interrupt(source: Path, destination: Path) -> None:
        nonlocal interrupted
        real_replace(source, destination)
        if ".tmp-" in source.name and not interrupted:
            interrupted = True
            raise interruption

    monkeypatch.setattr(
        runner_module,
        "_atomic_replace",
        replace_then_interrupt,
    )

    with pytest.raises(type(interruption)):
        evaluate_manifest(manifest, "test", output, overwrite=True)

    assert interrupted
    _assert_prior_results(output, prior)


def test_rollback_restore_failure_preserves_recoverable_backup_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest, output = _evaluation_fixture(tmp_path)
    prior = _seed_prior_results(output)
    real_replace = runner_module._atomic_replace
    replacement_count = 0

    def fail_second_new_replacement(source: Path, destination: Path) -> None:
        nonlocal replacement_count
        if ".tmp-" in source.name:
            replacement_count += 1
            if replacement_count == 2:
                raise OSError("injected replace failure")
        real_replace(source, destination)

    def fail_restore(source: Path, destination: Path) -> None:
        raise OSError("injected restore failure")

    monkeypatch.setattr(runner_module, "_atomic_replace", fail_second_new_replacement)
    monkeypatch.setattr(runner_module, "_restore_backup", fail_restore)

    with pytest.raises(
        runner_module.ArtifactRollbackError,
        match="rollback was incomplete",
    ) as captured:
        evaluate_manifest(manifest, "test", output, overwrite=True)

    backups = list(output.glob(".predictions.csv.bak-*"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == prior["predictions.csv"]
    assert str(backups[0]) in str(captured.value)
    assert (output / "keep.txt").read_text(encoding="utf-8") == "caller-owned"


@pytest.mark.parametrize("overwrite", [False, True])
def test_concurrent_output_creation_fails_exclusive_claim_without_changes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    overwrite: bool,
) -> None:
    manifest, output = _evaluation_fixture(tmp_path)
    real_claim = runner_module._claim_output_directory
    prior: dict[str, bytes] = {}

    def create_at_claim_boundary(path: Path) -> None:
        output.mkdir()
        prior.update(
            {
                name: f"concurrent-{name}".encode("utf-8")
                for name in GENERATED_RESULT_FILES
            }
        )
        for name, content in prior.items():
            (output / name).write_bytes(content)
        (output / "keep.txt").write_text("caller-owned", encoding="utf-8")
        real_claim(path)

    monkeypatch.setattr(
        runner_module,
        "_claim_output_directory",
        create_at_claim_boundary,
    )

    with pytest.raises(FileExistsError, match="created after output planning"):
        evaluate_manifest(manifest, "test", output, overwrite=overwrite)

    _assert_prior_results(output, prior)


def test_unknown_evaluator_bug_aborts_without_replacing_prior_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest, output = _evaluation_fixture(tmp_path)
    prior = _seed_prior_results(output)
    monkeypatch.setattr(
        "app.evaluation.piano.PianoRecognizer",
        lambda sample_rate: _Recognizer(error=TypeError("framework bug")),
    )

    with pytest.raises(TypeError, match="framework bug"):
        evaluate_manifest(manifest, "test", output, overwrite=True)

    _assert_prior_results(output, prior)


def test_load_failure_timing_is_null_and_excluded_from_p95(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("bad.wav", "good.wav"):
        _write_wav(tmp_path / name, sample_rate=16000)
    manifest = tmp_path / "manifest.csv"
    _write_manifest(
        manifest,
        [
            _row(
                sample_id="bad",
                group_id="bad",
                audio_path="bad.wav",
            ),
            _row(
                sample_id="good",
                group_id="good",
                audio_path="good.wav",
            ),
        ],
    )
    original_load_audio = runner_module.load_audio

    def selective_load(row: object, *args: object, **kwargs: object) -> np.ndarray:
        if getattr(row, "sample_id") == "bad":
            raise AudioLoadError("injected audio failure")
        return original_load_audio(row, *args, **kwargs)

    monkeypatch.setattr(runner_module, "load_audio", selective_load)
    monkeypatch.setattr(
        "app.evaluation.piano.PianoRecognizer",
        lambda sample_rate: _Recognizer(_note(69)),
    )
    output = tmp_path / "results"

    summary = evaluate_manifest(manifest, "test", output)

    with (output / "predictions.csv").open(encoding="utf-8", newline="") as handle:
        predictions = {row["sample_id"]: row for row in csv.DictReader(handle)}
    assert predictions["bad"]["processing_time_ms"] == ""
    assert predictions["bad"]["error_stage"] == "audio_load"
    assert predictions["good"]["processing_time_ms"]
    assert summary["sample_counts"]["errors"] == 1
    assert summary["p95_processing_time_ms"] == pytest.approx(
        float(predictions["good"]["processing_time_ms"])
    )


def test_all_load_failures_produce_null_p95(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("one.wav", "two.wav"):
        _write_wav(tmp_path / name, sample_rate=16000)
    manifest = tmp_path / "manifest.csv"
    _write_manifest(
        manifest,
        [
            _row(sample_id="one", group_id="one", audio_path="one.wav"),
            _row(sample_id="two", group_id="two", audio_path="two.wav"),
        ],
    )
    monkeypatch.setattr(
        runner_module,
        "load_audio",
        lambda *args, **kwargs: (_ for _ in ()).throw(AudioLoadError("all failed")),
    )

    summary = evaluate_manifest(manifest, "test", tmp_path / "results")

    assert summary["sample_counts"]["errors"] == 2
    assert summary["p95_processing_time_ms"] is None
    assert (
        summary["metrics_by_source_kind"]["synthetic"]["p95_processing_time_ms"] is None
    )


def test_manifest_digest_uses_immutable_bytes_captured_before_prediction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest, output = _evaluation_fixture(tmp_path)
    expected_digest = hashlib.sha256(manifest.read_bytes()).hexdigest()

    class _MutatingRecognizer:
        def process(self, audio: np.ndarray) -> NoteInfo:
            manifest.write_text("mutated after loading", encoding="utf-8")
            return _note(69)

    monkeypatch.setattr(
        "app.evaluation.piano.PianoRecognizer",
        lambda sample_rate: _MutatingRecognizer(),
    )

    summary = evaluate_manifest(manifest, "test", output)

    assert manifest.read_text(encoding="utf-8") == "mutated after loading"
    assert summary["manifest_sha256"] == expected_digest


def test_selected_audio_identity_changes_with_bytes_and_checks_companion(
    tmp_path: Path,
) -> None:
    _write_wav(tmp_path / "a4.wav")
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, [_row()])
    snapshot = load_manifest_snapshot(manifest)
    identity = audio_set_identity(snapshot.path, list(snapshot.rows))
    (tmp_path / "manifest_summary.json").write_text(
        json.dumps(
            {
                "audio_sets": {
                    "test": {
                        "sha256": identity.sha256,
                        "file_count": identity.file_count,
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    assert (
        verified_audio_set_identity(snapshot.path, list(snapshot.rows), "test")
        == identity
    )
    (tmp_path / "a4.wav").write_bytes(b"changed")
    with pytest.raises(ManifestValidationError, match="audio bytes differ"):
        verified_audio_set_identity(snapshot.path, list(snapshot.rows), "test")


def test_raw_result_validator_rejects_stale_summary_and_confusion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest, output = _evaluation_fixture(tmp_path)
    monkeypatch.setattr(
        "app.evaluation.piano.PianoRecognizer",
        lambda sample_rate: _Recognizer(_note(69)),
    )
    monkeypatch.setattr(
        runner_module,
        "stage4_environment_identity",
        _locked_stage4_identity,
    )
    evaluate_manifest(manifest, "test", output)
    summary_path = output / "summary.json"
    confusion_path = output / "confusion_matrix.csv"
    original_summary = summary_path.read_text(encoding="utf-8")
    original_confusion = confusion_path.read_text(encoding="utf-8")

    load_validated_result(output)
    summary = json.loads(original_summary)
    summary["note_accuracy"] = 0.123
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    with pytest.raises(ValueError, match="summary.note_accuracy differs"):
        load_validated_result(output)

    summary_path.write_text(original_summary, encoding="utf-8")
    rows = list(csv.reader(original_confusion.splitlines()))
    rows[1][-1] = str(int(rows[1][-1]) + 1)
    confusion_path.write_text(
        "\n".join(",".join(row) for row in rows) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="confusion_matrix.csv content hash differs"):
        load_validated_result(output)


def test_required_stage4_environment_fails_before_writing_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_wav(tmp_path / "a4.wav", sample_rate=16000)
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, [_row()])
    output = tmp_path / "results"
    real_version = environment_module.metadata.version

    def mismatched_version(name: str) -> str:
        return "0.0-review-mismatch" if name == "librosa" else real_version(name)

    monkeypatch.setattr(environment_module.metadata, "version", mismatched_version)

    with pytest.raises(RuntimeError, match="differs from Stage 4 lock"):
        evaluate_manifest(
            manifest,
            "test",
            output,
            require_environment_lock=True,
        )
    assert not output.exists()


def test_required_stage4_environment_rejects_non_cpython(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        environment_module.platform,
        "python_implementation",
        lambda: "PyPy",
    )

    with pytest.raises(RuntimeError, match="expected CPython, got PyPy"):
        environment_module.require_stage4_environment()


def test_raw_result_validator_compares_environment_to_repository_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest, output = _evaluation_fixture(tmp_path)
    monkeypatch.setattr(
        "app.evaluation.piano.PianoRecognizer",
        lambda sample_rate: _Recognizer(_note(69)),
    )
    monkeypatch.setattr(
        runner_module,
        "stage4_environment_identity",
        _locked_stage4_identity,
    )
    evaluate_manifest(manifest, "test", output)
    summary_path = output / "summary.json"
    original = json.loads(summary_path.read_text(encoding="utf-8"))

    cases: list[tuple[str, str, object]] = [
        ("lock_sha256", "lock SHA differs", "0" * 64),
        ("python_implementation", "Python implementation differs", "PyPy"),
        ("python_version", "Python version differs", "3.12.2"),
        ("system", "system differs", "Linux"),
        ("pointer_bits", "pointer width differs", 32),
        ("package_count", "package count differs", 1),
    ]
    for field, message, replacement in cases:
        changed = json.loads(json.dumps(original))
        changed["environment"][field] = replacement
        summary_path.write_text(json.dumps(changed), encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            load_validated_result(output)

    changed = json.loads(json.dumps(original))
    changed["environment"]["installed_packages"]["librosa"] = "0.0-forged"
    summary_path.write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(ValueError, match="installed packages differ"):
        load_validated_result(output)

    changed = json.loads(json.dumps(original))
    changed["environment"]["installed_packages"].pop("librosa")
    summary_path.write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(ValueError, match="installed packages differ"):
        load_validated_result(output)


def test_runner_rejects_root_like_output_targets(tmp_path: Path) -> None:
    _write_wav(tmp_path / "a4.wav", sample_rate=16000)
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, [_row()])

    with pytest.raises(ValueError, match="non-root"):
        evaluate_manifest(manifest, "test", Path.cwd(), overwrite=True)


def test_cli_returns_nonzero_but_writes_results_for_recoverable_sample_error(
    tmp_path: Path,
) -> None:
    broken_audio = tmp_path / "broken.wav"
    broken_audio.write_bytes(b"not a wave file")
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, [_row(audio_path="broken.wav")])
    result = tmp_path / "results"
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

    assert completed.returncode == 1
    assert all((result / name).is_file() for name in GENERATED_RESULT_FILES)
    summary = json.loads((result / "summary.json").read_text(encoding="utf-8"))
    assert summary["sample_counts"]["errors"] == 1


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
    assert (
        summary["note_accuracy"]
        == summary["metrics_by_source_kind"]["synthetic"]["note_accuracy"]
    )
