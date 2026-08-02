"""Piano single-note adapter around the product recognizer."""

from __future__ import annotations

from time import perf_counter
from typing import Any

import numpy as np

from app.evaluation.errors import RecoverablePredictionError
from app.evaluation.protocol import Prediction
from app.music.note_converter import midi_to_note_name, note_name_to_midi
from app.piano.recognizer import PianoRecognizer


class PianoEvaluator:
    """Adapt ``PianoRecognizer`` without duplicating its YIN or note mapping."""

    algorithm_identifier = "piano-single-note-product-yin-v1"
    canonical_labels = tuple(midi_to_note_name(midi) for midi in range(21, 109))

    def __init__(self, sample_rate: int = 16000, recognizer: Any | None = None) -> None:
        self._recognizer = (
            recognizer
            if recognizer is not None
            else PianoRecognizer(sample_rate=sample_rate)
        )

    @property
    def evaluation_config(self) -> dict[str, object]:
        """Publish product parameters alongside every reproducible run."""
        config = getattr(self._recognizer, "analysis_config", None)
        if isinstance(config, dict):
            return dict(config)
        return {"recognizer": type(self._recognizer).__name__}

    def predict(self, expected_label: str, audio: np.ndarray) -> Prediction:
        expected_midi = note_name_to_midi(expected_label)
        started = perf_counter()
        try:
            result = self._recognizer.process(audio)
        except RecoverablePredictionError as error:
            elapsed = (perf_counter() - started) * 1000.0
            return Prediction(
                expected_label=expected_label,
                expected_midi=expected_midi,
                predicted_label="",
                predicted_midi=None,
                recognized=False,
                correct=False,
                cents_error=None,
                processing_time_ms=elapsed,
                error_reason=f"{type(error).__name__}: {error}",
                error_stage=error.stage,
            )
        elapsed = (perf_counter() - started) * 1000.0
        if result is None:
            return Prediction(
                expected_label=expected_label,
                expected_midi=expected_midi,
                predicted_label="",
                predicted_midi=None,
                recognized=False,
                correct=False,
                cents_error=None,
                processing_time_ms=elapsed,
                error_reason="unrecognized",
                error_stage="",
            )
        return Prediction(
            expected_label=expected_label,
            expected_midi=expected_midi,
            predicted_label=result.note_name,
            predicted_midi=result.midi_note,
            recognized=True,
            correct=result.midi_note == expected_midi,
            cents_error=float(result.cents_error),
            processing_time_ms=elapsed,
            error_reason="",
            error_stage="",
        )
