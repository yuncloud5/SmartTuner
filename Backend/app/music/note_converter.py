"""
音符转换模块
==============
将音高检测模块输出的频率值（Hz）转换为音乐理论中的音符表示，
并计算音分误差（cents），为调音判断提供依据。

核心功能：
- Hz → MIDI 音符编号转换
- MIDI 音符编号 → 音符名称（如 A4、C#3）
- 音分误差计算（cents error）
- 综合查询接口：一次性返回音符名称、八度、MIDI 编号和音分偏差

算法说明：
- MIDI 标准：A4 = 440 Hz 对应 MIDI 69
- MIDI 与频率的换算公式：f = 440 × 2^((n - 69) / 12)
- 音分（cent）：半音的 1/100，一个八度 = 1200 cents

职责边界：仅负责频率到音符的映射与误差计算，不包含音频采集或音高检测逻辑。

依赖：numpy（仅用于 log2 运算）
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass


# ============================================================
# 常量定义
# ============================================================

# 十二平均律音符名称（C 起始，index 0 = C）
_NOTE_NAMES: list[str] = [
    "C", "C#", "D", "D#", "E", "F",
    "F#", "G", "G#", "A", "A#", "B",
]

_NOTE_NAME_TO_INDEX: dict[str, int] = {
    note_name: index for index, note_name in enumerate(_NOTE_NAMES)
}
_FLAT_TO_SHARP: dict[str, str] = {
    "Db": "C#",
    "Eb": "D#",
    "Gb": "F#",
    "Ab": "G#",
    "Bb": "A#",
}

# 标准音 A4 的频率（Hz）
_A4_FREQ: float = 440.0

# 标准音 A4 对应的 MIDI 编号
_A4_MIDI: int = 69

# 合法 MIDI 范围
_MIDI_MIN: int = 0
_MIDI_MAX: int = 127

# 合法频率范围（对应 MIDI 0 ~ 127 的近似频率）
_FREQ_MIN: float = 8.0    # MIDI 0 ≈ 8.18 Hz，取 8.0 作为下限
_FREQ_MAX: float = 13000.0  # MIDI 127 ≈ 12543.85 Hz


# ============================================================
# 数据类
# ============================================================

@dataclass(frozen=True)
class NoteInfo:
    """
    频率对应的音符信息。

    Attributes
    ----------
    midi_note : int
        MIDI 音符编号（0–127），取最近整数。
    note_name : str
        音符名称，如 "A4"、"C#3"。
    octave : int
        八度编号（MIDI 69 = A4，octave = 4）。
    frequency : float
        原始输入频率（Hz）。
    target_frequency : float
        最近 MIDI 音符对应的标准频率（Hz）。
    cents_error : float
        输入频率与标准频率的音分偏差，正值表示偏高，负值表示偏低。
        范围：(-50, +50]。

    Examples
    --------
    >>> info = NoteInfo(
    ...     midi_note=69, note_name="A4", octave=4,
    ...     frequency=442.0, target_frequency=440.0, cents_error=7.85,
    ... )
    >>> info.note_name
    'A4'
    """

    midi_note: int
    note_name: str
    octave: int
    frequency: float
    target_frequency: float
    cents_error: float


# ============================================================
# 公开接口
# ============================================================

def frequency_to_midi(frequency: float) -> int:
    """
    将频率（Hz）转换为最近的 MIDI 音符编号。

    使用十二平均律公式：n = 69 + 12 × log2(f / 440)，
    结果四舍五入到最近的整数。

    Parameters
    ----------
    frequency : float
        输入频率（Hz），必须 > 0。

    Returns
    -------
    int
        最近的 MIDI 音符编号，范围 [0, 127]。
        超出标准 MIDI 范围的频率会被钳位到 [0, 127]。

    Raises
    ------
    TypeError
        当输入不是数值类型时抛出。
    ValueError
        当输入频率 <= 0 时抛出。

    Examples
    --------
    >>> frequency_to_midi(440.0)
    69
    >>> frequency_to_midi(261.63)  # C4
    60
    >>> frequency_to_midi(82.41)   # E2（吉他最低弦）
    40
    """
    if not isinstance(frequency, (int, float)):
        raise TypeError(
            f"frequency 必须为数值类型，当前类型: {type(frequency).__name__}"
        )
    if frequency <= 0:
        raise ValueError(f"frequency 必须大于 0，当前值: {frequency}")

    midi_float = _A4_MIDI + 12.0 * math.log2(frequency / _A4_FREQ)
    midi_note = round(midi_float)

    # 钳位到合法 MIDI 范围
    return max(_MIDI_MIN, min(_MIDI_MAX, midi_note))


def midi_to_note_name(midi_note: int) -> str:
    """
    将 MIDI 音符编号转换为音符名称字符串。

    命名规则：{音名}{八度}，如 "A4"、"C#3"、"B0"。
    八度计算公式：octave = (midi_note // 12) - 1。

    Parameters
    ----------
    midi_note : int
        MIDI 音符编号，范围 [0, 127]。

    Returns
    -------
    str
        音符名称，如 "A4"、"C#3"。

    Raises
    ------
    TypeError
        当输入不是 int 时抛出。
    ValueError
        当 midi_note 超出 [0, 127] 范围时抛出。

    Examples
    --------
    >>> midi_to_note_name(69)
    'A4'
    >>> midi_to_note_name(60)
    'C4'
    >>> midi_to_note_name(0)
    'C-1'
    >>> midi_to_note_name(127)
    'G9'
    """
    if not isinstance(midi_note, int):
        raise TypeError(
            f"midi_note 必须为 int，当前类型: {type(midi_note).__name__}"
        )
    if not (_MIDI_MIN <= midi_note <= _MIDI_MAX):
        raise ValueError(
            f"midi_note 必须在 [{_MIDI_MIN}, {_MIDI_MAX}] 范围内，"
            f"当前值: {midi_note}"
        )

    note_index = midi_note % 12
    octave = (midi_note // 12) - 1
    return f"{_NOTE_NAMES[note_index]}{octave}"


def note_name_to_midi(note_name: str) -> int:
    """将音名（如 ``\"E2\"``、``\"Bb3\"``）转换为 MIDI 编号。

    升号与降号均可使用；返回值在内部统一采用升号记法。
    """
    if not isinstance(note_name, str):
        raise TypeError(
            f"note_name 必须为 str，当前类型: {type(note_name).__name__}"
        )

    match = re.fullmatch(r"([A-Ga-g])([#b]?)(-?\d+)", note_name.strip())
    if match is None:
        raise ValueError(f"无效音名: {note_name!r}，示例: E2、C#4、Bb3")

    letter, accidental, octave_text = match.groups()
    base_name = f"{letter.upper()}{accidental}"
    canonical_name = _FLAT_TO_SHARP.get(base_name, base_name)
    if canonical_name not in _NOTE_NAME_TO_INDEX:
        raise ValueError(f"无效音名: {note_name!r}")

    midi_note = (int(octave_text) + 1) * 12 + _NOTE_NAME_TO_INDEX[canonical_name]
    if not (_MIDI_MIN <= midi_note <= _MIDI_MAX):
        raise ValueError(
            f"音名超出 MIDI 范围 (C-1 至 G9): {note_name!r}"
        )
    return midi_note


def midi_to_frequency(midi_note: int) -> float:
    """
    将 MIDI 音符编号转换为对应的标准频率（Hz）。

    公式：f = 440 × 2^((n - 69) / 12)

    Parameters
    ----------
    midi_note : int
        MIDI 音符编号，范围 [0, 127]。

    Returns
    -------
    float
        对应的标准频率（Hz），保留两位小数。

    Raises
    ------
    TypeError
        当输入不是 int 时抛出。
    ValueError
        当 midi_note 超出 [0, 127] 范围时抛出。

    Examples
    --------
    >>> midi_to_frequency(69)
    440.0
    >>> midi_to_frequency(60)  # C4
    261.63
    """
    if not isinstance(midi_note, int):
        raise TypeError(
            f"midi_note 必须为 int，当前类型: {type(midi_note).__name__}"
        )
    if not (_MIDI_MIN <= midi_note <= _MIDI_MAX):
        raise ValueError(
            f"midi_note 必须在 [{_MIDI_MIN}, {_MIDI_MAX}] 范围内，"
            f"当前值: {midi_note}"
        )

    freq = _A4_FREQ * (2.0 ** ((midi_note - _A4_MIDI) / 12.0))
    return round(freq, 2)


def calculate_cents_error(frequency: float, target_frequency: float) -> float:
    """
    计算两个频率之间的音分误差（cents）。

    公式：cents = 1200 × log2(frequency / target_frequency)

    正值表示输入频率偏高，负值表示偏低。
    在调音场景中，|cents| < 5 通常被认为"准"，
    |cents| < 25 为可接受范围。

    Parameters
    ----------
    frequency : float
        实际检测到的频率（Hz），必须 > 0。
    target_frequency : float
        目标（标准）频率（Hz），必须 > 0。

    Returns
    -------
    float
        音分误差，保留两位小数。
        正值表示偏高，负值表示偏低，0.0 表示完全准确。

    Raises
    ------
    TypeError
        当输入不是数值类型时抛出。
    ValueError
        当任意输入频率 <= 0 时抛出。

    Examples
    --------
    >>> calculate_cents_error(440.0, 440.0)
    0.0
    >>> calculate_cents_error(442.0, 440.0)  # 略偏高
    7.85
    >>> calculate_cents_error(438.0, 440.0)  # 略偏低
    -7.89
    """
    if not isinstance(frequency, (int, float)):
        raise TypeError(
            f"frequency 必须为数值类型，当前类型: {type(frequency).__name__}"
        )
    if not isinstance(target_frequency, (int, float)):
        raise TypeError(
            f"target_frequency 必须为数值类型，当前类型: {type(target_frequency).__name__}"
        )
    if frequency <= 0:
        raise ValueError(f"frequency 必须大于 0，当前值: {frequency}")
    if target_frequency <= 0:
        raise ValueError(f"target_frequency 必须大于 0，当前值: {target_frequency}")

    cents = 1200.0 * math.log2(frequency / target_frequency)
    return round(cents, 2)


def frequency_to_note(frequency: float) -> NoteInfo:
    """
    综合接口：将频率（Hz）转换为完整的音符信息。

    内部流程：
    1. frequency_to_midi：获取最近 MIDI 编号
    2. midi_to_note_name：获取音符名称
    3. midi_to_frequency：获取该 MIDI 的标准频率
    4. calculate_cents_error：计算音分偏差

    Parameters
    ----------
    frequency : float
        输入频率（Hz），必须 > 0。
        若频率超出 MIDI [0, 127] 对应范围，MIDI 编号会被钳位。

    Returns
    -------
    NoteInfo
        包含 midi_note、note_name、octave、frequency、
        target_frequency 和 cents_error 的只读数据对象。

    Raises
    ------
    TypeError
        当输入不是数值类型时抛出。
    ValueError
        当输入频率 <= 0 时抛出。

    Examples
    --------
    >>> info = frequency_to_note(440.0)
    >>> info.note_name
    'A4'
    >>> info.cents_error
    0.0

    >>> info = frequency_to_note(442.0)
    >>> info.note_name
    'A4'
    >>> info.cents_error > 0
    True

    >>> info = frequency_to_note(261.63)
    >>> info.note_name
    'C4'
    """
    if not isinstance(frequency, (int, float)):
        raise TypeError(
            f"frequency 必须为数值类型，当前类型: {type(frequency).__name__}"
        )
    if frequency <= 0:
        raise ValueError(f"frequency 必须大于 0，当前值: {frequency}")

    midi_note = frequency_to_midi(frequency)
    note_name = midi_to_note_name(midi_note)
    octave = (midi_note // 12) - 1
    target_freq = midi_to_frequency(midi_note)
    cents = calculate_cents_error(frequency, target_freq)

    return NoteInfo(
        midi_note=midi_note,
        note_name=note_name,
        octave=octave,
        frequency=frequency,
        target_frequency=target_freq,
        cents_error=cents,
    )
