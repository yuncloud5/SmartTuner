"""Tests for piano A0-C8 recognition and realtime stabilization."""

from __future__ import annotations

import numpy as np
import pytest

from app.music.note_converter import NoteInfo, midi_to_frequency, midi_to_note_name
from app.piano.recognizer import PianoRecognizer
from app.realtime.note_stabilizer import NoteStabilizer
from app.realtime.stabilizer import SignalState


def _sine(frequency: float, sample_rate: int = 16000) -> np.ndarray:
    t = np.arange(8192, dtype=np.float64) / sample_rate
    return (0.8 * np.sin(2 * np.pi * frequency * t)).astype(np.float32)


@pytest.mark.parametrize("midi", [21, 69, 108])
def test_recognizer_supports_piano_range_boundaries(midi: int) -> None:
    result = PianoRecognizer().process(_sine(midi_to_frequency(midi)))

    assert result is not None
    assert result.midi_note == midi
    assert result.note_name == midi_to_note_name(midi)


def test_recognizer_rejects_silence() -> None:
    assert PianoRecognizer().process(np.zeros(4096, dtype=np.float32)) is None


def _note(midi: int, cents: float) -> NoteInfo:
    target = midi_to_frequency(midi)
    frequency = target * 2 ** (cents / 1200.0)
    return NoteInfo(
        midi_note=midi,
        note_name=midi_to_note_name(midi),
        octave=midi // 12 - 1,
        frequency=frequency,
        target_frequency=target,
        cents_error=cents,
    )


def test_note_stabilizer_uses_median_for_same_piano_key() -> None:
    stabilizer = NoteStabilizer()
    stabilizer.push(_note(60, 1.0))
    stabilizer.push(_note(60, 3.0))
    outcome = stabilizer.push(_note(60, 2.0))

    assert outcome.signal_state is SignalState.STABLE
    assert outcome.result is not None
    assert outcome.result.midi_note == 60
    assert outcome.result.cents_error == 2.0


def test_note_stabilizer_rejects_rapid_key_switching() -> None:
    stabilizer = NoteStabilizer()
    for midi in [60, 61, 60, 61]:
        outcome = stabilizer.push(_note(midi, 0.0))

    assert outcome.signal_state is SignalState.UNSTABLE


def test_note_stabilizer_debounces_silence_before_clear() -> None:
    stabilizer = NoteStabilizer()
    assert stabilizer.push(None).clear_display is False
    assert stabilizer.push(None).clear_display is False
    assert stabilizer.push(None).clear_display is True
