"""
实时调音控制器模块
==================
将已有音频算法模块编排为端到端的实时调音处理流水线。

核心职责：
- 组合 preprocess → PitchDetector → note_converter → TuningEngine
- 对输入 PCM 音频执行完整的调音分析流程
- 静音时返回 None，有效音高时返回 TuningResult

职责边界：
- 仅负责模块编排，不重复实现任何算法
- 不包含音频采集、缓冲区管理或 API 接口逻辑

依赖：
- app.audio.preprocess
- app.pitch.pitch_detector
- app.music.note_converter
- app.tuning.tuning_engine
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from app.audio.preprocess import preprocess
from app.music.note_converter import NoteInfo, frequency_to_note
from app.pitch.pitch_detector import PitchDetector
from app.tuning.tuning_engine import TuningEngine, TuningResult


TUNER_ANALYSIS_CYCLES = 4.0
TUNER_WINDOW_ALIGNMENT = 1024
TUNER_MINIMUM_WINDOW_SIZE = 4096


def _tuner_analysis_window_size(sample_rate: int, fmin: float) -> int:
    """Choose a full-window YIN frame for the lowest configured frequency."""
    minimum_samples = math.ceil(TUNER_ANALYSIS_CYCLES * sample_rate / fmin)
    aligned_samples = (
        math.ceil(minimum_samples / TUNER_WINDOW_ALIGNMENT) * TUNER_WINDOW_ALIGNMENT
    )
    return max(TUNER_MINIMUM_WINDOW_SIZE, aligned_samples)


class RealTimeTuner:
    """
    实时调音控制器。

    将预处理、音高检测、音符转换和调音分析四个已有模块串联为
    一条完整的处理流水线，对外暴露统一的 ``process()`` 接口。

    Parameters
    ----------
    sample_rate : int
        音频采样率（Hz），默认 16000。
        必须与输入音频的实际采样率一致。
    tuning_engine : TuningEngine or None
        调音分析引擎实例。为 None 时使用吉他标准调弦（EADGBE）。
    fmin : float
        音高检测频率下限（Hz），默认 50.0。
    fmax : float
        音高检测频率上限（Hz），默认 1000.0。
    pitch_frame_length : int or None
        YIN 单帧样本数。为 None 时按检测下限覆盖约四个周期并对齐到 1024 点；
        钢琴会显式传入更长的七周期窗口。调音器本身不负责缓冲。
    pitch_center : bool
        YIN 是否使用中心补零，默认 False；实时路径先收满整个窗口，不依赖补零。
    apply_dc_removal : bool
        是否执行直流偏移去除，默认 True。
    apply_normalization : bool
        是否执行峰值归一化，默认 True。
    silence_threshold : float
        原始 RMS 静音门限，默认 1e-3。钢琴路径传入更低的值以覆盖 pp 力度
        （公开录音中 pp 片段 RMS 约 5e-4–8e-4），吉他路径保持不变。
    high_register_assist : bool
        是否为音高检测启用高音区频谱辅助，默认 False（吉他路径不启用）。
        钢琴路径启用：高音区 YIN 差函数在真实周期处平坦，会锁到虚假低周率，
        频谱辅助在最强峰 ≥ floor 且无显著次谐波时予以修正。
    high_register_floor_hz : float
        频谱辅助的最低触发频率，默认 1500.0 Hz。
    subharmonic_guard_ratio : float
        频谱辅助的次谐波守卫比例，默认 0.30。

    Raises
    ------
    ValueError
        当 ``sample_rate`` <= 0 时抛出。

    Examples
    --------
    >>> import numpy as np
    >>> tuner = RealTimeTuner(sample_rate=16000)
    >>> # 生成 440Hz 正弦波
    >>> t = np.linspace(0, 1, 16000, dtype=np.float32)
    >>> audio = np.sin(2 * np.pi * 440 * t)
    >>> result = tuner.process(audio)
    >>> result is not None
    True
    >>> result.target_note
    'A4'
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        tuning_engine: Optional[TuningEngine] = None,
        fmin: float = 50.0,
        fmax: float = 1000.0,
        pitch_frame_length: int | None = None,
        pitch_center: bool = False,
        apply_dc_removal: bool = True,
        apply_normalization: bool = True,
        silence_threshold: float = 1e-3,
        high_register_assist: bool = False,
        high_register_floor_hz: float = 1500.0,
        subharmonic_guard_ratio: float = 0.30,
    ) -> None:
        if sample_rate <= 0:
            raise ValueError(f"sample_rate 必须为正整数，当前值: {sample_rate}")
        if fmin <= 0:
            raise ValueError(f"fmin 必须大于 0，当前值: {fmin}")
        if silence_threshold < 0:
            raise ValueError(
                f"silence_threshold 不能小于 0，当前值: {silence_threshold}"
            )

        self._sample_rate: int = sample_rate
        self._apply_dc_removal: bool = apply_dc_removal
        self._apply_normalization: bool = apply_normalization
        self._silence_threshold: float = silence_threshold
        self._high_register_assist: bool = high_register_assist
        self._high_register_floor_hz: float = high_register_floor_hz
        self._subharmonic_guard_ratio: float = subharmonic_guard_ratio

        analysis_window_size = (
            _tuner_analysis_window_size(sample_rate, fmin)
            if pitch_frame_length is None
            else pitch_frame_length
        )

        # 组合已有模块（不重复实现算法）
        self._pitch_detector: PitchDetector = PitchDetector(
            sample_rate=sample_rate,
            fmin=fmin,
            fmax=fmax,
            frame_length=analysis_window_size,
            center=pitch_center,
            high_register_assist=high_register_assist,
            high_register_floor_hz=high_register_floor_hz,
            subharmonic_guard_ratio=subharmonic_guard_ratio,
        )
        self._tuning_engine: TuningEngine = (
            tuning_engine
            if tuning_engine is not None
            else TuningEngine.from_guitar_standard()
        )

    # ------------------------------------------------------------------
    # 属性
    # ------------------------------------------------------------------

    @property
    def sample_rate(self) -> int:
        """当前采样率（Hz）。"""
        return self._sample_rate

    @property
    def analysis_window_size(self) -> int:
        """当前 YIN 路径要求调用方提供的完整窗口样本数。"""
        return self._pitch_detector.frame_length

    @property
    def analysis_config(self) -> dict[str, object]:
        """Expose the exact pitch path parameters for experiment reports.

        This is intentionally read-only evidence metadata.  Runtime code still
        configures the detector through the constructor, so an evaluation
        report cannot silently mutate product behavior.
        """
        return {
            "pitch_algorithm": "librosa.yin",
            "sample_rate": self._sample_rate,
            "fmin_hz": self._pitch_detector.fmin,
            "fmax_hz": self._pitch_detector.fmax,
            "frame_length_samples": self._pitch_detector.frame_length,
            "center": self._pitch_detector.center,
            "frequency_aggregation": "median-valid-f0-then-round-0.1Hz",
            "raw_rms_silence_threshold": self._silence_threshold,
            "dc_removal": self._apply_dc_removal,
            "peak_normalization": self._apply_normalization,
            "high_register_assist": self._high_register_assist,
            "high_register_floor_hz": self._high_register_floor_hz,
            "subharmonic_guard_ratio": self._subharmonic_guard_ratio,
        }

    @property
    def tuning_engine(self) -> TuningEngine:
        """当前调音分析引擎。"""
        return self._tuning_engine

    @tuning_engine.setter
    def tuning_engine(self, engine: TuningEngine) -> None:
        """动态替换调音分析引擎。"""
        if not isinstance(engine, TuningEngine):
            raise TypeError(
                f"engine 必须为 TuningEngine 实例，"
                f"当前类型: {type(engine).__name__}"
            )
        self._tuning_engine = engine

    # ------------------------------------------------------------------
    # 核心接口
    # ------------------------------------------------------------------

    def process(self, audio: np.ndarray) -> Optional[TuningResult]:
        """
        对输入 PCM 音频执行完整的调音分析流水线。

        处理流程：
        1. 预处理（DC Removal → Normalization）
        2. 基频检测（PitchDetector，基于 YIN 算法）
        3. 静音判断：f0 == 0.0 时返回 None
        4. 调音分析（TuningEngine.analyze）
        5. 返回 TuningResult

        Parameters
        ----------
        audio : np.ndarray
            原始 PCM 音频数据，dtype=float32。
            shape 为 [frames]（一维）或 [frames, channels]（二维）。

        Returns
        -------
        TuningResult or None
            调音分析结果。当检测到静音（f0 == 0.0）时返回 None。

        Raises
        ------
        TypeError
            当输入不是 numpy.ndarray 时抛出。
        ValueError
            当输入音频为空数组时抛出。
        """
        # ---------- 输入校验 ----------
        if not isinstance(audio, np.ndarray):
            raise TypeError(
                f"audio 必须为 numpy.ndarray，当前类型: {type(audio).__name__}"
            )
        if audio.size == 0:
            raise ValueError("audio 不能为空数组")

        # 必须在峰值归一化前判断静音，否则微弱环境噪声会被放大成满幅信号。
        raw_rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))
        if raw_rms < self._silence_threshold:
            return None

        # ---------- Step 1: 预处理 ----------
        processed = preprocess(
            audio,
            apply_dc_removal=self._apply_dc_removal,
            apply_normalization=self._apply_normalization,
        )

        # ---------- Step 2: 基频检测 ----------
        frequency: float = self._pitch_detector.detect(processed)

        # ---------- Step 3: 静音判断 ----------
        if frequency == 0.0:
            return None

        # ---------- Step 4: 调音分析 ----------
        result: TuningResult = self._tuning_engine.analyze(frequency)

        return result

    def get_note_info(self, audio: np.ndarray) -> Optional[NoteInfo]:
        """
        对输入音频进行音高检测并返回最近音符信息（不依赖调弦配置）。

        适用于通用音符识别场景（如钢琴），不受目标弦配置约束。

        Parameters
        ----------
        audio : np.ndarray
            原始 PCM 音频数据，dtype=float32。

        Returns
        -------
        NoteInfo or None
            最近音符信息。静音时返回 None。
        """
        if not isinstance(audio, np.ndarray):
            raise TypeError(
                f"audio 必须为 numpy.ndarray，当前类型: {type(audio).__name__}"
            )
        if audio.size == 0:
            raise ValueError("audio 不能为空数组")

        raw_rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))
        if raw_rms < self._silence_threshold:
            return None

        processed = preprocess(
            audio,
            apply_dc_removal=self._apply_dc_removal,
            apply_normalization=self._apply_normalization,
        )

        frequency = self._pitch_detector.detect(processed)
        if frequency == 0.0:
            return None

        return frequency_to_note(frequency)

    def __repr__(self) -> str:
        return (
            f"RealTimeTuner(sample_rate={self._sample_rate}, "
            f"tuning_engine={self._tuning_engine!r})"
        )
