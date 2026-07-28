"""
音频预处理模块
==============
对 audio_recorder 输出的原始 PCM 音频数据进行基础预处理，
为后续音高检测（pitch detection）模块提供标准化输入。

统一内部音频格式：
- dtype  : float32
- shape (record模式) : [frames, channels]
- shape (stream模式) : [blocksize, channels]

已实现的预处理步骤：
- 去除直流偏移（DC Removal）
- 峰值归一化（Peak Normalization）

职责边界：不包含复杂降噪、特征提取或音高检测逻辑。

依赖：numpy
"""

from __future__ import annotations

import numpy as np


def remove_dc_offset(audio: np.ndarray) -> np.ndarray:
    """
    去除音频信号中的直流偏移（DC Offset）。

    原理：减去信号的均值，使波形以零轴为中心对称。
    直流偏移通常由麦克风电路引入，会影响后续音高检测的精度。

    Parameters
    ----------
    audio : np.ndarray
        原始音频数据，dtype=float32。
        shape 为 [frames, channels]（二维）或 [frames]（一维，兼容单声道平面数组）。

    Returns
    -------
    np.ndarray
        去除直流偏移后的音频，dtype=float32，shape 与输入一致。

    Raises
    ------
    ValueError
        当输入维度不是 1 或 2 时抛出。

    Examples
    --------
    >>> import numpy as np
    >>> raw = np.array([0.52, 0.51, 0.53, 0.50, 0.54], dtype=np.float32)
    >>> cleaned = remove_dc_offset(raw)
    >>> float(np.mean(cleaned))  # 约等于 0
    0.0
    """
    # 中间计算使用 float64 以保证精度，最终强制转换回 float32
    audio_f64 = audio.astype(np.float64)

    if audio_f64.ndim == 1:
        audio_f64 -= np.mean(audio_f64)
    elif audio_f64.ndim == 2:
        # 对每个声道独立去均值
        audio_f64 -= np.mean(audio_f64, axis=0, keepdims=True)
    else:
        raise ValueError(
            f"音频数据维度不支持：ndim={audio_f64.ndim}，"
            "仅支持一维 [frames] 或二维 [frames, channels] 数组。"
        )

    return audio_f64.astype(np.float32)


def normalize(audio: np.ndarray, target_peak: float = 1.0) -> np.ndarray:
    """
    对音频信号进行峰值归一化（Peak Normalization）。

    将信号幅度缩放到 [-target_peak, target_peak] 范围内，
    同时保留原始波形的动态比例关系。

    Parameters
    ----------
    audio : np.ndarray
        待归一化的音频数据，dtype=float32（建议先经过 ``remove_dc_offset``）。
    target_peak : float
        目标峰值幅度，默认 1.0。取值范围 (0, +inf)。

    Returns
    -------
    np.ndarray
        归一化后的音频，dtype=float32。
        若输入信号全为零（静音），则直接返回全零数组，不做任何缩放。

    Raises
    ------
    ValueError
        当 ``target_peak`` <= 0 时抛出。

    Examples
    --------
    >>> import numpy as np
    >>> sig = np.array([0.0, 0.3, -0.6, 0.2], dtype=np.float32)
    >>> normed = normalize(sig)
    >>> float(np.max(np.abs(normed)))
    1.0
    """
    if target_peak <= 0:
        raise ValueError(f"target_peak 必须大于 0，当前值: {target_peak}")

    audio_f64 = audio.astype(np.float64)
    peak = float(np.max(np.abs(audio_f64)))

    if peak == 0.0:
        # 静音信号，跳过缩放，直接返回 float32 零数组
        return audio.astype(np.float32)

    audio_f64 *= target_peak / peak
    return audio_f64.astype(np.float32)


def preprocess(
    audio: np.ndarray,
    apply_dc_removal: bool = True,
    apply_normalization: bool = True,
    target_peak: float = 1.0,
) -> np.ndarray:
    """
    标准预处理流水线：DC Removal → Normalization。

    为后续音高检测模块提供标准化输入，是本模块对外暴露的核心接口。

    Parameters
    ----------
    audio : np.ndarray
        原始音频数据（来自 ``AudioRecorder.record()`` 的输出），
        dtype=float32，shape=[frames, channels] 或 [frames]。
    apply_dc_removal : bool
        是否执行直流偏移去除，默认 True。
    apply_normalization : bool
        是否执行峰值归一化，默认 True。
    target_peak : float
        归一化目标峰值，默认 1.0。

    Returns
    -------
    np.ndarray
        预处理后的音频数据，dtype=float32，shape 与输入一致。

    Examples
    --------
    >>> import numpy as np
    >>> raw = np.random.randn(16000).astype(np.float32) * 0.3 + 0.1  # 含直流偏移
    >>> clean = preprocess(raw)
    >>> abs(float(np.mean(clean))) < 0.01
    True
    >>> abs(float(np.max(np.abs(clean))) - 1.0) < 0.01
    True
    """
    result = audio  # 各子函数内部自行处理 dtype 转换

    if apply_dc_removal:
        result = remove_dc_offset(result)

    if apply_normalization:
        result = normalize(result, target_peak=target_peak)

    return result
