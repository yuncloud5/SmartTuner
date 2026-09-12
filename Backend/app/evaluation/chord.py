"""Evaluation adapter around the product major/minor chord recognizer."""

from __future__ import annotations

from time import perf_counter
from typing import Any

import numpy as np

from app.chord.models import CHORD_LABELS, parse_chord_label
from app.chord.recognizer import ChordRecognizer
from app.evaluation.errors import RecoverablePredictionError
from app.evaluation.protocol import Prediction


class ChordEvaluator:
    """Keep offline chord metrics on the same recognizer used by product APIs."""

    algorithm_identifier = "chord-major-minor-stft-template-v1"
    canonical_labels = CHORD_LABELS

    def __init__(
        self,
        sample_rate: int = 16000,
        recognizer: Any | None = None,
    ) -> None:
        self._recognizer = recognizer or ChordRecognizer(sample_rate=sample_rate)

    def predict(self, expected_label: str, audio: np.ndarray) -> Prediction:
        parse_chord_label(expected_label)
        started = perf_counter()
        try:
            result = self._recognizer.process(audio)
        except RecoverablePredictionError as error:
            elapsed = (perf_counter() - started) * 1000.0
            return Prediction(
                expected_label=expected_label,
                expected_midi=None,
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
        predicted_label = result.label or ""
        return Prediction(
            expected_label=expected_label,
            expected_midi=None,
            predicted_label=predicted_label,
            predicted_midi=None,
            recognized=result.recognized,
            correct=result.recognized and predicted_label == expected_label,
            cents_error=None,
            processing_time_ms=elapsed,
            error_reason="" if result.recognized else result.rejection_reason,
            error_stage="",
        )
