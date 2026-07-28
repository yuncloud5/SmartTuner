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

from typing import Optional

import numpy as np
import librosa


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

        self._sample_rate = sample_rate
        self._fmin = fmin
        self._fmax = fmax
        self._last_failure_reason: Optional[str] = None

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
    def last_failure_reason(self) -> Optional[str]:
        """最近一次未返回音高时的原因，成功时为 ``None``。"""
        return self._last_failure_reason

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
        self._last_failure_reason = None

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

        # ---------- 静音检测 ----------
        rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))
        if rms < 1e-5:
            self._last_failure_reason = "分析窗口能量过低"
            return 0.0

        # ---------- YIN 基频检测 ----------
        try:
            f0: np.ndarray = librosa.yin(
                y=audio,
                fmin=self._fmin,
                fmax=self._fmax,
                sr=self._sample_rate,
            )
        except Exception as exc:
            self._last_failure_reason = (
                f"YIN 检测异常: {type(exc).__name__}: {exc}"
            )
            return 0.0

        # ---------- 结果聚合 ----------
        # 过滤掉 NaN（librosa.yin 在无法检测的帧会返回 NaN）
        valid_f0 = f0[~np.isnan(f0)]

        if valid_f0.size == 0:
            self._last_failure_reason = "YIN 未返回有效基频"
            return 0.0

        # 使用中位数作为稳健估计，减少异常帧影响
        median_f0 = float(np.median(valid_f0))

        # 中位数落在合理范围外视为无效
        if median_f0 < self._fmin or median_f0 > self._fmax:
            self._last_failure_reason = "YIN 基频超出允许范围"
            return 0.0

        return round(median_f0, 1)
