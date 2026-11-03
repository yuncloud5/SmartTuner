"""Recognition orchestration for piano's 88-key single-note range."""

from __future__ import annotations

import math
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
# 纯 A0 在 YIN 的周期差函数中需要显著多于最低“两周期”警告门槛。
# 七个周期在 16/44.1/48/96 kHz 合成基线中把 A0 误差压到 10 cents 内，
# 同时把首个实时窗口保持在约 256 ms，为三次稳定投票留出 500 ms 预算。
PIANO_ANALYSIS_CYCLES = 7.0
PIANO_WINDOW_ALIGNMENT = 1024
PIANO_MINIMUM_WINDOW_SIZE = 4096
# 公开钢琴录音（Iowa MIS Steinway B）中 pp 力度的 256 ms 窗口原始 RMS 约
# 5e-4–8e-4，低于吉他路径的 1e-3 门限；把钢琴路径分离到 5e-4 可恢复 pp 覆盖。
# 安全性（2026-11-03 确定性白噪声探针，100 窗/档）：3e-4 噪声 0/100 误触发，
# 5e-4 噪声 57/100（全部来自 YIN 而非频谱辅助）；实时路径另有稳定器过滤。
PIANO_SILENCE_THRESHOLD = 5e-4
# 高音区频谱辅助：YIN 差函数在 ≥1500 Hz 附近的真实周期处接近平坦（实测
# C8 处 cmndf≈1.1），会锁到虚假低周率；频谱辅助在最强峰无显著次谐波时修正。
PIANO_HIGH_REGISTER_FLOOR_HZ = 1500.0
PIANO_SUBHARMONIC_GUARD_RATIO = 0.30


def _piano_analysis_window_size(sample_rate: int) -> int:
    minimum_samples = math.ceil(
        PIANO_ANALYSIS_CYCLES * sample_rate / PIANO_LOWEST_FREQUENCY
    )
    aligned_samples = (
        math.ceil(minimum_samples / PIANO_WINDOW_ALIGNMENT) * PIANO_WINDOW_ALIGNMENT
    )
    return max(PIANO_MINIMUM_WINDOW_SIZE, aligned_samples)


class PianoRecognizer:
    """Detect one piano note from A0 through C8.

    It deliberately delegates preprocessing and YIN detection to
    :class:`RealTimeTuner`, but does not create a guitar target-string match.
    """

    def __init__(self, sample_rate: int = 16000) -> None:
        detector_fmax = min(PIANO_DETECTOR_FMAX, sample_rate * 0.49)
        if detector_fmax < PIANO_HIGHEST_FREQUENCY:
            raise ValueError("采样率过低，无法覆盖钢琴 A0-C8 音域")
        self._analysis_window_size = _piano_analysis_window_size(sample_rate)
        self._tuner = RealTimeTuner(
            sample_rate=sample_rate,
            fmin=PIANO_LOWEST_FREQUENCY,
            fmax=detector_fmax,
            pitch_frame_length=self._analysis_window_size,
            pitch_center=False,
            silence_threshold=PIANO_SILENCE_THRESHOLD,
            high_register_assist=True,
            high_register_floor_hz=PIANO_HIGH_REGISTER_FLOOR_HZ,
            subharmonic_guard_ratio=PIANO_SUBHARMONIC_GUARD_RATIO,
        )

    @property
    def sample_rate(self) -> int:
        return self._tuner.sample_rate

    @property
    def analysis_window_size(self) -> int:
        """Return the sample-rate-aware window required by the piano YIN path."""
        return self._analysis_window_size

    @property
    def analysis_config(self) -> dict[str, object]:
        """Return auditable single-note parameters without exposing mutators."""
        return {
            **self._tuner.analysis_config,
            "midi_min": PIANO_LOWEST_MIDI,
            "midi_max": PIANO_HIGHEST_MIDI,
            "minimum_analysis_cycles_at_a0": PIANO_ANALYSIS_CYCLES,
            "window_alignment_samples": PIANO_WINDOW_ALIGNMENT,
        }

    def process(self, audio: np.ndarray) -> Optional[NoteInfo]:
        """Return the nearest in-range piano key or ``None`` for no signal."""
        note_info = self._tuner.get_note_info(audio)
        if note_info is None:
            return None
        if not PIANO_LOWEST_MIDI <= note_info.midi_note <= PIANO_HIGHEST_MIDI:
            return None
        return note_info
