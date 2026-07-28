"""
audio 模块单元测试
==================
测试 audio_recorder 和 preprocess 子模块的格式一致性与功能正确性。

运行方式（在 Backend/ 目录下）：
    python -m pytest tests/test_audio.py -v

内部音频格式约定：
    dtype  : float32
    shape  : [frames, channels]  （record 模式）
           | [blocksize, channels]（stream 模式）
"""

from __future__ import annotations

import sys
import os

import numpy as np
import pytest

# 确保从 Backend/ 目录可以正确导入 app 包
sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

from app.audio.preprocess import remove_dc_offset, normalize, preprocess


# ============================================================
# 辅助工具
# ============================================================

def _make_sine(
    freq: float = 440.0,
    duration: float = 1.0,
    sample_rate: int = 16000,
    channels: int = 1,
    amplitude: float = 0.8,
    dc_offset: float = 0.0,
) -> np.ndarray:
    """生成含可控直流偏移的正弦波测试信号，shape=[frames, channels]，dtype=float32。"""
    frames = int(sample_rate * duration)
    t = np.linspace(0, duration, frames, endpoint=False, dtype=np.float64)
    wave = amplitude * np.sin(2 * np.pi * freq * t) + dc_offset
    # 复制为多声道并转为 [frames, channels]
    data = np.tile(wave, (channels, 1)).T.astype(np.float32)
    return data


# ============================================================
# 1. remove_dc_offset 测试
# ============================================================

class TestRemoveDCOffset:
    """remove_dc_offset 功能与格式测试。"""

    def test_output_dtype_is_float32(self) -> None:
        """输出必须为 float32。"""
        raw = _make_sine(dc_offset=0.2)
        result = remove_dc_offset(raw)
        assert result.dtype == np.float32, f"期望 float32，实际 {result.dtype}"

    def test_output_shape_preserved_2d(self) -> None:
        """二维输入 [frames, channels] 的 shape 必须保持不变。"""
        raw = _make_sine(channels=2)
        result = remove_dc_offset(raw)
        assert result.shape == raw.shape

    def test_output_shape_preserved_1d(self) -> None:
        """一维输入 [frames] 的 shape 必须保持不变。"""
        raw = _make_sine().flatten()
        result = remove_dc_offset(raw)
        assert result.shape == raw.shape

    def test_dc_offset_removed_2d(self) -> None:
        """二维信号去直流偏移后，每个声道的均值应接近 0。"""
        offset = 0.25
        raw = _make_sine(channels=2, dc_offset=offset)
        result = remove_dc_offset(raw)
        for ch in range(result.shape[1]):
            mean_val = float(np.mean(result[:, ch]))
            assert abs(mean_val) < 1e-4, (
                f"声道 {ch} 均值 {mean_val:.6f}，期望接近 0（原始偏移={offset}）"
            )

    def test_dc_offset_removed_1d(self) -> None:
        """一维信号去直流偏移后均值应接近 0。"""
        raw = _make_sine(dc_offset=0.3).flatten()
        result = remove_dc_offset(raw)
        assert abs(float(np.mean(result))) < 1e-4

    def test_zero_signal_unchanged(self) -> None:
        """全零信号去直流偏移后仍为全零。"""
        zero = np.zeros((1000, 1), dtype=np.float32)
        result = remove_dc_offset(zero)
        assert np.allclose(result, 0.0)
        assert result.dtype == np.float32

    def test_invalid_ndim_raises(self) -> None:
        """三维及以上输入应抛出 ValueError。"""
        bad = np.zeros((10, 2, 3), dtype=np.float32)
        with pytest.raises(ValueError, match="维度不支持"):
            remove_dc_offset(bad)


# ============================================================
# 2. normalize 测试
# ============================================================

class TestNormalize:
    """normalize 功能与格式测试。"""

    def test_output_dtype_is_float32(self) -> None:
        """输出必须为 float32。"""
        raw = _make_sine(amplitude=0.5)
        result = normalize(raw)
        assert result.dtype == np.float32, f"期望 float32，实际 {result.dtype}"

    def test_peak_normalized_to_1(self) -> None:
        """默认 target_peak=1.0 时，输出峰值应为 1.0。"""
        raw = _make_sine(amplitude=0.4)
        result = normalize(raw)
        peak = float(np.max(np.abs(result)))
        assert abs(peak - 1.0) < 1e-4, f"峰值 {peak:.4f}，期望 1.0"

    def test_custom_target_peak(self) -> None:
        """自定义 target_peak 时峰值应匹配。"""
        raw = _make_sine(amplitude=0.6)
        result = normalize(raw, target_peak=0.5)
        peak = float(np.max(np.abs(result)))
        assert abs(peak - 0.5) < 1e-4

    def test_silence_returns_zero(self) -> None:
        """全零（静音）信号应直接返回全零，不抛出异常。"""
        zero = np.zeros((500, 1), dtype=np.float32)
        result = normalize(zero)
        assert np.allclose(result, 0.0)
        assert result.dtype == np.float32

    def test_shape_preserved_2d(self) -> None:
        """二维输入 shape 必须保持不变。"""
        raw = _make_sine(channels=2)
        result = normalize(raw)
        assert result.shape == raw.shape

    def test_invalid_target_peak_raises(self) -> None:
        """target_peak <= 0 应抛出 ValueError。"""
        raw = _make_sine()
        with pytest.raises(ValueError, match="target_peak"):
            normalize(raw, target_peak=0.0)
        with pytest.raises(ValueError, match="target_peak"):
            normalize(raw, target_peak=-0.5)


# ============================================================
# 3. preprocess（流水线）测试
# ============================================================

class TestPreprocess:
    """preprocess 流水线功能与格式测试。"""

    def test_output_dtype_is_float32(self) -> None:
        """流水线输出必须为 float32。"""
        raw = _make_sine(dc_offset=0.1, amplitude=0.5)
        result = preprocess(raw)
        assert result.dtype == np.float32, f"期望 float32，实际 {result.dtype}"

    def test_full_pipeline_dc_and_normalizeize(self) -> None:
        """完整流水线：去直流 + 归一化同时生效。"""
        raw = _make_sine(dc_offset=0.2, amplitude=0.4, channels=1)
        result = preprocess(raw)
        # 均值接近 0
        assert abs(float(np.mean(result))) < 0.01, "去直流失败"
        # 峰值接近 1
        assert abs(float(np.max(np.abs(result))) - 1.0) < 0.01, "归一化失败"

    def test_shape_preserved_2d(self) -> None:
        """流水线不改变二维 shape。"""
        raw = _make_sine(channels=2, dc_offset=0.15)
        result = preprocess(raw)
        assert result.shape == raw.shape

    def test_shape_preserved_1d(self) -> None:
        """流水线不改变一维 shape。"""
        raw = _make_sine().flatten()
        result = preprocess(raw)
        assert result.shape == raw.shape

    def test_skip_dc_removal(self) -> None:
        """关闭 DC Removal 时仅做归一化。"""
        raw = _make_sine(dc_offset=0.3, amplitude=0.5)
        result = preprocess(raw, apply_dc_removal=False)
        # 均值应仍接近原始偏移（归一化会缩放，但不去均值）
        # 归一化后均值 = dc_offset / peak * target_peak
        # 不严格断言，仅确认没有去均值
        assert abs(float(np.mean(result))) > 0.05, "意外执行了去直流"

    def test_skip_normalization(self) -> None:
        """关闭 Normalization 时仅去直流。"""
        raw = _make_sine(dc_offset=0.2, amplitude=0.4)
        result = preprocess(raw, apply_normalization=False)
        # 去直流后均值接近 0
        assert abs(float(np.mean(result))) < 0.01
        # 峰值不应被归一化到 1，应保留原始幅度
        peak = float(np.max(np.abs(result)))
        assert peak < 0.9, f"峰值 {peak:.4f}，不应被归一化"

    def test_skip_all_returns_original(self) -> None:
        """两步都关闭时应返回与原始相同的数据。"""
        raw = _make_sine(dc_offset=0.1, amplitude=0.7)
        result = preprocess(raw, apply_dc_removal=False, apply_normalization=False)
        np.testing.assert_array_equal(result, raw)

    def test_stream_blocksize_shape(self) -> None:
        """模拟 stream 模式输入 [blocksize, channels]，shape 应保持不变。"""
        blocksize, channels = 1024, 1
        block = _make_sine(
            duration=blocksize / 16000,  # 模拟一个 block
            sample_rate=16000,
            channels=channels,
            dc_offset=0.1,
        )
        assert block.shape == (blocksize, channels), "测试夹具生成 shape 有误"
        result = preprocess(block)
        assert result.shape == (blocksize, channels)
        assert result.dtype == np.float32


# ============================================================
# 4. AudioRecorder 格式测试（不依赖真实麦克风）
# ============================================================

class TestAudioRecorderFormat:
    """
    AudioRecorder 格式约定验证。

    由于 CI 环境通常没有音频设备，以下测试仅验证类的初始化属性
    和参数校验逻辑，不实际调用录音接口。
    """

    def test_default_init(self) -> None:
        """默认参数初始化。"""
        from app.audio.audio_recorder import AudioRecorder

        rec = AudioRecorder()
        assert rec.sample_rate == 16000
        assert rec.channels == 1
        assert rec.device is None

    def test_custom_init(self) -> None:
        """自定义参数初始化。"""
        from app.audio.audio_recorder import AudioRecorder

        rec = AudioRecorder(sample_rate=44100, channels=2, device="default")
        assert rec.sample_rate == 44100
        assert rec.channels == 2
        assert rec.device == "default"

    def test_record_invalid_duration_raises(self) -> None:
        """duration <= 0 应抛出 ValueError（无需真实设备）。"""
        from app.audio.audio_recorder import AudioRecorder

        rec = AudioRecorder()
        with pytest.raises(ValueError, match="录音时长"):
            rec.record(duration=0.0)
        with pytest.raises(ValueError, match="录音时长"):
            rec.record(duration=-1.0)

    def test_record_to_buffer_shape_mismatch_raises(self) -> None:
        """缓冲区 shape 不匹配时应抛出 ValueError（无需真实设备）。"""
        from app.audio.audio_recorder import AudioRecorder

        rec = AudioRecorder(sample_rate=16000, channels=1)
        bad_buf = np.zeros((999, 2), dtype=np.float32)  # 错误 shape
        with pytest.raises(ValueError, match="缓冲区 shape"):
            rec.record_to_buffer(duration=1.0, out=bad_buf)

    def test_repr(self) -> None:
        """__repr__ 格式检查。"""
        from app.audio.audio_recorder import AudioRecorder

        rec = AudioRecorder(sample_rate=48000, channels=2)
        r = repr(rec)
        assert "48000" in r
        assert "channels=2" in r
