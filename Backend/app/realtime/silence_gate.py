"""实时调音的自适应静音门限。"""

from __future__ import annotations

from typing import Optional

import numpy as np


class AdaptiveSilenceGate:
    """根据连接建立后的环境噪声自动决定是否分析音高。

    每个 WebSocket 连接独立校准。校准阶段只收集短时 RMS，不输出
    音高结果；校准完成后，信号 RMS 必须同时超过最低门限和环境噪声
    底的倍数门限，才会进入后续的音高检测。
    """

    def __init__(
        self,
        minimum_rms: float = 1e-3,
        noise_multiplier: float = 2.5,
        calibration_samples: int = 16000,
        adaptation_rate: float = 0.05,
        maximum_threshold: float = 0.05,
        minimum_noise_floor: float = 0.0008,
    ) -> None:
        if minimum_rms < 0:
            raise ValueError("minimum_rms 不能小于 0")
        if noise_multiplier <= 0:
            raise ValueError("noise_multiplier 必须大于 0")
        if calibration_samples <= 0:
            raise ValueError("calibration_samples 必须大于 0")
        if not 0.0 < adaptation_rate <= 1.0:
            raise ValueError("adaptation_rate 必须在 (0, 1] 范围内")
        if maximum_threshold < minimum_rms:
            raise ValueError("maximum_threshold 不能小于 minimum_rms")
        if minimum_noise_floor < 0:
            raise ValueError("minimum_noise_floor 不能小于 0")

        self._minimum_rms = minimum_rms
        self._noise_multiplier = noise_multiplier
        self._calibration_samples = calibration_samples
        self._adaptation_rate = adaptation_rate
        self._maximum_threshold = maximum_threshold
        self._minimum_noise_floor = minimum_noise_floor
        self._calibration_audio: list[np.ndarray] = []
        self._calibrated_sample_count = 0
        self._noise_floor: Optional[float] = None

    @property
    def is_calibrating(self) -> bool:
        """是否仍在采集初始环境噪声。"""
        return self._noise_floor is None

    @property
    def noise_floor(self) -> Optional[float]:
        """已估计的环境噪声 RMS；校准尚未完成时为 ``None``。"""
        return self._noise_floor

    @property
    def threshold(self) -> float:
        """当前实际使用的 RMS 门限。"""
        if self._noise_floor is None:
            return self._minimum_rms
        effective_noise_floor = max(self._minimum_noise_floor, self._noise_floor)
        return min(
            self._maximum_threshold,
            max(self._minimum_rms, effective_noise_floor * self._noise_multiplier),
        )

    def accepts(self, audio: np.ndarray) -> bool:
        """返回输入是否明显高于环境噪声。

        校准期间始终返回 ``False``。它不会把校准期内偶发的大声响当作
        噪声底：完成校准时使用较低分位数，而不是直接取平均值。
        """
        if not isinstance(audio, np.ndarray):
            raise TypeError(
                f"audio 必须为 numpy.ndarray，当前类型: {type(audio).__name__}"
            )
        if audio.size == 0:
            raise ValueError("audio 不能为空数组")

        rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))

        if self._noise_floor is None:
            remaining = self._calibration_samples - self._calibrated_sample_count
            calibration_chunk = audio.ravel()[:remaining].astype(np.float32, copy=False)
            self._calibration_audio.append(calibration_chunk)
            self._calibrated_sample_count += calibration_chunk.size

            if self._calibrated_sample_count >= self._calibration_samples:
                calibration_audio = np.concatenate(self._calibration_audio)
                calibration_audio = calibration_audio[:self._calibration_samples]
                # 以固定 1024-sample 块计算 RMS，避免网络分帧改变噪声估计。
                block_rms = [
                    float(np.sqrt(np.mean(block.astype(np.float64) ** 2)))
                    for start in range(0, calibration_audio.size, 1024)
                    if (block := calibration_audio[start:start + 1024]).size
                ]
                self._noise_floor = float(np.percentile(block_rms, 25))
            return False

        if rms < self.threshold:
            # 只用未通过门限的片段更新噪声底，避免有效乐音抬高门限。
            self._noise_floor = (
                (1.0 - self._adaptation_rate) * self._noise_floor
                + self._adaptation_rate * rms
            )
            return False

        return True
