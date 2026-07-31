"""Instrument-neutral temporal stabilizer for nearest-note observations."""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass
from statistics import median
from typing import Deque, Optional

from app.music.note_converter import NoteInfo, calculate_cents_error
from app.realtime.stabilizer import SignalState


@dataclass(frozen=True)
class NoteStabilizationOutcome:
    signal_state: SignalState
    result: Optional[NoteInfo]
    stability: float
    sample_count: int
    clear_display: bool = False


class NoteStabilizer:
    """Stabilize monophonic note observations by MIDI key and cents spread."""

    def __init__(
        self,
        window_size: int = 5,
        min_stable_samples: int = 3,
        max_cents_spread: float = 12.0,
        silence_samples_to_clear: int = 3,
    ) -> None:
        if not 1 <= min_stable_samples <= window_size:
            raise ValueError("min_stable_samples 必须在 1 到 window_size 之间")
        if max_cents_spread <= 0 or silence_samples_to_clear < 1:
            raise ValueError("稳定器参数无效")
        self._history: Deque[NoteInfo] = deque(maxlen=window_size)
        self._min_stable_samples = min_stable_samples
        self._max_cents_spread = max_cents_spread
        self._silence_samples_to_clear = silence_samples_to_clear
        self._silence_samples = 0

    def push(self, result: Optional[NoteInfo]) -> NoteStabilizationOutcome:
        if result is None:
            self._silence_samples += 1
            clear_display = self._silence_samples >= self._silence_samples_to_clear
            if clear_display:
                self._history.clear()
                self._silence_samples = 0
            return NoteStabilizationOutcome(
                SignalState.SILENCE, None, 0.0, 0, clear_display
            )

        self._silence_samples = 0
        self._history.append(result)
        dominant_midi = self._dominant_midi()
        candidates = [item for item in self._history if item.midi_note == dominant_midi]
        cents = [item.cents_error for item in candidates]
        spread = max(cents) - min(cents)
        consistency = len(candidates) / len(self._history)
        stability = round(
            consistency * max(0.0, 1.0 - spread / self._max_cents_spread), 2
        )
        if len(candidates) < self._min_stable_samples or spread > self._max_cents_spread:
            return NoteStabilizationOutcome(
                SignalState.UNSTABLE, result, stability, len(candidates)
            )

        reference = candidates[-1]
        smoothed_cents = float(median(cents))
        frequency = reference.target_frequency * 2 ** (smoothed_cents / 1200.0)
        return NoteStabilizationOutcome(
            SignalState.STABLE,
            NoteInfo(
                midi_note=reference.midi_note,
                note_name=reference.note_name,
                octave=reference.octave,
                frequency=frequency,
                target_frequency=reference.target_frequency,
                cents_error=calculate_cents_error(frequency, reference.target_frequency),
            ),
            stability,
            len(candidates),
        )

    def _dominant_midi(self) -> int:
        counts = Counter(item.midi_note for item in self._history)
        highest_count = max(counts.values())
        for item in reversed(self._history):
            if counts[item.midi_note] == highest_count:
                return item.midi_note
        raise RuntimeError("稳定器历史不能为空")
