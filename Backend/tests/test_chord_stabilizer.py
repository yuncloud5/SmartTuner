"""Unit tests for temporal chord voting and display-clear semantics."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from app.chord.models import (
    ChordCandidate,
    ChordQuality,
    ChordResult,
    rejected_chord_result,
)
from app.realtime.chord_stabilizer import ChordStabilizer
from app.realtime.stabilizer import SignalState


def _recognized(
    root: str = "C",
    quality: ChordQuality = ChordQuality.MAJOR,
    *,
    confidence: float = 0.8,
    similarity: float = 0.9,
    margin: float = 0.3,
    chord_tone_ratio: float = 0.92,
) -> ChordResult:
    label = f"{root}_{quality.value}"
    candidate = ChordCandidate(
        label=label,
        root=root,
        quality=quality,
        similarity=similarity,
        chord_tone_ratio=chord_tone_ratio,
    )
    return ChordResult(
        recognized=True,
        label=label,
        root=root,
        quality=quality,
        confidence=confidence,
        similarity=similarity,
        margin=margin,
        chord_tone_ratio=chord_tone_ratio,
        candidates=(candidate,),
        rejection_reason="",
    )


def _clock(values: list[float]) -> Iterator[float]:
    yield from values


def test_three_matching_windows_become_a_median_smoothed_stable_chord() -> None:
    stabilizer = ChordStabilizer()

    assert stabilizer.push(_recognized(confidence=0.70)).signal_state is SignalState.UNSTABLE
    assert stabilizer.push(_recognized(confidence=0.90)).signal_state is SignalState.UNSTABLE
    outcome = stabilizer.push(_recognized(confidence=0.80))

    assert outcome.signal_state is SignalState.STABLE
    assert outcome.result.recognized is True
    assert outcome.result.label == "C_major"
    assert outcome.result.confidence == pytest.approx(0.80)
    assert outcome.sample_count == 3
    assert outcome.stability == 1.0


def test_alternating_labels_do_not_reach_the_vote_threshold() -> None:
    stabilizer = ChordStabilizer()

    for item in (
        _recognized("C"),
        _recognized("G"),
        _recognized("C"),
        _recognized("G"),
    ):
        outcome = stabilizer.push(item)

    assert outcome.signal_state is SignalState.UNSTABLE
    assert outcome.result.label == "G_major"
    assert outcome.sample_count == 2


def test_switch_hysteresis_requires_three_windows_for_the_new_label() -> None:
    stabilizer = ChordStabilizer()
    for _ in range(3):
        outcome = stabilizer.push(_recognized("C"))
    assert outcome.signal_state is SignalState.STABLE

    assert stabilizer.push(_recognized("G")).signal_state is SignalState.UNSTABLE
    assert stabilizer.push(_recognized("G")).signal_state is SignalState.UNSTABLE
    outcome = stabilizer.push(_recognized("G"))

    assert outcome.signal_state is SignalState.STABLE
    assert outcome.result.label == "G_major"
    assert outcome.sample_count == 3


def test_low_confidence_windows_never_contribute_a_recognized_vote() -> None:
    stabilizer = ChordStabilizer(min_confidence=0.55)

    for _ in range(3):
        outcome = stabilizer.push(_recognized(confidence=0.54))

    assert outcome.signal_state is SignalState.UNSTABLE
    assert outcome.result.recognized is False
    assert outcome.result.rejection_reason == "low_confidence"
    assert outcome.sample_count == 0
    assert outcome.clear_display is True


def test_short_silence_preserves_display_and_sustained_silence_resets_votes() -> None:
    stabilizer = ChordStabilizer(silence_samples_to_clear=3)
    for _ in range(3):
        stabilizer.push(_recognized())

    assert stabilizer.push(rejected_chord_result("silence")).clear_display is False
    assert stabilizer.push(rejected_chord_result("silence")).clear_display is False
    outcome = stabilizer.push(rejected_chord_result("silence"))

    assert outcome.signal_state is SignalState.SILENCE
    assert outcome.clear_display is True
    restarted = stabilizer.push(_recognized())
    assert restarted.signal_state is SignalState.UNSTABLE
    assert restarted.sample_count == 1


def test_repeated_ambiguous_windows_clear_a_stale_chord_without_claiming_silence() -> None:
    stabilizer = ChordStabilizer(rejection_samples_to_clear=3)
    for _ in range(3):
        stabilizer.push(_recognized())

    rejection = rejected_chord_result("ambiguous")
    assert stabilizer.push(rejection).clear_display is False
    assert stabilizer.push(rejection).clear_display is False
    outcome = stabilizer.push(rejection)

    assert outcome.signal_state is SignalState.UNSTABLE
    assert outcome.clear_display is True
    assert outcome.result.rejection_reason == "ambiguous"


def test_alternating_silence_and_rejection_still_clear_a_stale_chord() -> None:
    stabilizer = ChordStabilizer(
        silence_samples_to_clear=3,
        rejection_samples_to_clear=3,
    )
    for _ in range(3):
        stabilizer.push(_recognized())

    assert stabilizer.push(rejected_chord_result("silence")).clear_display is False
    assert stabilizer.push(rejected_chord_result("ambiguous")).clear_display is False
    outcome = stabilizer.push(rejected_chord_result("silence"))

    assert outcome.signal_state is SignalState.SILENCE
    assert outcome.clear_display is True


def test_long_processing_gap_discards_old_votes() -> None:
    ticks = _clock([0.0, 0.1, 0.7])
    stabilizer = ChordStabilizer(clock=lambda: next(ticks), max_gap_seconds=0.5)

    stabilizer.push(_recognized())
    stabilizer.push(_recognized())
    outcome = stabilizer.push(_recognized())

    assert outcome.signal_state is SignalState.UNSTABLE
    assert outcome.sample_count == 1


@pytest.mark.parametrize(
    "kwargs",
    [
        {"window_size": 0},
        {"window_size": 2, "min_stable_samples": 3},
        {"min_confidence": 0},
        {"min_confidence": 1.1},
        {"max_gap_seconds": 0},
        {"silence_samples_to_clear": 0},
        {"rejection_samples_to_clear": 0},
    ],
)
def test_invalid_configuration_is_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        ChordStabilizer(**kwargs)  # type: ignore[arg-type]
