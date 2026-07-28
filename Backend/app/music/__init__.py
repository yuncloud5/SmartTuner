"""
SmartTuner 音乐识别模块
======================
将音高检测模块输出的频率值（Hz）转换为音乐理论表示，
包括 MIDI 音符编号、音符名称（如 A4、C#3）和音分误差（cents），
为后续调音判断提供依据。

子模块:
- note_converter : 频率 → MIDI / 音符名称 / 音分误差转换

依赖：math（标准库）
"""

from app.music.note_converter import (
    NoteInfo,
    calculate_cents_error,
    frequency_to_midi,
    frequency_to_note,
    midi_to_frequency,
    midi_to_note_name,
)

__all__ = [
    "NoteInfo",
    "frequency_to_midi",
    "midi_to_note_name",
    "midi_to_frequency",
    "calculate_cents_error",
    "frequency_to_note",
]
