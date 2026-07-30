"""Unit tests for the stateful realtime tuning result stabilizer."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from app.realtime.stabilizer import ResultStabilizer, SignalState
from app.tuning.tuning_engine import TuningResult, TuningStatus


def _result(cents: float, string_index: int = 6) -> TuningResult:
    target_frequency = 82.41 if string_index == 6 else 110.0
    return TuningResult(
        frequency=target_frequency,
        target_note="E2" if string_index == 6 else "A2",
        target_frequency=target_frequency,
        cents_error=cents,
        status=TuningStatus.IN_TUNE,
        string_index=string_index,
    )


def _clock(values: list[float]) -> Iterator[float]:
    yield from values


def test_median_cents_becomes_stable_after_three_consistent_samples() -> None:
    stabilizer = ResultStabilizer()

    assert stabilizer.push(_result(1.0)).signal_state is SignalState.UNSTABLE
    assert stabilizer.push(_result(3.0)).signal_state is SignalState.UNSTABLE
    outcome = stabilizer.push(_result(2.0))

    assert outcome.signal_state is SignalState.STABLE
    assert outcome.result is not None
    assert outcome.result.cents_error == 2.0
    assert outcome.sample_count == 3


def test_alternating_strings_remains_unstable() -> None:
    stabilizer = ResultStabilizer()

    for item in [_result(0.0, 6), _result(0.0, 5), _result(0.0, 6), _result(0.0, 5)]:
        outcome = stabilizer.push(item)

    assert outcome.signal_state is SignalState.UNSTABLE
    assert outcome.sample_count == 2


def test_large_cents_spread_remains_unstable() -> None:
    stabilizer = ResultStabilizer()

    stabilizer.push(_result(-6.0))
    stabilizer.push(_result(0.0))
    outcome = stabilizer.push(_result(6.0))

    assert outcome.signal_state is SignalState.UNSTABLE
    assert outcome.stability == 0.0


def test_hysteresis_keeps_in_tune_until_exit_threshold() -> None:
    stabilizer = ResultStabilizer()
    for cents in (2.0, 2.0, 2.0):
        outcome = stabilizer.push(_result(cents))
    assert outcome.result is not None
    assert outcome.result.status is TuningStatus.IN_TUNE

    for cents in (6.0, 6.0, 6.0):
        outcome = stabilizer.push(_result(cents))
    assert outcome.signal_state is SignalState.STABLE
    assert outcome.result is not None
    assert outcome.result.status is TuningStatus.IN_TUNE

    for cents in (8.0, 8.0, 8.0):
        outcome = stabilizer.push(_result(cents))
    assert outcome.result is not None
    assert outcome.result.status is TuningStatus.SHARP


def test_silence_only_clears_display_after_three_samples() -> None:
    stabilizer = ResultStabilizer(silence_samples_to_clear=3)

    assert stabilizer.push(None).clear_display is False
    assert stabilizer.push(None).clear_display is False
    outcome = stabilizer.push(None)

    assert outcome.signal_state is SignalState.SILENCE
    assert outcome.clear_display is True


def test_gap_clears_history_before_next_signal() -> None:
    ticks = _clock([0.0, 0.1, 0.5])
    stabilizer = ResultStabilizer(clock=lambda: next(ticks))

    stabilizer.push(_result(1.0))
    stabilizer.push(_result(1.0))
    outcome = stabilizer.push(_result(1.0))

    assert outcome.signal_state is SignalState.UNSTABLE
    assert outcome.sample_count == 1


@pytest.mark.parametrize(
    "kwargs",
    [
        {"window_size": 0},
        {"window_size": 2, "min_stable_samples": 3},
        {"max_cents_spread": 0},
        {"enter_in_tune_cents": 8, "exit_in_tune_cents": 7},
    ],
)
def test_invalid_configuration_is_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        ResultStabilizer(**kwargs)  # type: ignore[arg-type]
