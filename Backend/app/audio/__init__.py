"""
SmartTuner 音频模块
==================
负责系统音频采集（麦克风输入）与基础音频预处理，
为后续音高检测（pitch detection）模块提供标准化的数字音频信号。

子模块:
- audio_recorder : 麦克风实时音频采集，返回 numpy PCM 数据
- preprocess     : 原始音频基础预处理（去直流偏移、归一化）

浏览器产品链把 PCM 通过 WebSocket 发送到后端，并不使用本机 PortAudio。
因此 ``AudioRecorder`` 采用惰性导入：只有显式访问该可选类时才加载
``sounddevice``，避免服务启动被本机音频驱动或可选依赖阻塞。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.audio.preprocess import remove_dc_offset, normalize, preprocess

if TYPE_CHECKING:
    from app.audio.audio_recorder import AudioRecorder


def __getattr__(name: str) -> Any:
    """Load the optional native recorder only when a caller requests it."""
    if name == "AudioRecorder":
        from app.audio.audio_recorder import AudioRecorder

        return AudioRecorder
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "AudioRecorder",
    "remove_dc_offset",
    "normalize",
    "preprocess",
]
