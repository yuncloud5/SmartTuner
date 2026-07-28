"""
SmartTuner 音频模块
==================
负责系统音频采集（麦克风输入）与基础音频预处理，
为后续音高检测（pitch detection）模块提供标准化的数字音频信号。

子模块:
- audio_recorder : 麦克风实时音频采集，返回 numpy PCM 数据
- preprocess     : 原始音频基础预处理（去直流偏移、归一化）
"""

from app.audio.audio_recorder import AudioRecorder
from app.audio.preprocess import remove_dc_offset, normalize, preprocess

__all__ = [
    "AudioRecorder",
    "remove_dc_offset",
    "normalize",
    "preprocess",
]
