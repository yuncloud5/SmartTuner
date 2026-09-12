"""
realtime 模块单元测试
=====================
测试 AudioBuffer 环形缓冲区和 RealTimeTuner 实时调音控制器的功能正确性。

运行方式（在 Backend/ 目录下）：
    python -m pytest tests/test_realtime.py -v

覆盖内容：
- AudioBuffer     : 初始化、写入/读取、环形覆盖、滑动窗口、重置、线程安全
- RealTimeTuner   : 完整流水线、静音处理、异常输入、音符信息接口
"""

from __future__ import annotations

import sys
import os
import threading

import numpy as np
import pytest

# 确保从 Backend/ 目录可以正确导入 app 包
sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

from app.realtime.buffer import AudioBuffer
from app.realtime.tuner import RealTimeTuner
from app.tuning.tuning_engine import TuningEngine, TuningResult, TuningStatus


# ============================================================
# 辅助工具
# ============================================================

def _make_sine(
    freq: float = 440.0,
    duration: float = 1.0,
    sample_rate: int = 16000,
    amplitude: float = 0.8,
) -> np.ndarray:
    """生成单声道正弦波，shape=[frames]，dtype=float32。"""
    frames = int(sample_rate * duration)
    t = np.linspace(0, duration, frames, endpoint=False, dtype=np.float64)
    return (amplitude * np.sin(2 * np.pi * freq * t)).astype(np.float32)


# ============================================================
# 1. AudioBuffer 初始化测试
# ============================================================

class TestAudioBufferInit:
    """AudioBuffer 构造参数与初始状态测试。"""

    def test_default_init(self) -> None:
        """默认参数初始化。"""
        buf = AudioBuffer(max_size=4096)
        assert buf.max_size == 4096
        assert buf.channels == 1
        assert buf.available == 0
        assert not buf.filled

    def test_custom_channels(self) -> None:
        """自定义声道数。"""
        buf = AudioBuffer(max_size=2048, channels=2)
        assert buf.channels == 2

    def test_invalid_max_size_zero(self) -> None:
        """max_size <= 0 应抛出 ValueError。"""
        with pytest.raises(ValueError, match="max_size"):
            AudioBuffer(max_size=0)

    def test_invalid_max_size_negative(self) -> None:
        """负数 max_size 应抛出 ValueError。"""
        with pytest.raises(ValueError, match="max_size"):
            AudioBuffer(max_size=-100)

    def test_invalid_channels(self) -> None:
        """channels <= 0 应抛出 ValueError。"""
        with pytest.raises(ValueError, match="channels"):
            AudioBuffer(max_size=1024, channels=0)


# ============================================================
# 2. AudioBuffer 写入 / 读取测试
# ============================================================

class TestAudioBufferWriteRead:
    """AudioBuffer 基本读写功能测试。"""

    def test_write_and_read_mono(self) -> None:
        """单声道写入后读取，数据应一致。"""
        buf = AudioBuffer(max_size=4096)
        data = np.arange(100, dtype=np.float32)
        buf.write(data)

        result = buf.read()
        assert result.shape == (100,)
        np.testing.assert_array_equal(result, data)

    def test_write_multiple_chunks(self) -> None:
        """多次写入后读取，数据应按顺序拼接。"""
        buf = AudioBuffer(max_size=4096)
        chunk1 = np.ones(100, dtype=np.float32)
        chunk2 = np.ones(100, dtype=np.float32) * 2.0
        buf.write(chunk1)
        buf.write(chunk2)

        result = buf.read()
        assert result.shape == (200,)
        np.testing.assert_array_equal(result[:100], chunk1)
        np.testing.assert_array_equal(result[100:], chunk2)

    def test_read_empty_returns_empty(self) -> None:
        """空缓冲区读取应返回空数组。"""
        buf = AudioBuffer(max_size=4096)
        result = buf.read()
        assert result.shape == (0,)
        assert result.dtype == np.float32

    def test_available_count(self) -> None:
        """available 应反映已写入的采样数（不超过 max_size）。"""
        buf = AudioBuffer(max_size=4096)
        assert buf.available == 0
        buf.write(np.zeros(500, dtype=np.float32))
        assert buf.available == 500
        buf.write(np.zeros(300, dtype=np.float32))
        assert buf.available == 800

    def test_filled_flag(self) -> None:
        """写入量 >= max_size 时 filled 应为 True。"""
        buf = AudioBuffer(max_size=100)
        assert not buf.filled
        buf.write(np.zeros(100, dtype=np.float32))
        assert buf.filled

    def test_write_empty_array(self) -> None:
        """写入空数组应不影响缓冲区。"""
        buf = AudioBuffer(max_size=100)
        buf.write(np.array([], dtype=np.float32))
        assert buf.available == 0

    def test_read_returns_copy(self) -> None:
        """read 返回副本，修改不影响缓冲区。"""
        buf = AudioBuffer(max_size=100)
        data = np.ones(50, dtype=np.float32)
        buf.write(data)

        result = buf.read()
        result[:] = 0.0

        result2 = buf.read()
        np.testing.assert_array_equal(result2, data)

    def test_output_dtype_float32(self) -> None:
        """读取输出必须为 float32。"""
        buf = AudioBuffer(max_size=100)
        buf.write(np.ones(50, dtype=np.float32))
        assert buf.read().dtype == np.float32

    def test_2d_mono_write_read(self) -> None:
        """二维单声道 [frames, 1] 写入后读取，单声道缓冲区输出为 1D。"""
        buf = AudioBuffer(max_size=4096)
        data = np.arange(100, dtype=np.float32).reshape(-1, 1)
        buf.write(data)

        result = buf.read()
        # 单声道缓冲区内部存 1D，输出也是 1D
        assert result.shape == (100,)
        np.testing.assert_array_equal(result, data.ravel())


# ============================================================
# 3. AudioBuffer 环形覆盖测试
# ============================================================

class TestAudioBufferRingOverwrite:
    """AudioBuffer 环形缓冲区覆盖行为测试。"""

    def test_overwrite_old_data(self) -> None:
        """写入量超过 max_size 时，旧数据应被覆盖。"""
        buf = AudioBuffer(max_size=100)

        # 写入 150 个采样（0~149）
        data = np.arange(150, dtype=np.float32)
        buf.write(data)

        result = buf.read()
        # 应该只保留最后 100 个采样（50~149）
        assert result.shape == (100,)
        expected = np.arange(50, 150, dtype=np.float32)
        np.testing.assert_array_almost_equal(result, expected)

    def test_exact_fill(self) -> None:
        """写入量恰好等于 max_size 时应完整保留。"""
        buf = AudioBuffer(max_size=100)
        data = np.arange(100, dtype=np.float32)
        buf.write(data)

        result = buf.read()
        np.testing.assert_array_equal(result, data)

    def test_multiple_overwrites(self) -> None:
        """多次覆盖后数据一致性。"""
        buf = AudioBuffer(max_size=100)

        # 写入 300 个采样
        data = np.arange(300, dtype=np.float32)
        buf.write(data)

        result = buf.read()
        # 最后 100 个：200~299
        expected = np.arange(200, 300, dtype=np.float32)
        np.testing.assert_array_almost_equal(result, expected)


# ============================================================
# 4. AudioBuffer 滑动窗口测试
# ============================================================

class TestAudioBufferReadWindow:
    """AudioBuffer.read_window 滑动窗口接口测试。"""

    def test_read_window_full(self) -> None:
        """数据充足时返回指定长度的最近数据。"""
        buf = AudioBuffer(max_size=4096)
        data = np.arange(500, dtype=np.float32)
        buf.write(data)

        window = buf.read_window(window_size=200)
        assert window.shape == (200,)
        # 应为最后 200 个：300~499
        expected = np.arange(300, 500, dtype=np.float32)
        np.testing.assert_array_equal(window, expected)

    def test_read_window_insufficient_data(self) -> None:
        """数据不足时返回全部可用数据。"""
        buf = AudioBuffer(max_size=4096)
        data = np.arange(50, dtype=np.float32)
        buf.write(data)

        window = buf.read_window(window_size=200)
        assert window.shape == (50,)
        np.testing.assert_array_equal(window, data)

    def test_read_window_invalid_size(self) -> None:
        """window_size <= 0 应抛出 ValueError。"""
        buf = AudioBuffer(max_size=100)
        with pytest.raises(ValueError, match="window_size"):
            buf.read_window(window_size=0)

    def test_read_window_with_overwrite(self) -> None:
        """覆盖后读取滑动窗口。"""
        buf = AudioBuffer(max_size=100)
        data = np.arange(200, dtype=np.float32)
        buf.write(data)

        window = buf.read_window(window_size=50)
        # 最后 50 个：150~199
        expected = np.arange(150, 200, dtype=np.float32)
        np.testing.assert_array_almost_equal(window, expected)


# ============================================================
# 5. AudioBuffer 重置测试
# ============================================================

class TestAudioBufferReset:
    """AudioBuffer.reset 清空功能测试。"""

    def test_reset_clears_data(self) -> None:
        """重置后缓冲区应为空。"""
        buf = AudioBuffer(max_size=100)
        buf.write(np.ones(50, dtype=np.float32))
        assert buf.available == 50

        buf.reset()
        assert buf.available == 0
        assert not buf.filled

    def test_reset_allows_rewrite(self) -> None:
        """重置后可重新写入。"""
        buf = AudioBuffer(max_size=100)
        buf.write(np.ones(100, dtype=np.float32))
        buf.reset()

        data = np.arange(50, dtype=np.float32)
        buf.write(data)
        result = buf.read()
        np.testing.assert_array_equal(result, data)


# ============================================================
# 6. AudioBuffer 异常输入测试
# ============================================================

class TestAudioBufferInputValidation:
    """AudioBuffer 输入校验测试。"""

    def test_write_non_array_raises(self) -> None:
        """非 numpy 输入应抛出 TypeError。"""
        buf = AudioBuffer(max_size=100)
        with pytest.raises(TypeError):
            buf.write([1.0, 2.0, 3.0])  # type: ignore

    def test_write_wrong_channels_raises(self) -> None:
        """声道数不匹配应抛出 ValueError。"""
        buf = AudioBuffer(max_size=100, channels=1)
        stereo = np.zeros((50, 2), dtype=np.float32)
        with pytest.raises(ValueError, match="声道数"):
            buf.write(stereo)

    def test_write_1d_to_stereo_raises(self) -> None:
        """一维数据写入立体声缓冲区应抛出 ValueError。"""
        buf = AudioBuffer(max_size=100, channels=2)
        mono = np.zeros(50, dtype=np.float32)
        with pytest.raises(ValueError, match="单声道"):
            buf.write(mono)

    def test_write_3d_raises(self) -> None:
        """三维数据应抛出 ValueError。"""
        buf = AudioBuffer(max_size=100)
        bad = np.zeros((10, 2, 3), dtype=np.float32)
        with pytest.raises(ValueError, match="维度不支持"):
            buf.write(bad)

    def test_repr(self) -> None:
        """__repr__ 应包含关键信息。"""
        buf = AudioBuffer(max_size=4096, channels=1)
        r = repr(buf)
        assert "4096" in r
        assert "channels=1" in r


# ============================================================
# 7. AudioBuffer 线程安全测试
# ============================================================

class TestAudioBufferThreadSafety:
    """AudioBuffer 多线程并发读写测试。"""

    def test_concurrent_writes(self) -> None:
        """多线程并发写入不应抛出异常或数据损坏。"""
        buf = AudioBuffer(max_size=8192)
        chunk = np.ones(100, dtype=np.float32)
        errors: list[Exception] = []

        def writer() -> None:
            try:
                for _ in range(50):
                    buf.write(chunk)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=writer) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(errors) == 0, f"并发写入出现异常: {errors}"
        # 缓冲区应已填满（4×50×100 = 20000 > 8192）
        assert buf.filled
        result = buf.read()
        assert result.shape == (8192,)


# ============================================================
# 8. RealTimeTuner 初始化测试
# ============================================================

class TestRealTimeTunerInit:
    """RealTimeTuner 构造函数测试。"""

    def test_default_init(self) -> None:
        """默认参数初始化。"""
        tuner = RealTimeTuner()
        assert tuner.sample_rate == 16000

    def test_custom_sample_rate(self) -> None:
        """自定义采样率。"""
        tuner = RealTimeTuner(sample_rate=44100)
        assert tuner.sample_rate == 44100

    @pytest.mark.parametrize(
        ("sample_rate", "expected_window"),
        [(16000, 4096), (44100, 4096), (48000, 4096), (96000, 8192)],
    )
    def test_analysis_window_tracks_four_lowest_frequency_cycles(
        self,
        sample_rate: int,
        expected_window: int,
    ) -> None:
        """通用调音路径应随采样率扩大 YIN 窗口并保持 1024 点对齐。"""
        tuner = RealTimeTuner(sample_rate=sample_rate)

        assert tuner.analysis_window_size == expected_window

    def test_invalid_sample_rate(self) -> None:
        """sample_rate <= 0 应抛出 ValueError。"""
        with pytest.raises(ValueError, match="sample_rate"):
            RealTimeTuner(sample_rate=0)

    def test_invalid_fmin(self) -> None:
        """窗口计算前应明确拒绝非正检测下限，而不是触发除零。"""
        with pytest.raises(ValueError, match="fmin"):
            RealTimeTuner(fmin=0)

    def test_custom_tuning_engine(self) -> None:
        """自定义调音引擎。"""
        engine = TuningEngine.from_guitar_standard(in_tune_threshold=10.0)
        tuner = RealTimeTuner(tuning_engine=engine)
        assert tuner.tuning_engine.in_tune_threshold == 10.0

    def test_default_tuning_engine(self) -> None:
        """默认使用吉他标准调弦。"""
        tuner = RealTimeTuner()
        assert len(tuner.tuning_engine.strings) == 6

    def test_set_tuning_engine(self) -> None:
        """动态替换调音引擎。"""
        tuner = RealTimeTuner()
        new_engine = TuningEngine.from_guitar_standard(in_tune_threshold=20.0)
        tuner.tuning_engine = new_engine
        assert tuner.tuning_engine.in_tune_threshold == 20.0

    def test_set_invalid_tuning_engine(self) -> None:
        """设置非 TuningEngine 应抛出 TypeError。"""
        tuner = RealTimeTuner()
        with pytest.raises(TypeError):
            tuner.tuning_engine = "invalid"  # type: ignore


# ============================================================
# 9. RealTimeTuner.process 流水线测试
# ============================================================

class TestRealTimeTunerProcess:
    """RealTimeTuner.process 端到端调音分析测试。"""

    def setup_method(self) -> None:
        """初始化调音控制器。"""
        self.tuner = RealTimeTuner(sample_rate=16000)

    def test_process_440hz(self) -> None:
        """440Hz 正弦波应返回有效的调音结果。"""
        audio = _make_sine(freq=440.0, duration=1.0, sample_rate=16000)
        result = self.tuner.process(audio)

        assert result is not None
        assert isinstance(result, TuningResult)
        assert result.frequency > 0
        # 440Hz (A4) 不在吉他标准调弦的精确音符上，
        # 引擎会匹配最近的弦并返回较大的 cents_error，这是正确行为
        assert result.status in (
            TuningStatus.IN_TUNE, TuningStatus.SHARP, TuningStatus.FLAT
        )

    def test_process_silence_returns_none(self) -> None:
        """静音输入应返回 None。"""
        audio = np.zeros(16000, dtype=np.float32)
        result = self.tuner.process(audio)
        assert result is None

    def test_process_weak_noise_returns_none_before_normalization(self) -> None:
        """低于原始 RMS 门限的弱噪声不能被归一化后误判为有音高。"""
        noise = np.random.default_rng(42).normal(0, 1e-4, 4096).astype(np.float32)
        assert self.tuner.process(noise) is None

    def test_process_very_quiet_returns_none(self) -> None:
        """极低幅度信号应返回 None。"""
        audio = np.zeros(16000, dtype=np.float32) + 1e-8
        result = self.tuner.process(audio)
        assert result is None

    def test_process_returns_tuning_result(self) -> None:
        """有效信号返回 TuningResult 实例。"""
        audio = _make_sine(freq=329.63, duration=1.0, sample_rate=16000)
        result = self.tuner.process(audio)
        assert result is not None
        assert isinstance(result, TuningResult)

    def test_process_e2_string(self) -> None:
        """82.41Hz (E2) 应匹配 6 弦。"""
        audio = _make_sine(freq=82.41, duration=1.0, sample_rate=16000)
        result = self.tuner.process(audio)
        assert result is not None
        assert result.target_note == "E2"
        assert result.string_index == 6

    def test_process_2d_mono_input(self) -> None:
        """二维单声道 [frames, 1] 输入应正常工作。"""
        audio = _make_sine(freq=440.0, duration=1.0, sample_rate=16000)
        audio_2d = audio.reshape(-1, 1)
        result = self.tuner.process(audio_2d)
        assert result is not None

    def test_process_wrong_type_raises(self) -> None:
        """非 numpy 输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            self.tuner.process([0.1, 0.2])  # type: ignore

    def test_process_empty_raises(self) -> None:
        """空数组输入应抛出 ValueError。"""
        with pytest.raises(ValueError):
            self.tuner.process(np.array([], dtype=np.float32))


# ============================================================
# 10. RealTimeTuner.get_note_info 测试
# ============================================================

class TestRealTimeTunerGetNoteInfo:
    """RealTimeTuner.get_note_info 音符信息接口测试。"""

    def setup_method(self) -> None:
        """初始化调音控制器。"""
        self.tuner = RealTimeTuner(sample_rate=16000)

    def test_get_note_info_440hz(self) -> None:
        """440Hz 应返回 A4 音符信息。"""
        audio = _make_sine(freq=440.0, duration=1.0, sample_rate=16000)
        info = self.tuner.get_note_info(audio)

        assert info is not None
        assert info.note_name == "A4"
        assert info.midi_note == 69
        assert abs(info.cents_error) < 5.0

    def test_get_note_info_silence_returns_none(self) -> None:
        """静音输入应返回 None。"""
        audio = np.zeros(16000, dtype=np.float32)
        info = self.tuner.get_note_info(audio)
        assert info is None

    def test_get_note_info_wrong_type_raises(self) -> None:
        """非 numpy 输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            self.tuner.get_note_info([0.1])  # type: ignore

    def test_get_note_info_empty_raises(self) -> None:
        """空数组输入应抛出 ValueError。"""
        with pytest.raises(ValueError):
            self.tuner.get_note_info(np.array([], dtype=np.float32))


# ============================================================
# 11. RealTimeTuner repr 测试
# ============================================================

class TestRealTimeTunerRepr:
    """RealTimeTuner.__repr__ 格式测试。"""

    def test_repr_contains_sample_rate(self) -> None:
        """repr 应包含采样率。"""
        tuner = RealTimeTuner(sample_rate=44100)
        r = repr(tuner)
        assert "44100" in r
