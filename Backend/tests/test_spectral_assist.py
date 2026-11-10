"""Contract tests for the high-register spectral assist and piano gate."""

from __future__ import annotations

import numpy as np
import pytest

from app.pitch.pitch_detector import PitchDetector
from app.pitch.spectral_assist import high_register_f0
from app.piano.recognizer import PianoRecognizer
from app.realtime.tuner import RealTimeTuner


def _tone(frequency: float, sample_rate: int = 16000, size: int = 4096, amplitude: float = 0.5) -> np.ndarray:
    t = np.arange(size, dtype=np.float64) / sample_rate
    return (amplitude * np.sin(2 * np.pi * frequency * t)).astype(np.float32)


def _harmonic_tone(f0: float, ratios: tuple[float, ...], sample_rate: int = 16000, size: int = 4096) -> np.ndarray:
    t = np.arange(size, dtype=np.float64) / sample_rate
    signal = np.zeros(size, dtype=np.float64)
    for index, ratio in enumerate(ratios, start=1):
        signal += (0.5 / index) * np.sin(2 * np.pi * f0 * ratio * index * t)
    peak = np.abs(signal).max()
    return (signal / peak * 0.5).astype(np.float32)


def test_assist_fires_on_strong_high_tone() -> None:
    audio = _harmonic_tone(3000.0, (1.0, 2.0, 3.0))
    assisted = high_register_f0(audio, 16000, fmin=27.5, fmax=4400.0)
    assert assisted > 0.0
    assert abs(assisted - 3000.0) / 3000.0 < 0.02


def test_assist_declines_below_floor() -> None:
    audio = _harmonic_tone(440.0, (1.0, 2.0, 3.0))
    assert high_register_f0(audio, 16000, fmin=27.5, fmax=4400.0) == 0.0


def test_assist_declines_when_subharmonic_present() -> None:
    """A strong peak at P/2 explains the strongest peak as a harmonic."""
    t = np.arange(4096, dtype=np.float64) / 16000
    signal = 0.5 * np.sin(2 * np.pi * 3000.0 * t) + 0.4 * np.sin(2 * np.pi * 1500.0 * t)
    assert high_register_f0(signal.astype(np.float32), 16000, fmin=27.5, fmax=4400.0) == 0.0


def test_assist_declines_above_fmax() -> None:
    audio = _harmonic_tone(4200.0, (1.0,))
    assert high_register_f0(audio, 16000, fmin=27.5, fmax=4000.0) == 0.0


def test_assist_rejects_non_finite_and_short_input() -> None:
    assert high_register_f0(np.zeros(8, dtype=np.float32), 16000, fmin=27.5, fmax=4400.0) == 0.0
    noisy = np.full(4096, np.nan, dtype=np.float32)
    assert high_register_f0(noisy, 16000, fmin=27.5, fmax=4400.0) == 0.0


def test_detector_assist_defaults_off() -> None:
    detector = PitchDetector(sample_rate=16000)
    assert detector.high_register_assist is False


def test_detector_assist_corrects_high_tone() -> None:
    """YIN alone is unreliable near sr/4; the assist recovers the tone."""
    detector = PitchDetector(
        sample_rate=16000,
        fmin=27.5,
        fmax=4400.0,
        frame_length=4096,
        center=False,
        high_register_assist=True,
    )
    audio = _harmonic_tone(3000.0, (1.0, 2.0, 3.0))
    assert abs(detector.detect(audio) - 3000.0) < 60.0


def test_detector_rejects_invalid_assist_parameters() -> None:
    with pytest.raises(TypeError):
        PitchDetector(high_register_assist="yes")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        PitchDetector(high_register_floor_hz=0.0)
    with pytest.raises(ValueError):
        PitchDetector(subharmonic_guard_ratio=0.0)


def test_piano_recognizer_publishes_assist_and_gate_config() -> None:
    config = PianoRecognizer().analysis_config
    assert config["raw_rms_silence_threshold"] == 5e-4
    assert config["high_register_assist"] is True
    assert config["high_register_floor_hz"] == 1500.0
    assert config["subharmonic_guard_ratio"] == 0.30


def test_piano_recognizer_detects_pp_level_note_below_old_gate() -> None:
    """A note whose window RMS sits between the piano and guitar gates."""
    recognizer = PianoRecognizer()
    t = np.arange(4096, dtype=np.float64) / 16000
    note = (1e-3 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)
    rms = float(np.sqrt(np.mean(note.astype(np.float64) ** 2)))
    assert 5e-4 <= rms < 1e-3
    result = recognizer.process(note)
    assert result is not None
    assert result.note_name == "A4"


def test_piano_recognizer_still_rejects_digital_silence() -> None:
    assert PianoRecognizer().process(np.zeros(4096, dtype=np.float32)) is None


def test_guitar_tuner_defaults_unchanged() -> None:
    """The guitar path keeps the 1e-3 gate and no assist."""
    tuner = RealTimeTuner(sample_rate=16000)
    config = tuner.analysis_config
    assert config["raw_rms_silence_threshold"] == 1e-3
    assert config["high_register_assist"] is False

    t = np.arange(4096, dtype=np.float64) / 16000
    quiet = (1e-3 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)
    quiet_rms = float(np.sqrt(np.mean(quiet.astype(np.float64) ** 2)))
    assert 5e-4 <= quiet_rms < 1e-3
    assert tuner.get_note_info(quiet) is None


def test_assist_declines_lower_f0_with_strong_second_harmonic() -> None:
    """T1 guardrail: a 2000 Hz peak must not become f0 when 1000 Hz is real."""
    t = np.arange(4096, dtype=np.float64) / 16000
    signal = (
        0.35 * np.sin(2 * np.pi * 1000.0 * t)
        + 1.0 * np.sin(2 * np.pi * 2000.0 * t)
        + 0.30 * np.sin(2 * np.pi * 3000.0 * t)
        + 0.12 * np.sin(2 * np.pi * 4000.0 * t)
    )
    assert high_register_f0(signal.astype(np.float32), 16000, fmin=27.5, fmax=4400.0) == 0.0


def test_assist_declines_lower_f0_with_strong_third_harmonic() -> None:
    """T1 guardrail: the harmonic-sum prototype failed this case at 2700 Hz.

    Any future replacement of the binary guard must still decline here;
    accepting 2700 Hz would trade true low notes for a high-register gain.
    """
    t = np.arange(4096, dtype=np.float64) / 16000
    signal = (
        0.35 * np.sin(2 * np.pi * 900.0 * t)
        + 0.20 * np.sin(2 * np.pi * 1800.0 * t)
        + 1.0 * np.sin(2 * np.pi * 2700.0 * t)
    )
    assert high_register_f0(signal.astype(np.float32), 16000, fmin=27.5, fmax=4400.0) == 0.0


def test_assist_still_declines_isolated_subharmonic_resonance() -> None:
    """Known unresolved T1 gap, recorded as current behaviour (not a target).

    A real 3729 Hz f0 plus an isolated 1864 Hz resonance is declined by the
    binary guard.  The T1 prototype found no single-window rule that fixes
    this without breaking the two guardrails above; see
    docs/experiments/stage4/piano-subharmonic-guard-prototype/README.md.
    """
    t = np.arange(4096, dtype=np.float64) / 16000
    signal = (
        0.35 * np.sin(2 * np.pi * 1864.5 * t)
        + 1.0 * np.sin(2 * np.pi * 3729.0 * t)
        + 0.15 * np.sin(2 * np.pi * 7458.0 * t)
    )
    assert high_register_f0(signal.astype(np.float32), 16000, fmin=27.5, fmax=4400.0) == 0.0
