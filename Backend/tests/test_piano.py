"""Tests for piano A0-C8 recognition and realtime stabilization."""

from __future__ import annotations

import warnings

import numpy as np
import pytest

from app.music.note_converter import (
    NoteInfo,
    frequency_to_note,
    midi_to_frequency,
    midi_to_note_name,
)
from app.piano.recognizer import PianoRecognizer
from app.realtime.note_stabilizer import NoteStabilizer
from app.realtime.stabilizer import SignalState


def _sine(
    frequency: float,
    sample_rate: int = 16000,
    sample_count: int = 8192,
) -> np.ndarray:
    t = np.arange(sample_count, dtype=np.float64) / sample_rate
    return (0.8 * np.sin(2 * np.pi * frequency * t)).astype(np.float32)


def _short_tone(frequency: float, sample_rate: int = 16000) -> np.ndarray:
    """Place a 120 ms decaying note inside one 4096-sample analysis window."""
    total_samples = 4096
    active_samples = round(0.12 * sample_rate)
    t = np.arange(active_samples, dtype=np.float64) / sample_rate
    envelope = np.exp(-3.0 * np.arange(active_samples) / active_samples)
    signal = 0.8 * envelope * np.sin(2 * np.pi * frequency * t)
    audio = np.zeros(total_samples, dtype=np.float32)
    audio[:active_samples] = signal.astype(np.float32)
    return audio


def _harmonic_tone(frequency: float, sample_rate: int = 16000) -> np.ndarray:
    """Approximate a single piano note with strong second/third harmonics."""
    t = np.arange(8192, dtype=np.float64) / sample_rate
    signal = (
        0.55 * np.sin(2 * np.pi * frequency * t)
        + 0.30 * np.sin(2 * np.pi * 2 * frequency * t)
        + 0.15 * np.sin(2 * np.pi * 3 * frequency * t)
    )
    return (0.8 * signal / np.max(np.abs(signal))).astype(np.float32)


@pytest.mark.parametrize("midi", [21, 69, 108])
def test_recognizer_supports_piano_range_boundaries(midi: int) -> None:
    result = PianoRecognizer().process(_sine(midi_to_frequency(midi)))

    assert result is not None
    assert result.midi_note == midi
    assert result.note_name == midi_to_note_name(midi)


def test_recognizer_rejects_silence() -> None:
    assert PianoRecognizer().process(np.zeros(4096, dtype=np.float32)) is None


@pytest.mark.parametrize(
    ("sample_rate", "expected_window"),
    [(16000, 4096), (44100, 11264), (48000, 12288), (96000, 24576)],
)
def test_recognizer_uses_seven_cycle_window(
    sample_rate: int,
    expected_window: int,
) -> None:
    """常见采样率应映射到约七个 A0 周期并对齐 1024 点。"""
    recognizer = PianoRecognizer(sample_rate=sample_rate)

    assert recognizer.analysis_window_size == expected_window


def test_recognizer_rejects_sample_rate_that_cannot_represent_c8() -> None:
    """宣称 A0-C8 的识别器必须让 Nyquist 安全上限实际覆盖 C8。"""
    with pytest.raises(ValueError, match="A0-C8"):
        PianoRecognizer(sample_rate=8000)


def test_recognizer_detects_a0_within_ten_cents_at_48khz() -> None:
    """真实浏览器常见的 48 kHz 不得再把 A0 稳定误判成 A#0。"""
    recognizer = PianoRecognizer(sample_rate=48000)
    audio = _sine(
        midi_to_frequency(21),
        sample_rate=48000,
        sample_count=recognizer.analysis_window_size,
    )

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = recognizer.process(audio)

    assert result is not None
    assert result.note_name == "A0"
    assert result.midi_note == 21
    assert abs(result.cents_error) <= 10.0
    assert not any("less than two periods" in str(item.message) for item in caught)


@pytest.mark.parametrize("sample_rate", [16000, 44100, 48000, 96000])
@pytest.mark.parametrize("midi", [21, 69, 108])
def test_recognizer_common_sample_rates_keep_piano_boundaries_accurate(
    sample_rate: int,
    midi: int,
) -> None:
    """采样率感知窗口不能以修复 A0 为代价破坏 A4 或 C8。"""
    recognizer = PianoRecognizer(sample_rate=sample_rate)
    audio = _sine(
        midi_to_frequency(midi),
        sample_rate=sample_rate,
        sample_count=recognizer.analysis_window_size,
    )

    result = recognizer.process(audio)

    assert result is not None
    assert result.midi_note == midi
    assert abs(result.cents_error) <= 10.0


def test_recognizer_detects_a_short_decaying_note() -> None:
    midi = 69

    result = PianoRecognizer().process(_short_tone(midi_to_frequency(midi)))

    assert result is not None
    assert result.midi_note == midi


def test_recognizer_uses_the_fundamental_of_a_harmonic_rich_note() -> None:
    midi = 57

    result = PianoRecognizer().process(_harmonic_tone(midi_to_frequency(midi)))

    assert result is not None
    assert result.midi_note == midi


def test_piano_keeps_hard_semitone_boundary_without_global_bias() -> None:
    """T2 falsification guard: frequency -> MIDI stays a nearest-key decision.

    ``docs/experiments/stage4/piano-boundary-decision-prototype/README.md``:
    a shifted cents likelihood / global bias is not a distinct robust decision,
    and every bias that helped development data broke real C8 coverage.
    """
    a4 = midi_to_frequency(69)
    for cents, expected_midi in ((-51, 68), (-49, 69), (0, 69), (49, 69), (51, 70)):
        frequency = a4 * 2 ** (cents / 1200.0)

        assert frequency_to_note(frequency).midi_note == expected_midi


def test_recognizer_keeps_sharp_c8_inside_declared_range() -> None:
    """T2 falsification guard: a +43 cent C8 must not become an out-of-range reject.

    The development diagnostic set contains correct high-register tones up to
    +43.09 cents; a global correction would map C8 to MIDI 109 and reject it.
    """
    frequency = midi_to_frequency(108) * 2 ** (43.0 / 1200.0)

    result = PianoRecognizer().process(_sine(frequency))

    assert result is not None
    assert result.midi_note == 108
    assert result.cents_error > 40.0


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
