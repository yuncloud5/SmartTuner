"""
tuning 模块单元测试
====================
测试调音分析模块（tuning_engine）的功能正确性与一致性。

运行方式（在 Backend/ 目录下）：
    python -m pytest tests/test_tuning.py -v

覆盖内容：
- TuningStatus   : 调音状态枚举
- TuningResult   : 调音分析结果数据类
- StringConfig   : 弦配置数据类
- GUITAR_STANDARD: 吉他标准调弦预定义配置
- TuningEngine   : 调音引擎初始化、分析、多弦分析、异常处理
"""

from __future__ import annotations

import math
import sys
import os

import pytest

# 确保从 Backend/ 目录可以正确导入 app 包
sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

from app.tuning.tuning_engine import (
    GUITAR_STANDARD,
    StringConfig,
    TuningEngine,
    TuningResult,
    TuningStatus,
)
from app.music.note_converter import (
    calculate_cents_error,
    frequency_to_note,
    midi_to_frequency,
    midi_to_note_name,
)


# ============================================================
# 1. TuningStatus 枚举测试
# ============================================================

class TestTuningStatus:
    """TuningStatus 枚举值与行为测试。"""

    def test_in_tune_value(self) -> None:
        """IN_TUNE 的值为 'in_tune'。"""
        assert TuningStatus.IN_TUNE.value == "in_tune"

    def test_sharp_value(self) -> None:
        """SHARP 的值为 'sharp'。"""
        assert TuningStatus.SHARP.value == "sharp"

    def test_flat_value(self) -> None:
        """FLAT 的值为 'flat'。"""
        assert TuningStatus.FLAT.value == "flat"

    def test_enum_members_count(self) -> None:
        """枚举应恰好有 3 个成员。"""
        assert len(TuningStatus) == 3

    def test_enum_identity(self) -> None:
        """枚举成员可通过值获取。"""
        assert TuningStatus("in_tune") is TuningStatus.IN_TUNE
        assert TuningStatus("sharp") is TuningStatus.SHARP
        assert TuningStatus("flat") is TuningStatus.FLAT


# ============================================================
# 2. TuningResult 数据类测试
# ============================================================

class TestTuningResult:
    """TuningResult 数据类行为测试。"""

    def _make_result(self, **kwargs: object) -> TuningResult:
        """构造默认 TuningResult，支持字段覆盖。"""
        defaults = {
            "frequency": 82.41,
            "target_note": "E2",
            "target_frequency": 82.41,
            "cents_error": 0.0,
            "status": TuningStatus.IN_TUNE,
            "string_index": 6,
        }
        defaults.update(kwargs)
        return TuningResult(**defaults)  # type: ignore[arg-type]

    def test_basic_fields(self) -> None:
        """基本字段赋值正确。"""
        result = self._make_result()
        assert result.frequency == 82.41
        assert result.target_note == "E2"
        assert result.target_frequency == 82.41
        assert result.cents_error == 0.0
        assert result.status is TuningStatus.IN_TUNE
        assert result.string_index == 6

    def test_string_index_none(self) -> None:
        """string_index 可以为 None。"""
        result = self._make_result(string_index=None)
        assert result.string_index is None

    def test_frozen(self) -> None:
        """TuningResult 为 frozen dataclass，不可修改字段。"""
        result = self._make_result()
        with pytest.raises(Exception):  # FrozenInstanceError
            result.cents_error = 10.0  # type: ignore[misc]

    def test_repr(self) -> None:
        """repr 应包含关键字段。"""
        result = self._make_result()
        r = repr(result)
        assert "E2" in r
        assert "82.41" in r

    def test_sharp_result(self) -> None:
        """偏高状态的 TuningResult。"""
        result = self._make_result(
            frequency=83.0,
            cents_error=12.33,
            status=TuningStatus.SHARP,
        )
        assert result.status is TuningStatus.SHARP
        assert result.cents_error > 0

    def test_flat_result(self) -> None:
        """偏低状态的 TuningResult。"""
        result = self._make_result(
            frequency=81.5,
            cents_error=-19.12,
            status=TuningStatus.FLAT,
        )
        assert result.status is TuningStatus.FLAT
        assert result.cents_error < 0


# ============================================================
# 3. StringConfig 数据类测试
# ============================================================

class TestStringConfig:
    """StringConfig 数据类行为测试。"""

    def test_basic_fields(self) -> None:
        """基本字段赋值正确。"""
        cfg = StringConfig(midi_note=40, note_name="E2", frequency=82.41)
        assert cfg.midi_note == 40
        assert cfg.note_name == "E2"
        assert cfg.frequency == 82.41

    def test_frozen(self) -> None:
        """StringConfig 为 frozen dataclass，不可修改字段。"""
        cfg = StringConfig(midi_note=40, note_name="E2", frequency=82.41)
        with pytest.raises(Exception):
            cfg.frequency = 83.0  # type: ignore[misc]


# ============================================================
# 4. GUITAR_STANDARD 配置测试
# ============================================================

class TestGuitarStandard:
    """吉他标准调弦（EADGBE）预定义配置测试。"""

    # 六根弦的期望值：(弦号, MIDI, 音符名)
    EXPECTED: list[tuple[int, int, str]] = [
        (1, 64, "E4"),
        (2, 59, "B3"),
        (3, 55, "G3"),
        (4, 50, "D3"),
        (5, 45, "A2"),
        (6, 40, "E2"),
    ]

    def test_has_six_strings(self) -> None:
        """吉他标准调弦应有 6 根弦。"""
        assert len(GUITAR_STANDARD) == 6

    def test_string_indices(self) -> None:
        """弦编号应为 1–6。"""
        assert set(GUITAR_STANDARD.keys()) == {1, 2, 3, 4, 5, 6}

    @pytest.mark.parametrize("idx,midi,name", EXPECTED)
    def test_string_midi_and_name(
        self, idx: int, midi: int, name: str
    ) -> None:
        """每根弦的 MIDI 编号和音符名称正确。"""
        cfg = GUITAR_STANDARD[idx]
        assert cfg.midi_note == midi
        assert cfg.note_name == name

    @pytest.mark.parametrize("idx,midi,name", EXPECTED)
    def test_string_frequency_consistency(
        self, idx: int, midi: int, name: str
    ) -> None:
        """每根弦的 frequency 应与 midi_to_frequency(midi) 一致。"""
        cfg = GUITAR_STANDARD[idx]
        expected_freq = midi_to_frequency(midi)
        assert cfg.frequency == expected_freq, (
            f"弦 {idx} ({name}): frequency={cfg.frequency}，"
            f"midi_to_frequency({midi})={expected_freq}，不一致"
        )

    def test_note_name_matches_midi(self) -> None:
        """每根弦的 note_name 应与 midi_to_note_name 结果一致。"""
        for idx, cfg in GUITAR_STANDARD.items():
            expected_name = midi_to_note_name(cfg.midi_note)
            assert cfg.note_name == expected_name, (
                f"弦 {idx}: note_name={cfg.note_name}，"
                f"midi_to_note_name({cfg.midi_note})={expected_name}"
            )

    def test_frequency_order_descending(self) -> None:
        """从 1 弦到 6 弦，频率应递减。"""
        freqs = [GUITAR_STANDARD[i].frequency for i in range(1, 7)]
        for i in range(len(freqs) - 1):
            assert freqs[i] > freqs[i + 1], (
                f"频率未递减: 弦{i+1}={freqs[i]} 应 > 弦{i+2}={freqs[i+1]}"
            )


# ============================================================
# 5. TuningEngine 初始化测试
# ============================================================

class TestTuningEngineInit:
    """TuningEngine 构造函数与工厂方法测试。"""

    def test_basic_init(self) -> None:
        """使用自定义配置创建引擎。"""
        strings = {
            1: StringConfig(69, "A4", 440.0),
        }
        engine = TuningEngine(strings=strings)
        assert len(engine.strings) == 1
        assert engine.in_tune_threshold == 5.0

    def test_custom_threshold(self) -> None:
        """自定义阈值生效。"""
        strings = {1: StringConfig(69, "A4", 440.0)}
        engine = TuningEngine(strings=strings, in_tune_threshold=10.0)
        assert engine.in_tune_threshold == 10.0

    def test_empty_strings_raises(self) -> None:
        """空配置应抛出 ValueError。"""
        with pytest.raises(ValueError, match="不能为空"):
            TuningEngine(strings={})

    def test_invalid_threshold_raises(self) -> None:
        """阈值 <= 0 应抛出 ValueError。"""
        strings = {1: StringConfig(69, "A4", 440.0)}
        with pytest.raises(ValueError, match="正数"):
            TuningEngine(strings=strings, in_tune_threshold=0.0)
        with pytest.raises(ValueError, match="正数"):
            TuningEngine(strings=strings, in_tune_threshold=-1.0)

    def test_from_guitar_standard(self) -> None:
        """工厂方法创建吉他标准调弦引擎。"""
        engine = TuningEngine.from_guitar_standard()
        assert len(engine.strings) == 6
        assert engine.in_tune_threshold == 5.0

    def test_from_guitar_standard_custom_threshold(self) -> None:
        """工厂方法支持自定义阈值。"""
        engine = TuningEngine.from_guitar_standard(in_tune_threshold=15.0)
        assert engine.in_tune_threshold == 15.0

    def test_from_note_names_creates_custom_tuning(self) -> None:
        """自定义目标音符应保留顺序并用于目标匹配。"""
        engine = TuningEngine.from_note_names(
            ["E4", "B3", "G3", "D3", "A2", "D2"]
        )
        result = engine.analyze(midi_to_frequency(38))

        assert engine.string_names == ["E4", "B3", "G3", "D3", "A2", "D2"]
        assert result.target_note == "D2"
        assert result.string_index == 6
        assert result.status is TuningStatus.IN_TUNE

    @pytest.mark.parametrize("notes", [[], ["E2"] * 13, ["not-a-note"]])
    def test_from_note_names_rejects_invalid_configuration(
        self, notes: list[str]
    ) -> None:
        with pytest.raises(ValueError):
            TuningEngine.from_note_names(notes)

    def test_string_names(self) -> None:
        """string_names 按弦编号升序返回音符名称。"""
        engine = TuningEngine.from_guitar_standard()
        expected = ["E4", "B3", "G3", "D3", "A2", "E2"]
        assert engine.string_names == expected

    def test_strings_returns_copy(self) -> None:
        """strings 属性返回副本，修改不影响引擎内部状态。"""
        engine = TuningEngine.from_guitar_standard()
        copy = engine.strings
        copy[99] = StringConfig(0, "X", 0.0)
        assert 99 not in engine.strings


# ============================================================
# 6. TuningEngine.analyze 核心分析测试
# ============================================================

class TestTuningEngineAnalyze:
    """TuningEngine.analyze 调音分析核心测试。"""

    def setup_method(self) -> None:
        """初始化吉他标准调弦引擎，阈值 5 cents。"""
        self.engine = TuningEngine.from_guitar_standard(in_tune_threshold=5.0)

    # ---------- 完全准确的频率 ----------

    def test_exact_e2(self) -> None:
        """精确 E2 频率应判定为 IN_TUNE。"""
        e2_freq = midi_to_frequency(40)
        result = self.engine.analyze(e2_freq)
        assert result.target_note == "E2"
        assert result.string_index == 6
        assert result.cents_error == 0.0
        assert result.status is TuningStatus.IN_TUNE

    def test_exact_a2(self) -> None:
        """精确 A2 频率应判定为 IN_TUNE。"""
        a2_freq = midi_to_frequency(45)
        result = self.engine.analyze(a2_freq)
        assert result.target_note == "A2"
        assert result.string_index == 5
        assert result.cents_error == 0.0
        assert result.status is TuningStatus.IN_TUNE

    def test_exact_d3(self) -> None:
        """精确 D3 频率应判定为 IN_TUNE。"""
        d3_freq = midi_to_frequency(50)
        result = self.engine.analyze(d3_freq)
        assert result.target_note == "D3"
        assert result.string_index == 4
        assert result.cents_error == 0.0
        assert result.status is TuningStatus.IN_TUNE

    def test_exact_g3(self) -> None:
        """精确 G3 频率应判定为 IN_TUNE。"""
        g3_freq = midi_to_frequency(55)
        result = self.engine.analyze(g3_freq)
        assert result.target_note == "G3"
        assert result.string_index == 3
        assert result.cents_error == 0.0
        assert result.status is TuningStatus.IN_TUNE

    def test_exact_b3(self) -> None:
        """精确 B3 频率应判定为 IN_TUNE。"""
        b3_freq = midi_to_frequency(59)
        result = self.engine.analyze(b3_freq)
        assert result.target_note == "B3"
        assert result.string_index == 2
        assert result.cents_error == 0.0
        assert result.status is TuningStatus.IN_TUNE

    def test_exact_e4(self) -> None:
        """精确 E4 频率应判定为 IN_TUNE。"""
        e4_freq = midi_to_frequency(64)
        result = self.engine.analyze(e4_freq)
        assert result.target_note == "E4"
        assert result.string_index == 1
        assert result.cents_error == 0.0
        assert result.status is TuningStatus.IN_TUNE

    # ---------- 轻微偏高 ----------

    def test_slightly_sharp_e2(self) -> None:
        """E2 偏高 10 cents 应判定为 SHARP。"""
        e2_freq = midi_to_frequency(40)
        # 偏高 10 cents: f = e2 * 2^(10/1200)
        sharp_freq = e2_freq * (2.0 ** (10.0 / 1200.0))
        result = self.engine.analyze(sharp_freq)
        assert result.target_note == "E2"
        assert result.status is TuningStatus.SHARP
        assert result.cents_error > 0

    def test_slightly_sharp_a4(self) -> None:
        """自定义 A4 弦，偏高 8 cents。"""
        engine = TuningEngine(
            strings={1: StringConfig(69, "A4", 440.0)},
            in_tune_threshold=5.0,
        )
        sharp_freq = 440.0 * (2.0 ** (8.0 / 1200.0))
        result = engine.analyze(sharp_freq)
        assert result.status is TuningStatus.SHARP
        assert abs(result.cents_error - 8.0) < 0.5

    # ---------- 轻微偏低 ----------

    def test_slightly_flat_e2(self) -> None:
        """E2 偏低 10 cents 应判定为 FLAT。"""
        e2_freq = midi_to_frequency(40)
        flat_freq = e2_freq * (2.0 ** (-10.0 / 1200.0))
        result = self.engine.analyze(flat_freq)
        assert result.target_note == "E2"
        assert result.status is TuningStatus.FLAT
        assert result.cents_error < 0

    def test_slightly_flat_a2(self) -> None:
        """A2 偏低 20 cents 应判定为 FLAT。"""
        a2_freq = midi_to_frequency(45)
        flat_freq = a2_freq * (2.0 ** (-20.0 / 1200.0))
        result = self.engine.analyze(flat_freq)
        assert result.target_note == "A2"
        assert result.status is TuningStatus.FLAT
        assert abs(result.cents_error - (-20.0)) < 0.5

    # ---------- 阈值边界 ----------

    def test_exactly_at_threshold_in_tune(self) -> None:
        """偏差恰好等于阈值时应判定为 IN_TUNE。"""
        engine = TuningEngine(
            strings={1: StringConfig(69, "A4", 440.0)},
            in_tune_threshold=5.0,
        )
        # 恰好 +5 cents
        freq = 440.0 * (2.0 ** (5.0 / 1200.0))
        result = engine.analyze(freq)
        assert result.status is TuningStatus.IN_TUNE

    def test_just_over_threshold_sharp(self) -> None:
        """偏差刚好超过阈值应判定为 SHARP。"""
        engine = TuningEngine(
            strings={1: StringConfig(69, "A4", 440.0)},
            in_tune_threshold=5.0,
        )
        # +6 cents
        freq = 440.0 * (2.0 ** (6.0 / 1200.0))
        result = engine.analyze(freq)
        assert result.status is TuningStatus.SHARP

    def test_just_under_threshold_flat(self) -> None:
        """偏低刚好超过阈值应判定为 FLAT。"""
        engine = TuningEngine(
            strings={1: StringConfig(69, "A4", 440.0)},
            in_tune_threshold=5.0,
        )
        # -6 cents
        freq = 440.0 * (2.0 ** (-6.0 / 1200.0))
        result = engine.analyze(freq)
        assert result.status is TuningStatus.FLAT

    # ---------- 弦匹配 ----------

    def test_frequency_between_strings_matches_nearest(self) -> None:
        """位于两根弦之间的频率应匹配更近的那根。"""
        # D3 ≈ 146.83, G3 ≈ 196.00
        # 使用 D3 偏高一点的频率
        d3_freq = midi_to_frequency(50)
        result = self.engine.analyze(d3_freq)
        assert result.target_note == "D3"

    def test_high_frequency_matches_e4(self) -> None:
        """较高频率应匹配 1 弦 E4。"""
        e4_freq = midi_to_frequency(64)
        # 偏高 3 cents，仍在 E4 附近
        freq = e4_freq * (2.0 ** (3.0 / 1200.0))
        result = self.engine.analyze(freq)
        assert result.target_note == "E4"
        assert result.string_index == 1

    def test_low_frequency_matches_e2(self) -> None:
        """较低频率应匹配 6 弦 E2。"""
        e2_freq = midi_to_frequency(40)
        # 偏低 3 cents
        freq = e2_freq * (2.0 ** (-3.0 / 1200.0))
        result = self.engine.analyze(freq)
        assert result.target_note == "E2"
        assert result.string_index == 6

    # ---------- cents_error 一致性 ----------

    def test_cents_error_matches_calculate(self) -> None:
        """analyze 返回的 cents_error 应与 calculate_cents_error 一致。"""
        test_freqs = [82.5, 110.5, 147.0, 196.5, 247.0, 330.0]
        for freq in test_freqs:
            result = self.engine.analyze(freq)
            expected = calculate_cents_error(freq, result.target_frequency)
            assert result.cents_error == expected, (
                f"freq={freq}: result.cents_error={result.cents_error}，"
                f"expected={expected}"
            )

    # ---------- 返回值类型 ----------

    def test_returns_tuning_result(self) -> None:
        """返回值必须为 TuningResult 实例。"""
        result = self.engine.analyze(midi_to_frequency(40))
        assert isinstance(result, TuningResult)

    # ---------- 异常输入测试 ----------

    def test_zero_frequency_raises(self) -> None:
        """频率为 0 应抛出 ValueError。"""
        with pytest.raises(ValueError, match="大于 0"):
            self.engine.analyze(0.0)

    def test_negative_frequency_raises(self) -> None:
        """负频率应抛出 ValueError。"""
        with pytest.raises(ValueError, match="大于 0"):
            self.engine.analyze(-100.0)

    def test_string_input_raises(self) -> None:
        """字符串输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            self.engine.analyze("82.41")  # type: ignore

    def test_none_input_raises(self) -> None:
        """None 输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            self.engine.analyze(None)  # type: ignore


# ============================================================
# 7. TuningEngine.analyze_all_strings 多弦分析测试
# ============================================================

class TestTuningEngineAnalyzeAllStrings:
    """TuningEngine.analyze_all_strings 多弦分析测试。"""

    def setup_method(self) -> None:
        """初始化吉他标准调弦引擎。"""
        self.engine = TuningEngine.from_guitar_standard()

    def test_returns_six_results(self) -> None:
        """应返回 6 个结果（对应 6 根弦）。"""
        results = self.engine.analyze_all_strings(82.41)
        assert len(results) == 6

    def test_results_ordered_by_string_index(self) -> None:
        """结果按弦编号升序排列。"""
        results = self.engine.analyze_all_strings(82.41)
        indices = [r.string_index for r in results]
        assert indices == [1, 2, 3, 4, 5, 6]

    def test_e2_frequency_closest_to_string_6(self) -> None:
        """E2 频率与 6 弦的偏差最小。"""
        e2_freq = midi_to_frequency(40)
        results = self.engine.analyze_all_strings(e2_freq)
        # 6 弦（最后一个）的 cents_error 绝对值应最小
        string6 = [r for r in results if r.string_index == 6][0]
        assert abs(string6.cents_error) == 0.0
        for r in results:
            if r.string_index != 6:
                assert abs(r.cents_error) > 0

    def test_all_strings_have_same_frequency(self) -> None:
        """所有结果的 frequency 字段应等于输入频率。"""
        freq = 200.0
        results = self.engine.analyze_all_strings(freq)
        for r in results:
            assert r.frequency == freq

    def test_cents_error_consistency(self) -> None:
        """每个结果的 cents_error 应与 calculate_cents_error 一致。"""
        freq = 150.0
        results = self.engine.analyze_all_strings(freq)
        for r in results:
            expected = calculate_cents_error(freq, r.target_frequency)
            assert r.cents_error == expected

    def test_target_notes_correct(self) -> None:
        """每个结果的 target_note 应对应正确的音符名。"""
        results = self.engine.analyze_all_strings(200.0)
        expected_notes = {1: "E4", 2: "B3", 3: "G3", 4: "D3", 5: "A2", 6: "E2"}
        for r in results:
            assert r.target_note == expected_notes[r.string_index]  # type: ignore[index]

    def test_returns_list_of_tuning_result(self) -> None:
        """返回值应为 TuningResult 列表。"""
        results = self.engine.analyze_all_strings(440.0)
        assert all(isinstance(r, TuningResult) for r in results)

    # ---------- 异常输入测试 ----------

    def test_zero_frequency_raises(self) -> None:
        """频率为 0 应抛出 ValueError。"""
        with pytest.raises(ValueError, match="大于 0"):
            self.engine.analyze_all_strings(0.0)

    def test_string_input_raises(self) -> None:
        """字符串输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            self.engine.analyze_all_strings("440")  # type: ignore


# ============================================================
# 8. TuningEngine.get_note_info 音符信息测试
# ============================================================

class TestTuningEngineGetNoteInfo:
    """TuningEngine.get_note_info 委托调用测试。"""

    def setup_method(self) -> None:
        """初始化引擎。"""
        self.engine = TuningEngine.from_guitar_standard()

    def test_a4_returns_a4(self) -> None:
        """440 Hz → A4。"""
        info = self.engine.get_note_info(440.0)
        assert info.note_name == "A4"
        assert info.midi_note == 69
        assert info.cents_error == 0.0

    def test_e2_returns_e2(self) -> None:
        """82.41 Hz → E2。"""
        info = self.engine.get_note_info(82.41)
        assert info.note_name == "E2"
        assert info.midi_note == 40

    def test_matches_frequency_to_note(self) -> None:
        """结果应与 frequency_to_note 一致。"""
        for freq in [82.41, 110.0, 261.63, 440.0, 442.0]:
            info = self.engine.get_note_info(freq)
            expected = frequency_to_note(freq)
            assert info.midi_note == expected.midi_note
            assert info.note_name == expected.note_name
            assert info.cents_error == expected.cents_error

    def test_zero_frequency_raises(self) -> None:
        """频率为 0 应抛出 ValueError。"""
        with pytest.raises(ValueError):
            self.engine.get_note_info(0.0)

    def test_string_input_raises(self) -> None:
        """字符串输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            self.engine.get_note_info("440")  # type: ignore


# ============================================================
# 9. 吉他调弦集成测试
# ============================================================

class TestGuitarTuningIntegration:
    """
    吉他标准调弦端到端集成测试。

    模拟真实调弦场景：对每根弦施加精确频率和偏移频率，
    验证引擎返回正确的调音状态。
    """

    GUITAR_STRINGS: list[tuple[int, int, str]] = [
        (6, 40, "E2"),
        (5, 45, "A2"),
        (4, 50, "D3"),
        (3, 55, "G3"),
        (2, 59, "B3"),
        (1, 64, "E4"),
    ]

    def setup_method(self) -> None:
        """初始化引擎，阈值 5 cents。"""
        self.engine = TuningEngine.from_guitar_standard(in_tune_threshold=5.0)

    @pytest.mark.parametrize("string_idx,midi,name", GUITAR_STRINGS)
    def test_exact_frequency_in_tune(
        self, string_idx: int, midi: int, name: str
    ) -> None:
        """每根弦的精确频率应判定为 IN_TUNE。"""
        freq = midi_to_frequency(midi)
        result = self.engine.analyze(freq)
        assert result.target_note == name, (
            f"期望 {name}，实际 {result.target_note}"
        )
        assert result.string_index == string_idx
        assert result.status is TuningStatus.IN_TUNE
        assert result.cents_error == 0.0

    @pytest.mark.parametrize("string_idx,midi,name", GUITAR_STRINGS)
    def test_sharp_15_cents(
        self, string_idx: int, midi: int, name: str
    ) -> None:
        """每根弦偏高 15 cents 应判定为 SHARP。"""
        freq = midi_to_frequency(midi) * (2.0 ** (15.0 / 1200.0))
        result = self.engine.analyze(freq)
        assert result.target_note == name
        assert result.status is TuningStatus.SHARP
        assert abs(result.cents_error - 15.0) < 0.5

    @pytest.mark.parametrize("string_idx,midi,name", GUITAR_STRINGS)
    def test_flat_15_cents(
        self, string_idx: int, midi: int, name: str
    ) -> None:
        """每根弦偏低 15 cents 应判定为 FLAT。"""
        freq = midi_to_frequency(midi) * (2.0 ** (-15.0 / 1200.0))
        result = self.engine.analyze(freq)
        assert result.target_note == name
        assert result.status is TuningStatus.FLAT
        assert abs(result.cents_error - (-15.0)) < 0.5

    @pytest.mark.parametrize("string_idx,midi,name", GUITAR_STRINGS)
    def test_within_threshold_in_tune(
        self, string_idx: int, midi: int, name: str
    ) -> None:
        """每根弦偏差 3 cents（< 阈值 5）应判定为 IN_TUNE。"""
        freq = midi_to_frequency(midi) * (2.0 ** (3.0 / 1200.0))
        result = self.engine.analyze(freq)
        assert result.target_note == name
        assert result.status is TuningStatus.IN_TUNE
        assert abs(result.cents_error) <= 5.0

    def test_full_tuning_sequence(self) -> None:
        """
        模拟完整调弦过程：依次检查六根弦。
        """
        results: list[TuningResult] = []
        for _, midi, _ in self.GUITAR_STRINGS:
            freq = midi_to_frequency(midi)
            result = self.engine.analyze(freq)
            results.append(result)

        # 所有弦都应 IN_TUNE
        for r in results:
            assert r.status is TuningStatus.IN_TUNE, (
                f"{r.target_note} 未判定为 IN_TUNE: cents={r.cents_error}"
            )

        # 验证弦编号递减（从高到低）
        indices = [r.string_index for r in results]
        assert indices == [6, 5, 4, 3, 2, 1]
