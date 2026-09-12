"""
音高检测模块单元测试
====================
测试 PitchDetector 的基频检测功能，包括：
- 标准正弦波信号检测（440Hz）
- 静音输入返回 0.0
- 异常输入处理
"""

import sys
import os

import numpy as np
import pytest

# 将 Backend 目录加入 sys.path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.pitch.pitch_detector import PitchDetector


class TestPitchDetector:
    """PitchDetector 基频检测测试。"""

    def setup_method(self) -> None:
        """初始化检测器，采样率 16000Hz。"""
        self.detector = PitchDetector(sample_rate=16000)

    # ---------- 正弦波测试 ----------

    def test_detect_440hz_sine(self) -> None:
        """生成 440Hz 正弦波，检测结果应接近 440Hz（误差 < 5Hz）。"""
        sample_rate = 16000
        duration = 1.0  # 1 秒
        freq = 440.0

        t = np.linspace(0, duration, int(sample_rate * duration), dtype=np.float32)
        audio = np.sin(2 * np.pi * freq * t)

        detected = self.detector.detect(audio)

        assert abs(detected - 440.0) < 5.0, (
            f"440Hz 正弦波检测结果偏差过大: detected={detected}, expected=440.0"
        )

    def test_detect_other_frequencies(self) -> None:
        """测试多个频率的正弦波检测。"""
        sample_rate = 16000
        duration = 1.0
        test_freqs = [110.0, 220.0, 330.0, 660.0]

        for freq in test_freqs:
            t = np.linspace(0, duration, int(sample_rate * duration), dtype=np.float32)
            audio = np.sin(2 * np.pi * freq * t)
            detected = self.detector.detect(audio)
            assert abs(detected - freq) < 5.0, (
                f"{freq}Hz 正弦波检测结果偏差过大: detected={detected}"
            )

    # ---------- 静音测试 ----------

    def test_detect_silence(self) -> None:
        """全 0 数组（静音）输入应返回 0.0。"""
        audio = np.zeros(16000, dtype=np.float32)
        detected = self.detector.detect(audio)
        assert detected == 0.0, (
            f"静音输入应返回 0.0，实际返回: {detected}"
        )

    def test_detect_very_quiet(self) -> None:
        """极低幅度信号应返回 0.0。"""
        audio = np.zeros(16000, dtype=np.float32) + 1e-8
        detected = self.detector.detect(audio)
        assert detected == 0.0, (
            f"极低幅度信号应返回 0.0，实际返回: {detected}"
        )

    # ---------- 异常输入测试 ----------

    def test_detect_wrong_type(self) -> None:
        """非 numpy 输入应抛出 TypeError。"""
        with pytest.raises(TypeError):
            self.detector.detect([0.1, 0.2, 0.3])  # type: ignore

    def test_detect_empty_array(self) -> None:
        """空数组输入应抛出 ValueError。"""
        with pytest.raises(ValueError):
            self.detector.detect(np.array([], dtype=np.float32))

    def test_detect_multichannel_rejected(self) -> None:
        """多声道音频应抛出 ValueError。"""
        audio = np.zeros((16000, 2), dtype=np.float32)
        with pytest.raises(ValueError):
            self.detector.detect(audio)

    # ---------- 二维单声道兼容 ----------

    def test_detect_2d_mono(self) -> None:
        """二维单声道 [frames, 1] 输入应正常工作。"""
        sample_rate = 16000
        freq = 440.0
        t = np.linspace(0, 1.0, sample_rate, dtype=np.float32)
        audio_1d = np.sin(2 * np.pi * freq * t)
        audio_2d = audio_1d.reshape(-1, 1)  # [frames, 1]

        detected = self.detector.detect(audio_2d)
        assert abs(detected - 440.0) < 5.0, (
            f"二维单声道检测结果偏差过大: detected={detected}"
        )

    # ---------- 初始化参数校验 ----------

    def test_invalid_sample_rate(self) -> None:
        """sample_rate <= 0 应抛出 ValueError。"""
        with pytest.raises(ValueError):
            PitchDetector(sample_rate=0)

    def test_invalid_fmin_fmax(self) -> None:
        """fmin >= fmax 应抛出 ValueError。"""
        with pytest.raises(ValueError):
            PitchDetector(fmin=1000, fmax=50)

    def test_explicit_frame_length_is_exposed(self) -> None:
        """调用方应能固定 YIN 帧长，避免依赖 librosa 的 2048 默认值。"""
        detector = PitchDetector(
            sample_rate=48000,
            fmin=27.5,
            fmax=4400.0,
            frame_length=12288,
            center=False,
        )

        assert detector.frame_length == 12288
        assert detector.center is False

    @pytest.mark.parametrize("frame_length", [0, -1, 2047.5])
    def test_invalid_frame_length(self, frame_length: object) -> None:
        """帧长必须是正整数，避免在算法内部静默截断。"""
        with pytest.raises((TypeError, ValueError), match="frame_length"):
            PitchDetector(frame_length=frame_length)  # type: ignore[arg-type]

    def test_audio_shorter_than_explicit_frame_returns_no_pitch(self) -> None:
        """不足一个完整分析帧的片段不能靠边缘补零伪造低音结果。"""
        detector = PitchDetector(
            sample_rate=48000,
            fmin=27.5,
            fmax=4400.0,
            frame_length=12288,
            center=False,
        )
        t = np.arange(4096, dtype=np.float64) / 48000
        audio = np.sin(2 * np.pi * 27.5 * t).astype(np.float32)

        assert detector.detect(audio) == 0.0
