"""Recognition orchestration for piano's 88-key single-note range."""

from __future__ import annotations

from typing import Optional

import numpy as np

from app.music.note_converter import NoteInfo, midi_to_frequency
from app.realtime.tuner import RealTimeTuner

PIANO_LOWEST_MIDI = 21
PIANO_HIGHEST_MIDI = 108
PIANO_LOWEST_FREQUENCY = midi_to_frequency(PIANO_LOWEST_MIDI)
PIANO_HIGHEST_FREQUENCY = midi_to_frequency(PIANO_HIGHEST_MIDI)
# Keep a small detector margin above C8; YIN's quantized f0 may otherwise land
# just above the exact C8 frequency and be rejected before MIDI mapping.
PIANO_DETECTOR_FMAX = 4400.0


class PianoRecognizer:
    """Detect one piano note from A0 through C8.

    It deliberately delegates preprocessing and YIN detection to
    :class:`RealTimeTuner`, but does not create a guitar target-string match.
    """

    def __init__(self, sample_rate: int = 16000) -> None:
        detector_fmax = min(PIANO_DETECTOR_FMAX, sample_rate * 0.49)
        if detector_fmax <= PIANO_LOWEST_FREQUENCY:
            raise ValueError("采样率过低，无法覆盖钢琴 A0-C8 音域")
        self._tuner = RealTimeTuner(
            sample_rate=sample_rate,
            fmin=PIANO_LOWEST_FREQUENCY,
            fmax=detector_fmax,
        )

    @property
    def sample_rate(self) -> int:
        return self._tuner.sample_rate

    def process(self, audio: np.ndarray) -> Optional[NoteInfo]:
        """Return the nearest in-range piano key or ``None`` for no signal."""
        note_info = self._tuner.get_note_info(audio)
        if note_info is None:
            return None
        if not PIANO_LOWEST_MIDI <= note_info.midi_note <= PIANO_HIGHEST_MIDI:
            return None
        return note_info
