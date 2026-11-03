"""
音高检测模块
============
使用 librosa YIN 算法对预处理后的音频信号进行基频（f0）检测，
返回检测到的频率值（Hz）。

算法说明：
- 采用 YIN 自相关算法（librosa.yin），属于传统信号处理方法
- 适用于吉他、钢琴、人声等常见乐器/声源
- 保证实时性，作为 Baseline 供后续与 CREPE 等深度学习模型对比

依赖：numpy, librosa
"""

from __future__ import annotations

import numpy as np
import librosa

from app.pitch.spectral_assist import high_register_f0


class PitchDetector:
    """
    基于 YIN 算法的基频检测器。

    接收经过 preprocess 处理后的单声道音频数据（float32），
    检测声音的基频并返回频率值（Hz）。

    Parameters
    ----------
    sample_rate : int
        音频采样率（Hz），默认 16000。
        必须与输入音频的实际采样率一致。
    fmin : float
        检测频率下限（Hz），默认 50。
    fmax : float
        检测频率上限（Hz），默认 1000。
    frame_length : int
        YIN 单帧样本数，默认 2048。低频调用方应按最低频率和实际采样率
        显式设置，避免同一个固定帧长在 16 kHz 可用、到 48 kHz 却不足周期。
    center : bool
        是否让 librosa 在帧两侧补零，默认 True 以保持直接调用者的既有行为。
        产品实时路径会先收满自适应窗口并传 False，避免边缘补零影响低音。

    Examples
    --------
    >>> import numpy as np
    >>> detector = PitchDetector(sample_rate=16000)
    >>> # 生成 440Hz 正弦波
    >>> t = np.linspace(0, 1, 16000, dtype=np.float32)
    >>> audio = np.sin(2 * np.pi * 440 * t)
    >>> freq = detector.detect(audio)
    >>> abs(freq - 440.0) < 5.0
    True
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        fmin: float = 50.0,
        fmax: float = 1000.0,
        frame_length: int = 2048,
        center: bool = True,
        high_register_assist: bool = False,
        high_register_floor_hz: float = 1500.0,
        subharmonic_guard_ratio: float = 0.30,
    ) -> None:
        if sample_rate <= 0:
            raise ValueError(
                f"sample_rate 必须为正整数，当前值: {sample_rate}"
            )
        if fmin <= 0 or fmax <= 0:
            raise ValueError(
                f"fmin 和 fmax 必须为正数，当前值: fmin={fmin}, fmax={fmax}"
            )
        if fmin >= fmax:
            raise ValueError(
                f"fmin 必须小于 fmax，当前值: fmin={fmin}, fmax={fmax}"
            )
        if isinstance(frame_length, bool) or not isinstance(frame_length, int):
            raise TypeError(
                "frame_length 必须为正整数，"
                f"当前类型: {type(frame_length).__name__}"
            )
        if frame_length <= 0:
            raise ValueError(
                f"frame_length 必须为正整数，当前值: {frame_length}"
            )
        if type(center) is not bool:
            raise TypeError(
                f"center 必须为 bool，当前类型: {type(center).__name__}"
            )
        if type(high_register_assist) is not bool:
            raise TypeError(
                "high_register_assist 必须为 bool，"
                f"当前类型: {type(high_register_assist).__name__}"
            )
        if high_register_floor_hz <= 0:
            raise ValueError("high_register_floor_hz 必须为正数")
        if not 0.0 < subharmonic_guard_ratio <= 1.0:
            raise ValueError(
                "subharmonic_guard_ratio 必须在 (0, 1] 区间内，"
                f"当前值: {subharmonic_guard_ratio}"
            )

        self._sample_rate = sample_rate
        self._fmin = fmin
        self._fmax = fmax
        self._frame_length = frame_length
        self._center = center
        self._high_register_assist = high_register_assist
        self._high_register_floor_hz = high_register_floor_hz
        self._subharmonic_guard_ratio = subharmonic_guard_ratio

    @property
    def sample_rate(self) -> int:
        """当前采样率（Hz）。"""
        return self._sample_rate

    @property
    def fmin(self) -> float:
        """检测频率下限（Hz）。"""
        return self._fmin

    @property
    def fmax(self) -> float:
        """检测频率上限（Hz）。"""
        return self._fmax

    @property
    def frame_length(self) -> int:
        """YIN 每个分析帧使用的样本数。"""
        return self._frame_length

    @property
    def center(self) -> bool:
        """librosa YIN 是否对分析帧做中心补零。"""
        return self._center

    @property
    def high_register_assist(self) -> bool:
        """是否启用高音区频谱辅助。"""
        return self._high_register_assist

    def detect(self, audio: np.ndarray) -> float:
        """
        检测音频信号的基频（f0）。

        使用 librosa.yin 算法对输入的单声道音频进行基频估计，
        返回整个音频片段的主导频率值。

        Parameters
        ----------
        audio : np.ndarray
            预处理后的单声道音频数据，dtype=float32。
            shape 为 [frames]（一维）或 [frames, 1]（二维单声道）。

        Returns
        -------
        float
            检测到的基频频率（Hz），保留一位小数。
            如果无法检测到有效音高（如静音输入），返回 0.0。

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
                f"audio 必须为 numpy.ndarray，当前类型: {type(audio)}"
            )
        if audio.size == 0:
            raise ValueError("audio 不能为空数组")

        # ---------- 格式统一 ----------
        # 将二维单声道 [frames, 1] 展平为 [frames]
        if audio.ndim == 2:
            if audio.shape[1] == 1:
                audio = audio.flatten()
            else:
                raise ValueError(
                    f"仅支持单声道音频，当前声道数: {audio.shape[1]}"
                )
        elif audio.ndim != 1:
            raise ValueError(
                f"音频数据维度不支持：ndim={audio.ndim}，"
                "仅支持一维 [frames] 或二维 [frames, 1] 数组。"
            )

        audio = audio.astype(np.float32)

        # YIN 在默认 ``center=True`` 时会给短音频补零。对最低音而言，补零会让
        # “样本不足”看起来像一次合法估计并产生稳定的边界误差；实时调用方应先
        # 收集完整窗口，因此这里对不足一帧的输入明确返回无结果。
        if not self._center and audio.size < self._frame_length:
            return 0.0

        # ---------- 静音检测 ----------
        rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))
        if rms < 1e-5:
            return 0.0

        # ---------- YIN 基频检测 ----------
        try:
            f0: np.ndarray = librosa.yin(
                y=audio,
                fmin=self._fmin,
                fmax=self._fmax,
                sr=self._sample_rate,
                frame_length=self._frame_length,
                center=self._center,
            )
        except Exception:
            # 算法内部异常（如音频过短等），视为无法检测
            return 0.0

        # ---------- 结果聚合 ----------
        # 过滤掉 NaN（librosa.yin 在无法检测的帧会返回 NaN）
        valid_f0 = f0[~np.isnan(f0)]

        if valid_f0.size == 0:
            return 0.0

        # 使用中位数作为稳健估计，减少异常帧影响
        median_f0 = float(np.median(valid_f0))

        # 中位数落在合理范围外视为无效
        if median_f0 < self._fmin or median_f0 > self._fmax:
            return 0.0

        # 可选的高音区频谱辅助：仅修正已获得的有效 YIN 估计，拒绝时保持原值。
        if self._high_register_assist:
            assisted = high_register_f0(
                audio,
                self._sample_rate,
                fmin=self._fmin,
                fmax=self._fmax,
                floor_hz=self._high_register_floor_hz,
                guard_ratio=self._subharmonic_guard_ratio,
            )
            if assisted > 0.0:
                return round(assisted, 1)

        return round(median_f0, 1)
