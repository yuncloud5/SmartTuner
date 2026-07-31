"""Stable evaluator protocol and task-neutral prediction shape."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass(frozen=True)
class Prediction:
    expected_label: str
    expected_midi: int | None
    predicted_label: str
    predicted_midi: int | None
    recognized: bool
    correct: bool
    cents_error: float | None
    processing_time_ms: float | None
    error_reason: str
    error_stage: str


class Evaluator(Protocol):
    algorithm_identifier: str
    canonical_labels: tuple[str, ...]

    def predict(self, expected_label: str, audio: np.ndarray) -> Prediction:
        """Return one task-neutral prediction."""
