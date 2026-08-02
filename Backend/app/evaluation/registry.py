"""Evaluator registry that leaves Stage 2 task additions isolated."""

from __future__ import annotations

from collections.abc import Callable

from app.evaluation.chord import ChordEvaluator
from app.evaluation.piano import PianoEvaluator
from app.evaluation.protocol import Evaluator


class UnsupportedEvaluatorError(ValueError):
    """Raised when no evaluator is registered for a manifest task/instrument."""


EvaluatorFactory = Callable[[int], Evaluator]


class EvaluatorRegistry:
    def __init__(self) -> None:
        self._factories: dict[tuple[str, str], EvaluatorFactory] = {
            ("single_note", "piano"): lambda sample_rate: PianoEvaluator(
                sample_rate=sample_rate
            ),
            ("chord", "piano"): lambda sample_rate: ChordEvaluator(
                sample_rate=sample_rate
            ),
            ("chord", "guitar"): lambda sample_rate: ChordEvaluator(
                sample_rate=sample_rate
            ),
        }

    def register(
        self, task: str, instrument: str, factory: EvaluatorFactory
    ) -> None:
        self._factories[(task, instrument)] = factory

    def create(
        self, task: str, instrument: str, sample_rate: int
    ) -> Evaluator:
        try:
            factory = self._factories[(task, instrument)]
        except KeyError as error:
            raise UnsupportedEvaluatorError(
                f"unsupported evaluator task/instrument: {task}/{instrument}"
            ) from error
        return factory(sample_rate)
