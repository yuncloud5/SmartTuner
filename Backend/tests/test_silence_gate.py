"""自适应静音门限的单元测试。"""

from __future__ import annotations

import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

from app.realtime.silence_gate import AdaptiveSilenceGate


def _window(rms: float, size: int = 100) -> np.ndarray:
    """构造具有给定 RMS 的单声道窗口。"""
    return np.full(size, rms, dtype=np.float32)


class TestAdaptiveSilenceGate:
    def test_calibration_suppresses_output_then_derives_noise_floor(self) -> None:
        gate = AdaptiveSilenceGate(
            minimum_rms=1e-3,
            noise_multiplier=4.0,
            calibration_samples=300,
        )

        assert not gate.accepts(_window(0.01))
        assert not gate.accepts(_window(0.01))
        assert not gate.accepts(_window(0.01))
        assert not gate.is_calibrating
        assert gate.noise_floor == pytest.approx(0.01)
        assert gate.threshold == pytest.approx(0.04)

    def test_rejects_background_noise_and_accepts_signal_above_dynamic_gate(self) -> None:
        gate = AdaptiveSilenceGate(
            minimum_rms=1e-3,
            noise_multiplier=4.0,
            calibration_samples=200,
        )
        gate.accepts(_window(0.01))
        gate.accepts(_window(0.01))

        assert not gate.accepts(_window(0.02))
        assert gate.accepts(_window(0.05))

    def test_calibration_uses_low_percentile_to_ignore_transient_sound(self) -> None:
        gate = AdaptiveSilenceGate(calibration_samples=4096)
        for rms in (0.01, 0.01, 0.8, 0.01):
            gate.accepts(_window(rms, 1024))

        assert gate.noise_floor == pytest.approx(0.01)

    @pytest.mark.parametrize(
        ("kwargs", "message"),
        [
            ({"minimum_rms": -0.1}, "minimum_rms"),
            ({"noise_multiplier": 0.0}, "noise_multiplier"),
            ({"calibration_samples": 0}, "calibration_samples"),
            ({"adaptation_rate": 0.0}, "adaptation_rate"),
            ({"minimum_rms": 0.1, "maximum_threshold": 0.01}, "maximum_threshold"),
            ({"minimum_noise_floor": -0.01}, "minimum_noise_floor"),
        ],
    )
    def test_rejects_invalid_configuration(self, kwargs: dict[str, float], message: str) -> None:
        with pytest.raises(ValueError, match=message):
            AdaptiveSilenceGate(**kwargs)

    def test_rejects_invalid_audio(self) -> None:
        gate = AdaptiveSilenceGate()
        with pytest.raises(TypeError, match="numpy.ndarray"):
            gate.accepts([0.0])  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="不能为空"):
            gate.accepts(np.array([], dtype=np.float32))

    def test_calibration_uses_sample_count_not_message_count(self) -> None:
        gate = AdaptiveSilenceGate(calibration_samples=300)

        assert gate.is_calibrating
        assert not gate.accepts(_window(0.01, 100))
        assert gate.is_calibrating
        assert not gate.accepts(_window(0.01, 100))
        assert gate.is_calibrating
        assert not gate.accepts(_window(0.01, 100))
        assert not gate.is_calibrating

    def test_caps_threshold_when_initial_calibration_contains_loud_signal(self) -> None:
        gate = AdaptiveSilenceGate(calibration_samples=200, maximum_threshold=0.05)
        gate.accepts(_window(0.8))
        gate.accepts(_window(0.8))

        assert gate.threshold == pytest.approx(0.05)
        assert gate.accepts(_window(0.8))

    def test_minimum_noise_floor_rejects_weak_noise_after_silent_calibration(self) -> None:
        gate = AdaptiveSilenceGate(
            calibration_samples=200,
            minimum_noise_floor=0.003,
            noise_multiplier=4.0,
        )
        gate.accepts(_window(0.0))
        gate.accepts(_window(0.0))

        assert gate.threshold == pytest.approx(0.012)
        assert not gate.accepts(_window(0.01))
        assert gate.accepts(_window(0.02))

    def test_quiet_microphone_uses_measured_noise_floor(self) -> None:
        """较安静的笔记本麦克风不应被固定高门限永久屏蔽。"""
        gate = AdaptiveSilenceGate(
            calibration_samples=200,
            minimum_noise_floor=0.0008,
            noise_multiplier=2.5,
        )
        gate.accepts(_window(0.0014))
        gate.accepts(_window(0.0014))

        assert gate.threshold == pytest.approx(0.0035)
        assert not gate.accepts(_window(0.0030))
        assert gate.accepts(_window(0.0040))
