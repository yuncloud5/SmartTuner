"""
music 模块单元测试
==================
测试 note_converter 子模块的功能正确性与格式一致性。

运行方式（在 Backend/ 目录下）：
    python -m pytest tests/test_music.py -v

覆盖内容：
- frequency_to_midi    : Hz → MIDI 编号转换
- midi_to_note_name    : MIDI 编号 → 音符名称
- midi_to_frequency    : MIDI 编号 → 标准频率
- calculate_cents_error: 两频率之间的音分误差
- frequency_to_note    : 综合接口（Hz → NoteInfo）
"""

from __future__ import annotations

import math
import sys
import os

import pytest

# 确保从 Backend/ 目录可以正确导入 app 包
sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

from app.music.note_converter import (
    NoteInfo,
    calculate_cents_error,
    frequency_to_midi,
    frequency_to_note,
    midi_to_frequency,
    midi_to_note_name,
    note_name_to_midi,
)


# ============================================================
# 1. frequency_to_midi 测试
# ============================================================

class TestFrequencyToMidi:
    """frequency_to_midi 功能与边界测试。"""

    # ---------- 标准音符测试 ----------

    def test_a4_440hz(self) -> None:
        """A4 = 440 Hz → MIDI 69。"""
        assert frequency_to_midi(440.0) == 69

    def test_c4_middle_c(self) -> None:
        """C4（中央 C）≈ 261.63 Hz → MIDI 60。"""
        assert frequency_to_midi(261.63) == 60

    def test_e2_guitar_low_e(self) -> None:
        """E2（吉他最低弦）≈ 82.41 Hz → MIDI 40。"""
        assert frequency_to_midi(82.41) == 40

    def test_e4_guitar_high_e(self) -> None:
        """E4（吉他最高弦）≈ 329.63 Hz → MIDI 64。"""
        assert frequency_to_midi(329.63) == 64

    def test_c5(self) -> None:
        """C5 ≈ 523.25 Hz → MIDI 72。"""
        assert frequency_to_midi(523.25) == 72

    def test_a3_220hz(self) -> None:
        """A3 = 220 Hz → MIDI 57。"""
        assert frequency_to_midi(220.0) == 57

    def test_a5_880hz(self) -> None:
        """A5 = 880 Hz → MIDI 81。"""
        assert frequency_to_midi(880.0) == 81

    # ---------- 边界与钳位测试 ----------

    def test_very_low_frequency_clamps_to_0(self) -> None:
        """极低频率（如 1 Hz）应被钳位到 MIDI 0。"""
        assert frequency_to_midi(1.0) == 0

    def test_very_high_frequency_clamps_to_127(self) -> None:
        """极高频率（如 20000 Hz）应被钳位到 MIDI 127。"""
        assert frequency_to_midi(20000.0) == 127

    def test_midi_0_boundary(self) -> None:
        """约 8.18 Hz（MIDI 0 的标准频率）应返回 0。"""
        assert frequency_to_midi(8.18) == 0

    def test_midi_127_boundary(self) -> None:
        """约 12543.85 Hz（MIDI 127 的标准频率）应返回 127。"""
        assert frequency_to_midi(12543.85) == 127

    # ---------- 异常输入测试 ----------

    def test_zero_frequency_raises(self) -> None:
        """频率为 0 应抛出 ValueError。"""
        with pytest.raises(ValueError, match="大于 0"):
            frequency_to_midi(0.0)

    def test_negative_frequency_raises(self) -> None:
        """负频率应抛出 ValueError。"""
        with pytest.raises(ValueError, match="大于 0"):
            frequency_to_midi(-440.0)

    def test_string_input_raises(self) -> None:
        """字符串输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            frequency_to_midi("440")  # type: ignore

    def test_none_input_raises(self) -> None:
        """None 输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            frequency_to_midi(None)  # type: ignore

    # ---------- 类型测试 ----------

    def test_returns_int(self) -> None:
        """返回值必须为 int 类型。"""
        result = frequency_to_midi(440.0)
        assert isinstance(result, int)


# ============================================================
# 2. midi_to_note_name 测试
# ============================================================

class TestMidiToNoteName:
    """midi_to_note_name 功能与边界测试。"""

    # ---------- 标准音符名称测试 ----------

    def test_a4(self) -> None:
        """MIDI 69 → 'A4'。"""
        assert midi_to_note_name(69) == "A4"

    def test_c4_middle_c(self) -> None:
        """MIDI 60 → 'C4'（中央 C）。"""
        assert midi_to_note_name(60) == "C4"

    def test_c_minus_one(self) -> None:
        """MIDI 0 → 'C-1'（最低音符）。"""
        assert midi_to_note_name(0) == "C-1"

    def test_g9(self) -> None:
        """MIDI 127 → 'G9'（最高音符）。"""
        assert midi_to_note_name(127) == "G9"

    def test_sharp_note(self) -> None:
        """MIDI 61 → 'C#4'。"""
        assert midi_to_note_name(61) == "C#4"

    def test_b3(self) -> None:
        """MIDI 59 → 'B3'。"""
        assert midi_to_note_name(59) == "B3"

    def test_e2(self) -> None:
        """MIDI 40 → 'E2'。"""
        assert midi_to_note_name(40) == "E2"

    def test_all_note_names_cycle(self) -> None:
        """MIDI 60–71 应覆盖所有 12 个音名（一个八度）。"""
        expected = [
            "C4", "C#4", "D4", "D#4", "E4", "F4",
            "F#4", "G4", "G#4", "A4", "A#4", "B4",
        ]
        for midi, name in enumerate(expected, start=60):
            assert midi_to_note_name(midi) == name, f"MIDI {midi} 应为 {name}"

    # ---------- 边界与异常测试 ----------

    def test_out_of_range_negative_raises(self) -> None:
        """midi_note < 0 应抛出 ValueError。"""
        with pytest.raises(ValueError, match="范围"):
            midi_to_note_name(-1)

    def test_out_of_range_high_raises(self) -> None:
        """midi_note > 127 应抛出 ValueError。"""
        with pytest.raises(ValueError, match="范围"):
            midi_to_note_name(128)

    def test_float_input_raises(self) -> None:
        """float 输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            midi_to_note_name(69.0)  # type: ignore

    def test_string_input_raises(self) -> None:
        """字符串输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            midi_to_note_name("69")  # type: ignore

    # ---------- 类型测试 ----------

    def test_returns_str(self) -> None:
        """返回值必须为 str 类型。"""
        result = midi_to_note_name(69)
        assert isinstance(result, str)


# ============================================================
# 3. note_name_to_midi 测试
# ============================================================

class TestNoteNameToMidi:
    """note_name_to_midi 支持自定义调弦时的音名解析。"""

    @pytest.mark.parametrize(
        ("note_name", "expected"),
        [("E2", 40), ("C#4", 61), ("Bb3", 58), (" c4 ", 60)],
    )
    def test_valid_note_names(self, note_name: str, expected: int) -> None:
        assert note_name_to_midi(note_name) == expected

    @pytest.mark.parametrize("note_name", ["H2", "E", "C##4", "C10"])
    def test_invalid_note_names_raise(self, note_name: str) -> None:
        with pytest.raises(ValueError):
            note_name_to_midi(note_name)


# ============================================================
# 3. midi_to_frequency 测试
# ============================================================

class TestMidiToFrequency:
    """midi_to_frequency 功能与一致性测试。"""

    def test_a4(self) -> None:
        """MIDI 69 → 440.0 Hz。"""
        assert midi_to_frequency(69) == 440.0

    def test_c4(self) -> None:
        """MIDI 60 → 261.63 Hz（中央 C）。"""
        assert midi_to_frequency(60) == 261.63

    def test_a3_octave_down(self) -> None:
        """MIDI 57（A3）→ 220.0 Hz（低八度）。"""
        assert midi_to_frequency(57) == 220.0

    def test_a5_octave_up(self) -> None:
        """MIDI 81（A5）→ 880.0 Hz（高八度）。"""
        assert midi_to_frequency(81) == 880.0

    def test_midi_0(self) -> None:
        """MIDI 0 的频率应约为 8.18 Hz。"""
        freq = midi_to_frequency(0)
        assert abs(freq - 8.18) < 0.01, f"MIDI 0 频率异常: {freq}"

    def test_midi_127(self) -> None:
        """MIDI 127 的频率应约为 12543.85 Hz。"""
        freq = midi_to_frequency(127)
        assert abs(freq - 12543.85) < 1.0, f"MIDI 127 频率异常: {freq}"

    def test_round_trip_midi_freq_midi(self) -> None:
        """MIDI → 频率 → MIDI 应保持往返一致（针对标准音符）。"""
        for midi in [40, 48, 57, 60, 64, 69, 72, 81]:
            freq = midi_to_frequency(midi)
            recovered = frequency_to_midi(freq)
            assert recovered == midi, (
                f"MIDI {midi} → {freq} Hz → MIDI {recovered}，往返不一致"
            )

    # ---------- 异常输入测试 ----------

    def test_out_of_range_raises(self) -> None:
        """超出 [0, 127] 应抛出 ValueError。"""
        with pytest.raises(ValueError):
            midi_to_frequency(-1)
        with pytest.raises(ValueError):
            midi_to_frequency(128)

    def test_float_input_raises(self) -> None:
        """float 输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            midi_to_frequency(69.0)  # type: ignore

    # ---------- 类型测试 ----------

    def test_returns_float(self) -> None:
        """返回值必须为 float 类型。"""
        result = midi_to_frequency(69)
        assert isinstance(result, float)


# ============================================================
# 4. calculate_cents_error 测试
# ============================================================

class TestCalculateCentsError:
    """calculate_cents_error 功能与精度测试。"""

    # ---------- 基本功能测试 ----------

    def test_same_frequency_zero_cents(self) -> None:
        """相同频率应返回 0.0 cents。"""
        assert calculate_cents_error(440.0, 440.0) == 0.0

    def test_slightly_sharp(self) -> None:
        """442 Hz vs 440 Hz → 正偏差（偏高）。"""
        cents = calculate_cents_error(442.0, 440.0)
        assert cents > 0, f"偏高时应为正值，实际: {cents}"
        assert abs(cents - 7.85) < 0.1, f"偏差值异常: {cents}"

    def test_slightly_flat(self) -> None:
        """438 Hz vs 440 Hz → 负偏差（偏低）。"""
        cents = calculate_cents_error(438.0, 440.0)
        assert cents < 0, f"偏低时应为负值，实际: {cents}"
        assert abs(cents - (-7.89)) < 0.1, f"偏差值异常: {cents}"

    def test_one_semitone_up(self) -> None:
        """升高一个半音应为 +100 cents。"""
        # A4 = 440, A#4 ≈ 466.16
        cents = calculate_cents_error(466.16, 440.0)
        assert abs(cents - 100.0) < 1.0, f"一个半音偏差异常: {cents}"

    def test_one_semitone_down(self) -> None:
        """降低一个半音应为 -100 cents。"""
        # A4 = 440, G#4 ≈ 415.30
        cents = calculate_cents_error(415.30, 440.0)
        assert abs(cents - (-100.0)) < 1.0, f"一个半音偏差异常: {cents}"

    def test_one_octave_up(self) -> None:
        """升高一个八度应为 +1200 cents。"""
        cents = calculate_cents_error(880.0, 440.0)
        assert abs(cents - 1200.0) < 0.01, f"八度偏差异常: {cents}"

    def test_one_octave_down(self) -> None:
        """降低一个八度应为 -1200 cents。"""
        cents = calculate_cents_error(220.0, 440.0)
        assert abs(cents - (-1200.0)) < 0.01, f"八度偏差异常: {cents}"

    def test_perfect_fifth(self) -> None:
        """纯五度（A4 → E5）应约为 +700 cents。"""
        # E5 ≈ 659.26 Hz，A4 = 440 Hz
        cents = calculate_cents_error(659.26, 440.0)
        assert abs(cents - 700.0) < 5.0, f"纯五度偏差异常: {cents}"

    # ---------- 对称性测试 ----------

    def test_symmetry(self) -> None:
        """cents(f1, f2) + cents(f2, f1) 应约为 0。"""
        c1 = calculate_cents_error(442.0, 440.0)
        c2 = calculate_cents_error(440.0, 442.0)
        assert abs(c1 + c2) < 0.01, f"对称性偏差: {c1} + {c2} = {c1 + c2}"

    # ---------- 类型与返回值测试 ----------

    def test_returns_float(self) -> None:
        """返回值必须为 float。"""
        result = calculate_cents_error(440.0, 440.0)
        assert isinstance(result, float)

    def test_int_input_accepted(self) -> None:
        """整数输入应正常接受。"""
        cents = calculate_cents_error(440, 440)
        assert cents == 0.0

    # ---------- 异常输入测试 ----------

    def test_zero_frequency_raises(self) -> None:
        """频率为 0 应抛出 ValueError。"""
        with pytest.raises(ValueError, match="大于 0"):
            calculate_cents_error(0.0, 440.0)
        with pytest.raises(ValueError, match="大于 0"):
            calculate_cents_error(440.0, 0.0)

    def test_negative_frequency_raises(self) -> None:
        """负频率应抛出 ValueError。"""
        with pytest.raises(ValueError, match="大于 0"):
            calculate_cents_error(-440.0, 440.0)
        with pytest.raises(ValueError, match="大于 0"):
            calculate_cents_error(440.0, -440.0)

    def test_string_input_raises(self) -> None:
        """字符串输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            calculate_cents_error("440", 440.0)  # type: ignore
        with pytest.raises(TypeError):
            calculate_cents_error(440.0, "440")  # type: ignore

    def test_none_input_raises(self) -> None:
        """None 输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            calculate_cents_error(None, 440.0)  # type: ignore


# ============================================================
# 5. frequency_to_note（综合接口）测试
# ============================================================

class TestFrequencyToNote:
    """frequency_to_note 综合接口测试。"""

    # ---------- 标准音符测试 ----------

    def test_a4_exact(self) -> None:
        """440 Hz → A4，cents = 0。"""
        info = frequency_to_note(440.0)
        assert isinstance(info, NoteInfo)
        assert info.note_name == "A4"
        assert info.midi_note == 69
        assert info.octave == 4
        assert info.frequency == 440.0
        assert info.target_frequency == 440.0
        assert info.cents_error == 0.0

    def test_c4_middle_c(self) -> None:
        """261.63 Hz → C4。"""
        info = frequency_to_note(261.63)
        assert info.note_name == "C4"
        assert info.midi_note == 60
        assert abs(info.cents_error) < 1.0

    def test_e2_guitar_low_e(self) -> None:
        """82.41 Hz → E2（吉他最低弦）。"""
        info = frequency_to_note(82.41)
        assert info.note_name == "E2"
        assert info.midi_note == 40

    def test_a4_slightly_sharp(self) -> None:
        """442 Hz → A4，cents > 0（偏高）。"""
        info = frequency_to_note(442.0)
        assert info.note_name == "A4"
        assert info.cents_error > 0
        assert info.cents_error < 50  # 偏差不到半个半音

    def test_a4_slightly_flat(self) -> None:
        """438 Hz → A4，cents < 0（偏低）。"""
        info = frequency_to_note(438.0)
        assert info.note_name == "A4"
        assert info.cents_error < 0
        assert info.cents_error > -50

    def test_sharp_note(self) -> None:
        """466.16 Hz → A#4。"""
        info = frequency_to_note(466.16)
        assert info.note_name == "A#4"
        assert info.midi_note == 70

    # ---------- NoteInfo 属性一致性测试 ----------

    def test_octave_consistency(self) -> None:
        """octave 应与 note_name 中的八度数字一致。"""
        for freq in [440.0, 261.63, 82.41, 880.0, 523.25]:
            info = frequency_to_note(freq)
            # note_name 中的数字部分应与 octave 字段一致
            name_octave_str = info.note_name.lstrip("CDEFGAB#")
            # 处理负八度（如 C-1）
            assert int(name_octave_str) == info.octave, (
                f"{info.note_name} octave 字段 {info.octave} 与名称不一致"
            )

    def test_target_frequency_matches_midi(self) -> None:
        """target_frequency 应与 midi_to_frequency(midi_note) 一致。"""
        for freq in [440.0, 261.63, 82.41, 329.63, 523.25]:
            info = frequency_to_note(freq)
            expected_target = midi_to_frequency(info.midi_note)
            assert info.target_frequency == expected_target, (
                f"target_frequency {info.target_frequency} 与 "
                f"midi_to_frequency({info.midi_note})={expected_target} 不一致"
            )

    def test_cents_error_consistency(self) -> None:
        """cents_error 应与 calculate_cents_error 计算结果一致。"""
        for freq in [440.0, 442.0, 438.0, 261.63, 82.41]:
            info = frequency_to_note(freq)
            expected_cents = calculate_cents_error(freq, info.target_frequency)
            assert info.cents_error == expected_cents, (
                f"cents_error {info.cents_error} 与 "
                f"calculate_cents_error({freq}, {info.target_frequency})={expected_cents} 不一致"
            )

    def test_cents_within_half_semitone(self) -> None:
        """任何频率的 cents_error 绝对值不应超过 50（半个半音）。"""
        test_freqs = [
            100.0, 200.0, 300.0, 400.0, 500.0, 600.0,
            700.0, 800.0, 1000.0, 2000.0, 4000.0,
        ]
        for freq in test_freqs:
            info = frequency_to_note(freq)
            assert abs(info.cents_error) <= 50.0 + 0.01, (
                f"{freq} Hz → cents_error={info.cents_error}，超出半半音范围"
            )

    # ---------- NoteInfo 数据类测试 ----------

    def test_noteinfo_is_frozen(self) -> None:
        """NoteInfo 必须为 frozen dataclass（不可变）。"""
        info = frequency_to_note(440.0)
        with pytest.raises(Exception):  # FrozenInstanceError
            info.cents_error = 10.0  # type: ignore[misc]

    def test_noteinfo_repr(self) -> None:
        """NoteInfo 的 repr 应包含关键字段。"""
        info = frequency_to_note(440.0)
        r = repr(info)
        assert "A4" in r
        assert "69" in r

    # ---------- 异常输入测试 ----------

    def test_zero_frequency_raises(self) -> None:
        """频率为 0 应抛出 ValueError。"""
        with pytest.raises(ValueError, match="大于 0"):
            frequency_to_note(0.0)

    def test_negative_frequency_raises(self) -> None:
        """负频率应抛出 ValueError。"""
        with pytest.raises(ValueError, match="大于 0"):
            frequency_to_note(-100.0)

    def test_string_input_raises(self) -> None:
        """字符串输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            frequency_to_note("440")  # type: ignore

    def test_none_input_raises(self) -> None:
        """None 输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            frequency_to_note(None)  # type: ignore

    def test_returns_noteinfo(self) -> None:
        """返回值必须为 NoteInfo 实例。"""
        info = frequency_to_note(440.0)
        assert isinstance(info, NoteInfo)


# ============================================================
# 6. 吉他标准调音集成测试
# ============================================================

class TestGuitarStandardTuning:
    """
    吉他标准调音（EADGBE）集成测试。

    验证 frequency_to_note 在实际乐器场景中的正确性。
    吉他六根弦的标准频率（从低到高）：
    - E2 ≈ 82.41 Hz
    - A2 ≈ 110.00 Hz
    - D3 ≈ 146.83 Hz
    - G3 ≈ 196.00 Hz
    - B3 ≈ 246.94 Hz
    - E4 ≈ 329.63 Hz
    """

    GUITAR_STRINGS: list[tuple[float, str, int]] = [
        (82.41, "E2", 40),
        (110.00, "A2", 45),
        (146.83, "D3", 50),
        (196.00, "G3", 55),
        (246.94, "B3", 59),
        (329.63, "E4", 64),
    ]

    @pytest.mark.parametrize("freq,expected_name,expected_midi", GUITAR_STRINGS)
    def test_guitar_string_note(
        self, freq: float, expected_name: str, expected_midi: int
    ) -> None:
        """验证每根吉他弦的音符识别结果。"""
        info = frequency_to_note(freq)
        assert info.note_name == expected_name, (
            f"{freq} Hz 期望 {expected_name}，实际 {info.note_name}"
        )
        assert info.midi_note == expected_midi, (
            f"{freq} Hz 期望 MIDI {expected_midi}，实际 {info.midi_note}"
        )
        assert abs(info.cents_error) < 2.0, (
            f"{freq} Hz ({expected_name}) cents 偏差过大: {info.cents_error}"
        )
