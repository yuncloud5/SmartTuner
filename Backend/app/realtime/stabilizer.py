"""Temporal stabilization for per-connection realtime tuner results."""

from __future__ import annotations

import math
import time
from collections import Counter, deque
from dataclasses import dataclass
from enum import Enum
from statistics import median
from typing import Callable, Deque, Optional

from app.tuning.tuning_engine import TuningResult, TuningStatus


class SignalState(str, Enum):
    """The quality of a realtime tuning update."""

    STABLE = "stable"
    UNSTABLE = "unstable"
    SILENCE = "silence"


@dataclass(frozen=True)
class StabilizationOutcome:
    """A stabilized update ready for transport over the realtime protocol."""

    signal_state: SignalState
    result: Optional[TuningResult]
    stability: float
    sample_count: int
    clear_display: bool = False


class ResultStabilizer:
    """Filter transient pitch detections without changing pitch detection itself.

    The stabilizer is intentionally stateful and must be created per WebSocket
    connection.  It waits for a short run of same-string results, uses the
    median cents error to resist outliers, and applies hysteresis around the
    in-tune boundary.
    """

    def __init__(
        self,
        window_size: int = 5,
        min_stable_samples: int = 3,
        max_cents_spread: float = 8.0,
        enter_in_tune_cents: float = 4.0,
        exit_in_tune_cents: float = 7.0,
        max_gap_seconds: float = 0.25,
        silence_samples_to_clear: int = 3,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if window_size < 1:
            raise ValueError("window_size 必须至少为 1")
        if not 1 <= min_stable_samples <= window_size:
            raise ValueError("min_stable_samples 必须在 1 到 window_size 之间")
        if max_cents_spread <= 0:
            raise ValueError("max_cents_spread 必须大于 0")
        if not 0 < enter_in_tune_cents <= exit_in_tune_cents:
            raise ValueError("准确状态阈值必须满足 0 < enter <= exit")
        if max_gap_seconds <= 0:
            raise ValueError("max_gap_seconds 必须大于 0")
        if silence_samples_to_clear < 1:
            raise ValueError("silence_samples_to_clear 必须至少为 1")

        self._history: Deque[TuningResult] = deque(maxlen=window_size)
        self._min_stable_samples = min_stable_samples
        self._max_cents_spread = max_cents_spread
        self._enter_in_tune_cents = enter_in_tune_cents
        self._exit_in_tune_cents = exit_in_tune_cents
        self._max_gap_seconds = max_gap_seconds
        self._silence_samples_to_clear = silence_samples_to_clear
        self._clock = clock
        self._last_valid_at: Optional[float] = None
        self._silence_samples = 0
        self._last_stable_result: Optional[TuningResult] = None

    def push(self, result: Optional[TuningResult]) -> StabilizationOutcome:
        """Accept one raw result and return its display-ready state."""
        now = self._clock()
        if result is None:
            self._silence_samples += 1
            clear_display = self._silence_samples >= self._silence_samples_to_clear
            if clear_display:
                self.reset()
            return StabilizationOutcome(
                signal_state=SignalState.SILENCE,
                result=None,
                stability=0.0,
                sample_count=0,
                clear_display=clear_display,
            )

        if self._last_valid_at is not None and now - self._last_valid_at > self._max_gap_seconds:
            self._history.clear()
            self._last_stable_result = None
        self._last_valid_at = now
        self._silence_samples = 0
        self._history.append(result)

        dominant_string = self._dominant_string()
        candidates = [
            item for item in self._history if item.string_index == dominant_string
        ]
        cents_values = [item.cents_error for item in candidates]
        spread = max(cents_values) - min(cents_values)
        stability = self._stability_score(len(candidates), spread)

        if len(candidates) < self._min_stable_samples or spread > self._max_cents_spread:
            return StabilizationOutcome(
                signal_state=SignalState.UNSTABLE,
                result=result,
                stability=stability,
                sample_count=len(candidates),
            )

        reference = candidates[-1]
        smoothed_cents = float(median(cents_values))
        status = self._status_for(smoothed_cents, reference.string_index)
        frequency = reference.target_frequency * math.pow(2.0, smoothed_cents / 1200.0)
        stabilized = TuningResult(
            frequency=frequency,
            target_note=reference.target_note,
            target_frequency=reference.target_frequency,
            cents_error=smoothed_cents,
            status=status,
            string_index=reference.string_index,
        )
        self._last_stable_result = stabilized
        return StabilizationOutcome(
            signal_state=SignalState.STABLE,
            result=stabilized,
            stability=stability,
            sample_count=len(candidates),
        )

    def reset(self) -> None:
        """Forget the previous signal after sustained silence or a disconnect."""
        self._history.clear()
        self._last_valid_at = None
        self._silence_samples = 0
        self._last_stable_result = None

    def _dominant_string(self) -> Optional[int]:
        counts = Counter(item.string_index for item in self._history)
        most_common_count = max(counts.values())
        # Ties favour the latest observation, making a deliberate string change responsive.
        for item in reversed(self._history):
            if counts[item.string_index] == most_common_count:
                return item.string_index
        raise RuntimeError("稳定器历史不能为空")

    def _stability_score(self, candidate_count: int, spread: float) -> float:
        consistency = candidate_count / len(self._history)
        spread_score = max(0.0, 1.0 - spread / self._max_cents_spread)
        return round(consistency * spread_score, 2)

    def _status_for(
        self, cents_error: float, string_index: Optional[int]
    ) -> TuningStatus:
        previous = self._last_stable_result
        if (
            previous is not None
            and previous.string_index == string_index
            and previous.status is TuningStatus.IN_TUNE
            and abs(cents_error) <= self._exit_in_tune_cents
        ):
            return TuningStatus.IN_TUNE
        if abs(cents_error) <= self._enter_in_tune_cents:
            return TuningStatus.IN_TUNE
        return TuningStatus.SHARP if cents_error > 0 else TuningStatus.FLAT
