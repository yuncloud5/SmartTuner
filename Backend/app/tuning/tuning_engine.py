"""
调音分析模块
============
将音高检测结果与目标调弦配置进行比对，
计算音分误差（cents）并给出调音状态判断（偏高 / 偏低 / 准确）。

核心功能：
- 接收频率值，匹配最近的目标弦/音符
- 计算与目标频率的音分偏差
- 根据阈值判断调音状态（IN_TUNE / SHARP / FLAT）
- 内置吉他标准调弦配置（EADGBE）

职责边界：仅负责调音比对与状态判断，不包含音频采集、音高检测或音符转换逻辑。

依赖：math（标准库）、app.music.note_converter
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Optional

from app.music.note_converter import (
    NoteInfo,
    calculate_cents_error,
    frequency_to_note,
    midi_to_frequency,
    midi_to_note_name,
    note_name_to_midi,
)


# ============================================================
# 枚举
# ============================================================

class TuningStatus(enum.Enum):
    """
    调音状态枚举。

    Attributes
    ----------
    IN_TUNE : str
        音高在允许误差范围内，视为准确。
    SHARP : str
        音高偏高（实际频率 > 目标频率）。
    FLAT : str
        音高偏低（实际频率 < 目标频率）。
    """

    IN_TUNE = "in_tune"
    SHARP = "sharp"
    FLAT = "flat"


# ============================================================
# 数据模型
# ============================================================

@dataclass(frozen=True)
class TuningResult:
    """
    调音分析结果（不可变）。

    Attributes
    ----------
    frequency : float
        实际检测到的频率（Hz）。
    target_note : str
        目标音符名称，如 "E2"、"A4"。
    target_frequency : float
        目标音符的标准频率（Hz）。
    cents_error : float
        音分偏差，正值表示偏高，负值表示偏低。
    status : TuningStatus
        调音状态：IN_TUNE / SHARP / FLAT。
    string_index : Optional[int]
        匹配的弦编号（1-based），未匹配到任何目标弦时为 None。

    Examples
    --------
    >>> result = TuningResult(
    ...     frequency=82.5,
    ...     target_note="E2",
    ...     target_frequency=82.41,
    ...     cents_error=1.89,
    ...     status=TuningStatus.IN_TUNE,
    ...     string_index=6,
    ... )
    >>> result.status
    <TuningStatus.IN_TUNE: 'in_tune'>
    """

    frequency: float
    target_note: str
    target_frequency: float
    cents_error: float
    status: TuningStatus
    string_index: Optional[int] = None


# ============================================================
# 调弦配置类型
# ============================================================

@dataclass(frozen=True)
class StringConfig:
    """
    单根弦的配置。

    Attributes
    ----------
    midi_note : int
        该弦对应的 MIDI 编号。
    note_name : str
        音符名称，如 "E2"。
    frequency : float
        标准频率（Hz）。
    """

    midi_note: int
    note_name: str
    frequency: float


# ============================================================
# 预定义调弦配置
# ============================================================

# 吉他标准调弦 EADGBE（从 1 弦到 6 弦，高音到低音）
# 内部存储顺序：1 弦(高音E) → 6 弦(低音E)
GUITAR_STANDARD: dict[int, StringConfig] = {
    1: StringConfig(midi_note=64, note_name="E4", frequency=midi_to_frequency(64)),
    2: StringConfig(midi_note=59, note_name="B3", frequency=midi_to_frequency(59)),
    3: StringConfig(midi_note=55, note_name="G3", frequency=midi_to_frequency(55)),
    4: StringConfig(midi_note=50, note_name="D3", frequency=midi_to_frequency(50)),
    5: StringConfig(midi_note=45, note_name="A2", frequency=midi_to_frequency(45)),
    6: StringConfig(midi_note=40, note_name="E2", frequency=midi_to_frequency(40)),
}


# ============================================================
# 调音引擎
# ============================================================

class TuningEngine:
    """
    调音分析引擎。

    接收一个目标调弦配置，将输入频率与最近的弦进行比对，
    计算音分偏差并判断调音状态。

    Parameters
    ----------
    strings : dict[int, StringConfig]
        弦配置映射，key 为弦编号（1-based），value 为 StringConfig。
    in_tune_threshold : float
        判定为"准确"的最大允许音分偏差绝对值，默认 5.0 cents。
        必须 > 0。

    Examples
    --------
    >>> engine = TuningEngine.from_guitar_standard()
    >>> result = engine.analyze(82.41)
    >>> result.target_note
    'E2'
    >>> result.status
    <TuningStatus.IN_TUNE: 'in_tune'>
    """

    def __init__(
        self,
        strings: dict[int, StringConfig],
        in_tune_threshold: float = 5.0,
    ) -> None:
        if not strings:
            raise ValueError("strings 配置不能为空")
        if in_tune_threshold <= 0:
            raise ValueError(
                f"in_tune_threshold 必须为正数，当前值: {in_tune_threshold}"
            )

        self._strings = dict(strings)
        self._in_tune_threshold = in_tune_threshold

    @classmethod
    def from_guitar_standard(cls, in_tune_threshold: float = 5.0) -> TuningEngine:
        """
        使用吉他标准调弦（EADGBE）创建调音引擎。

        Parameters
        ----------
        in_tune_threshold : float
            判定为"准确"的最大允许音分偏差，默认 5.0 cents。

        Returns
        -------
        TuningEngine
            配置了吉他标准调弦的调音引擎实例。
        """
        return cls(strings=GUITAR_STANDARD, in_tune_threshold=in_tune_threshold)

    @classmethod
    def from_note_names(
        cls,
        note_names: list[str],
        in_tune_threshold: float = 5.0,
    ) -> TuningEngine:
        """根据有序目标音符创建调音引擎。

        音符位置会映射为 1-based 的弦号/目标序号。支持 1 至 12 个
        目标，便于自定义调弦和后续扩展到其他乐器。
        """
        if not isinstance(note_names, list):
            raise TypeError("note_names 必须为音符名称列表")
        if not 1 <= len(note_names) <= 12:
            raise ValueError("目标音符数量必须在 1 到 12 之间")

        strings: dict[int, StringConfig] = {}
        for index, note_name in enumerate(note_names, start=1):
            midi_note = note_name_to_midi(note_name)
            strings[index] = StringConfig(
                midi_note=midi_note,
                note_name=midi_to_note_name(midi_note),
                frequency=midi_to_frequency(midi_note),
            )
        return cls(strings=strings, in_tune_threshold=in_tune_threshold)

    # ---------- 属性 ----------

    @property
    def strings(self) -> dict[int, StringConfig]:
        """当前弦配置（只读副本）。"""
        return dict(self._strings)

    @property
    def in_tune_threshold(self) -> float:
        """当前准确判定阈值（cents）。"""
        return self._in_tune_threshold

    @property
    def string_names(self) -> list[str]:
        """
        按弦编号升序返回所有音符名称。

        Returns
        -------
        list[str]
            音符名称列表，如 ["E2", "A2", "D3", "G3", "B3", "E4"]。
        """
        return [
            self._strings[k].note_name for k in sorted(self._strings.keys())
        ]

    # ---------- 核心方法 ----------

    def _find_nearest_string(self, frequency: float) -> tuple[int, StringConfig]:
        """
        在所有目标弦中找到与输入频率最接近的一根。

        距离度量使用音分（cents）绝对值，确保跨八度匹配合理。

        Parameters
        ----------
        frequency : float
            输入频率（Hz），必须 > 0。

        Returns
        -------
        tuple[int, StringConfig]
            (弦编号, 弦配置) 最接近的弦。
        """
        best_index: int = -1
        best_config: Optional[StringConfig] = None
        best_abs_cents: float = float("inf")

        for idx, cfg in self._strings.items():
            cents = abs(calculate_cents_error(frequency, cfg.frequency))
            if cents < best_abs_cents:
                best_abs_cents = cents
                best_index = idx
                best_config = cfg

        # best_config 不可能为 None，因为 strings 非空
        return best_index, best_config  # type: ignore[return-value]

    def analyze(self, frequency: float) -> TuningResult:
        """
        对输入频率进行调音分析。

        流程：
        1. 在目标弦配置中找到频率最接近的弦
        2. 计算音分偏差（cents）
        3. 根据阈值判断调音状态

        Parameters
        ----------
        frequency : float
            检测到的频率（Hz），必须 > 0。

        Returns
        -------
        TuningResult
            调音分析结果，包含目标音符、音分偏差和调音状态。

        Raises
        ------
        TypeError
            当输入不是数值类型时抛出。
        ValueError
            当输入频率 <= 0 时抛出。
        """
        if not isinstance(frequency, (int, float)):
            raise TypeError(
                f"frequency 必须为数值类型，当前类型: {type(frequency).__name__}"
            )
        if frequency <= 0:
            raise ValueError(f"frequency 必须大于 0，当前值: {frequency}")

        # 找最近弦
        string_idx, string_cfg = self._find_nearest_string(frequency)

        # 计算音分偏差
        cents = calculate_cents_error(frequency, string_cfg.frequency)

        # 判断状态
        if abs(cents) <= self._in_tune_threshold:
            status = TuningStatus.IN_TUNE
        elif cents > 0:
            status = TuningStatus.SHARP
        else:
            status = TuningStatus.FLAT

        return TuningResult(
            frequency=frequency,
            target_note=string_cfg.note_name,
            target_frequency=string_cfg.frequency,
            cents_error=cents,
            status=status,
            string_index=string_idx,
        )

    def analyze_all_strings(self, frequency: float) -> list[TuningResult]:
        """
        将输入频率与所有弦逐一比对，返回每根弦的分析结果。

        适用于需要同时查看对所有弦偏差的场景。

        Parameters
        ----------
        frequency : float
            检测到的频率（Hz），必须 > 0。

        Returns
        -------
        list[TuningResult]
            按弦编号升序排列的分析结果列表。

        Raises
        ------
        TypeError
            当输入不是数值类型时抛出。
        ValueError
            当输入频率 <= 0 时抛出。
        """
        if not isinstance(frequency, (int, float)):
            raise TypeError(
                f"frequency 必须为数值类型，当前类型: {type(frequency).__name__}"
            )
        if frequency <= 0:
            raise ValueError(f"frequency 必须大于 0，当前值: {frequency}")

        results: list[TuningResult] = []
        for idx in sorted(self._strings.keys()):
            cfg = self._strings[idx]
            cents = calculate_cents_error(frequency, cfg.frequency)

            if abs(cents) <= self._in_tune_threshold:
                status = TuningStatus.IN_TUNE
            elif cents > 0:
                status = TuningStatus.SHARP
            else:
                status = TuningStatus.FLAT

            results.append(
                TuningResult(
                    frequency=frequency,
                    target_note=cfg.note_name,
                    target_frequency=cfg.frequency,
                    cents_error=cents,
                    status=status,
                    string_index=idx,
                )
            )

        return results

    def get_note_info(self, frequency: float) -> NoteInfo:
        """
        获取输入频率对应的最近音符信息（委托给 music 模块）。

        此方法不依赖目标弦配置，仅做频率到最近十二平均律音符的映射。

        Parameters
        ----------
        frequency : float
            输入频率（Hz），必须 > 0。

        Returns
        -------
        NoteInfo
            最近音符的详细信息。

        Raises
        ------
        TypeError
            当输入不是数值类型时抛出。
        ValueError
            当输入频率 <= 0 时抛出。
        """
        return frequency_to_note(frequency)
