"""Per-connection temporal stabilization for realtime chord results.

The spectral classifier deliberately remains stateless: it explains what one
analysis window resembles.  This module owns the separate product question of
when several windows are consistent enough to update the visible chord.  The
separation keeps classifier tuning reproducible and makes realtime flicker
diagnosable without hiding it inside DSP code.
"""

from __future__ import annotations

import time
from collections import Counter, deque
from dataclasses import dataclass
from statistics import median
from typing import Callable, Deque

from app.chord.models import ChordResult, rejected_chord_result
from app.realtime.stabilizer import SignalState


@dataclass(frozen=True)
class ChordStabilizationOutcome:
    """One raw-or-smoothed chord result plus its temporal display decision."""

    signal_state: SignalState
    result: ChordResult
    stability: float
    sample_count: int
    clear_display: bool = False


class ChordStabilizer:
    """Turn independent chord windows into explainable stable UI updates.

    A five-window vote rejects single-frame label jumps.  The current window
    must agree with the dominant label before a stable result is emitted, which
    gives label changes hysteresis: an old label is retained by the frontend
    until the new label wins enough fresh votes.  All rejected windows advance
    one shared clear counter, while only real silence is described as silence.

    Instances contain history and therefore must never be shared by WebSocket
    connections.
    """

    def __init__(
        self,
        window_size: int = 5,
        min_stable_samples: int = 3,
        min_confidence: float = 0.55,
        max_gap_seconds: float = 0.5,
        silence_samples_to_clear: int = 3,
        rejection_samples_to_clear: int = 3,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if window_size < 1:
            raise ValueError("window_size 必须至少为 1")
        if not 1 <= min_stable_samples <= window_size:
            raise ValueError("min_stable_samples 必须在 1 到 window_size 之间")
        if not 0 < min_confidence <= 1:
            raise ValueError("min_confidence 必须在 (0, 1] 之间")
        if max_gap_seconds <= 0:
            raise ValueError("max_gap_seconds 必须大于 0")
        if silence_samples_to_clear < 1:
            raise ValueError("silence_samples_to_clear 必须至少为 1")
        if rejection_samples_to_clear < 1:
            raise ValueError("rejection_samples_to_clear 必须至少为 1")

        # None is an intentional negative vote.  Keeping rejected windows in
        # the deque prevents old positive votes from becoming stable again
        # immediately after a dropout.
        self._history: Deque[ChordResult | None] = deque(maxlen=window_size)
        self._min_stable_samples = min_stable_samples
        self._min_confidence = min_confidence
        self._max_gap_seconds = max_gap_seconds
        self._silence_samples_to_clear = silence_samples_to_clear
        self._rejection_samples_to_clear = rejection_samples_to_clear
        self._clock = clock
        self._last_observation_at: float | None = None
        self._unrecognized_samples = 0

    def push(self, raw_result: ChordResult) -> ChordStabilizationOutcome:
        """Accept one classifier result and return its temporal UI state."""
        now = self._clock()
        if (
            self._last_observation_at is not None
            and now - self._last_observation_at > self._max_gap_seconds
        ):
            self._clear_history()
        self._last_observation_at = now

        result = self._apply_confidence_gate(raw_result)
        if not result.recognized:
            return self._push_rejection(result)

        self._unrecognized_samples = 0
        self._history.append(result)

        dominant_label = self._dominant_label()
        candidates = [
            item
            for item in self._history
            if item is not None and item.label == dominant_label
        ]
        sample_count = len(candidates)
        stability = self._stability_score(sample_count)

        # Requiring the latest window to match the winner is the switching
        # hysteresis.  During transition, callers still receive the raw latest
        # result for diagnostics while the frontend keeps its last stable label.
        if (
            sample_count < self._min_stable_samples
            or result.label != dominant_label
        ):
            return ChordStabilizationOutcome(
                signal_state=SignalState.UNSTABLE,
                result=result,
                stability=stability,
                sample_count=sample_count,
            )

        return ChordStabilizationOutcome(
            signal_state=SignalState.STABLE,
            result=self._smoothed_result(candidates),
            stability=stability,
            sample_count=sample_count,
        )

    def reset(self) -> None:
        """Forget all connection-local history after disconnect or stop."""
        self._clear_history()
        self._last_observation_at = None

    def _apply_confidence_gate(self, result: ChordResult) -> ChordResult:
        if result.recognized and result.confidence < self._min_confidence:
            return rejected_chord_result(
                "low_confidence",
                confidence=result.confidence,
                similarity=result.similarity,
                margin=result.margin,
                chord_tone_ratio=result.chord_tone_ratio,
                candidates=result.candidates,
            )
        return result

    def _push_rejection(self, result: ChordResult) -> ChordStabilizationOutcome:
        self._history.append(None)
        self._unrecognized_samples += 1
        is_silence = result.rejection_reason == "silence"
        if is_silence:
            clear_display = (
                self._unrecognized_samples >= self._silence_samples_to_clear
            )
            signal_state = SignalState.SILENCE
        else:
            clear_display = (
                self._unrecognized_samples >= self._rejection_samples_to_clear
            )
            signal_state = SignalState.UNSTABLE

        dominant_label = self._dominant_label()
        sample_count = sum(
            item is not None and item.label == dominant_label for item in self._history
        )
        stability = self._stability_score(sample_count)
        if clear_display:
            # Clear votes as well as the visible label.  Otherwise a single
            # returning window could reuse stale pre-dropout votes.
            self._clear_history()

        return ChordStabilizationOutcome(
            signal_state=signal_state,
            result=result,
            stability=stability,
            sample_count=sample_count,
            clear_display=clear_display,
        )

    def _dominant_label(self) -> str | None:
        labels = [item.label for item in self._history if item is not None]
        if not labels:
            return None
        counts = Counter(labels)
        highest_count = max(counts.values())
        # A tied vote follows the newest observation, reducing one-window lag
        # without weakening the three-window stable threshold.
        for item in reversed(self._history):
            if item is not None and counts[item.label] == highest_count:
                return item.label
        raise RuntimeError("稳定器和弦历史不一致")

    def _stability_score(self, sample_count: int) -> float:
        if not self._history or sample_count == 0:
            return 0.0
        consistency = sample_count / len(self._history)
        threshold_progress = min(1.0, sample_count / self._min_stable_samples)
        return round(consistency * threshold_progress, 2)

    @staticmethod
    def _smoothed_result(candidates: list[ChordResult]) -> ChordResult:
        """Median-filter scores while keeping the newest explanation ranking."""
        reference = candidates[-1]
        return ChordResult(
            recognized=True,
            label=reference.label,
            root=reference.root,
            quality=reference.quality,
            confidence=float(median(item.confidence for item in candidates)),
            similarity=float(median(item.similarity for item in candidates)),
            margin=float(median(item.margin for item in candidates)),
            chord_tone_ratio=float(
                median(item.chord_tone_ratio for item in candidates)
            ),
            candidates=reference.candidates,
            rejection_reason="",
        )

    def _clear_history(self) -> None:
        self._history.clear()
        self._unrecognized_samples = 0
