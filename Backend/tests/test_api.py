"""
API 模块单元测试
================
测试 FastAPI REST 接口和 WebSocket 端点的功能正确性。

运行方式（在 Backend/ 目录下）：
    python -m pytest tests/test_api.py -v

覆盖内容：
- GET  /                  : 根路由
- GET  /api/tuning/health : 健康检查
- POST /api/tuning/analyze: 调音分析（有效信号 / 静音 / 异常输入）
- WS   /ws/tuner          : WebSocket 连接与实时调音
- _bytes_to_float32       : 字节流解析工具函数
"""

from __future__ import annotations

import json
import struct
import sys
import os
from urllib.parse import urlencode

import numpy as np
import pytest

# 确保从 Backend/ 目录可以正确导入 app 包
sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from app.api.websocket import _bytes_to_float32


# ============================================================
# 辅助工具
# ============================================================

def _make_sine_json(
    freq: float = 82.41,
    duration: float = 1.0,
    sample_rate: int = 16000,
    amplitude: float = 0.8,
) -> dict:
    """
    生成正弦波并包装为 AnalyzeRequest JSON body。

    Returns
    -------
    dict
        包含 audio 和 sample_rate 的请求体字典。
    """
    frames = int(sample_rate * duration)
    t = np.linspace(0, duration, frames, endpoint=False, dtype=np.float64)
    audio = (amplitude * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    return {
        "audio": audio.tolist(),
        "sample_rate": sample_rate,
    }


# ============================================================
# 测试客户端 fixture
# ============================================================

@pytest.fixture
def client() -> TestClient:
    """创建 FastAPI 测试客户端。"""
    return TestClient(app)


# ============================================================
# 1. 根路由测试
# ============================================================

class TestRootEndpoint:
    """GET / 根路由测试。"""

    def test_root_returns_info(self, client: TestClient) -> None:
        """根路由应返回服务名称和版本。"""
        response = client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "SmartTuner"
        assert "version" in data
        assert "docs" in data


# ============================================================
# 2. 健康检查测试
# ============================================================

class TestHealthEndpoint:
    """GET /api/tuning/health 健康检查测试。"""

    def test_health_ok(self, client: TestClient) -> None:
        """健康检查应返回 200 和 status=ok。"""
        response = client.get("/api/tuning/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert "version" in data


# ============================================================
# 3. 调音分析接口测试
# ============================================================

class TestAnalyzeEndpoint:
    """POST /api/tuning/analyze 调音分析测试。"""

    def test_analyze_e2(self, client: TestClient) -> None:
        """82.41Hz (E2) 正弦波应返回有效调音结果。"""
        body = _make_sine_json(freq=82.41, duration=1.0)
        response = client.post("/api/tuning/analyze", json=body)

        assert response.status_code == 200
        data = response.json()
        assert "frequency" in data
        assert "note" in data
        assert "cents_error" in data
        assert "status" in data
        assert data["status"] in ("in_tune", "sharp", "flat")
        assert data["target_note"] == "E2"

    def test_analyze_a4(self, client: TestClient) -> None:
        """440Hz (A4) 正弦波应返回有效结果。"""
        body = _make_sine_json(freq=440.0, duration=1.0)
        response = client.post("/api/tuning/analyze", json=body)

        assert response.status_code == 200
        data = response.json()
        assert data["frequency"] > 0

    def test_analyze_uses_custom_target_notes(self, client: TestClient) -> None:
        """自定义目标仅改变匹配结果，不影响频率识别。"""
        body = _make_sine_json(freq=73.42, duration=1.0)
        body["target_notes"] = ["E4", "B3", "G3", "D3", "A2", "D2"]

        response = client.post("/api/tuning/analyze", json=body)

        assert response.status_code == 200
        data = response.json()
        assert data["frequency"] == pytest.approx(73.4, abs=3.0)
        assert data["target_note"] == "D2"
        assert data["string_index"] == 6

    def test_analyze_rejects_invalid_custom_target_notes(self, client: TestClient) -> None:
        body = _make_sine_json(freq=82.41, duration=1.0)
        body["target_notes"] = ["invalid-note"]

        response = client.post("/api/tuning/analyze", json=body)

        assert response.status_code == 422
        assert "目标调弦配置无效" in response.json()["detail"]

    def test_analyze_silence_returns_422(self, client: TestClient) -> None:
        """静音输入应返回 422。"""
        body = {
            "audio": [0.0] * 16000,
            "sample_rate": 16000,
        }
        response = client.post("/api/tuning/analyze", json=body)
        assert response.status_code == 422

    def test_analyze_empty_audio_returns_422(self, client: TestClient) -> None:
        """空音频列表应返回 422。"""
        body = {
            "audio": [],
            "sample_rate": 16000,
        }
        response = client.post("/api/tuning/analyze", json=body)
        # Pydantic min_length=1 校验会拦截
        assert response.status_code == 422

    def test_analyze_missing_audio_returns_422(self, client: TestClient) -> None:
        """缺少 audio 字段应返回 422。"""
        body = {"sample_rate": 16000}
        response = client.post("/api/tuning/analyze", json=body)
        assert response.status_code == 422

    def test_analyze_invalid_sample_rate_returns_422(self, client: TestClient) -> None:
        """sample_rate <= 0 应返回 422。"""
        body = {
            "audio": [0.1] * 1000,
            "sample_rate": 0,
        }
        response = client.post("/api/tuning/analyze", json=body)
        assert response.status_code == 422

    def test_analyze_response_fields(self, client: TestClient) -> None:
        """响应应包含所有预期字段。"""
        body = _make_sine_json(freq=329.63, duration=1.0)
        response = client.post("/api/tuning/analyze", json=body)

        assert response.status_code == 200
        data = response.json()

        required_fields = [
            "frequency", "note", "target_note", "target_frequency",
            "cents_error", "status", "string_index", "midi_note",
        ]
        for field in required_fields:
            assert field in data, f"响应缺少字段: {field}"


# ============================================================
# 4. _bytes_to_float32 工具函数测试
# ============================================================

class TestBytesToFloat32:
    """_bytes_to_float32 字节流解析测试。"""

    def test_float32_binary(self) -> None:
        """原生 float32 little-endian 二进制解析。"""
        values = [0.5, -0.3, 1.0, 0.0]
        data = struct.pack(f"<{len(values)}f", *values)
        result = _bytes_to_float32(data)

        assert result is not None
        assert len(result) == 4
        np.testing.assert_array_almost_equal(result, values, decimal=5)

    def test_json_fallback(self) -> None:
        """JSON 编码的 float 列表解析。"""
        values = [0.1, 0.2, 0.3]
        data = json.dumps(values).encode("utf-8")
        result = _bytes_to_float32(data)

        assert result is not None
        assert len(result) == 3
        np.testing.assert_array_almost_equal(result, values, decimal=5)

    def test_empty_bytes_returns_none(self) -> None:
        """空字节应返回 None。"""
        assert _bytes_to_float32(b"") is None

    def test_invalid_bytes_returns_none(self) -> None:
        """无法解析的字节应返回 None。"""
        # 1 字节无法解析为 float32
        assert _bytes_to_float32(b"\xff") is None

    def test_non_finite_binary_returns_none(self) -> None:
        """NaN/Infinity 不能进入实时检测器。"""
        assert _bytes_to_float32(np.asarray([np.nan], dtype="<f4").tobytes()) is None

    def test_output_dtype(self) -> None:
        """输出必须为 float32。"""
        data = struct.pack("<2f", 1.0, 2.0)
        result = _bytes_to_float32(data)
        assert result is not None
        assert result.dtype == np.float32


# ============================================================
# 5. WebSocket 测试
# ============================================================

class TestWebSocketTuner:
    """WS /ws/tuner WebSocket 调音端点测试。"""

    def test_websocket_silence(self, client: TestClient) -> None:
        """WebSocket 发送静音数据应收到 silence 响应。"""
        with client.websocket_connect("/ws/tuner") as ws:
            # 发送静音 PCM 数据（float32 little-endian）
            silence = np.zeros(4096, dtype=np.float32)
            ws.send_bytes(silence.tobytes())

            response = ws.receive_json()
            assert response.get("silence") is True
            assert response["analysis_time_ms"] >= 0.0

    def test_websocket_valid_signal(self, client: TestClient) -> None:
        """WebSocket 发送有效信号应收到调音结果。"""
        with client.websocket_connect("/ws/tuner") as ws:
            # 生成 82.41Hz (E2) 正弦波
            sample_rate = 16000
            freq = 82.41
            frames = 4096
            t = np.linspace(0, frames / sample_rate, frames, dtype=np.float64)
            audio = (0.8 * np.sin(2 * np.pi * freq * t)).astype(np.float32)

            ws.send_bytes(audio.tobytes())

            response = ws.receive_json()
            assert "silence" in response
            # 可能是 silence（数据不足以做有效检测）或有效结果
            if not response["silence"]:
                assert "frequency" in response
                assert "status" in response

    def test_websocket_uses_custom_target_notes_without_silence_calibration(self, client: TestClient) -> None:
        """目标调弦连接应直接分析音频，而非等待或应用环境门限。"""
        query = urlencode({
            "sample_rate": 16000,
            "target_notes": json.dumps(["E4", "B3", "G3", "D3", "A2", "D2"]),
        })
        with client.websocket_connect(f"/ws/tuner?{query}") as ws:
            frames = 4096
            t = np.arange(frames, dtype=np.float64) / 16000
            d2 = (0.8 * np.sin(2 * np.pi * 73.42 * t)).astype(np.float32)
            ws.send_bytes(d2.tobytes())
            response = ws.receive_json()

            assert response["silence"] is False
            assert response["target_note"] == "D2"
            assert response["string_index"] == 6
            assert "calibrating" not in response

    def test_websocket_marks_consistent_signal_stable_after_three_hops(self, client: TestClient) -> None:
        """连续的同音高窗口应从 unstable 过渡为 stable。"""
        sample_rate = 16000
        frames = 6144
        t = np.arange(frames, dtype=np.float64) / sample_rate
        audio = (0.8 * np.sin(2 * np.pi * 82.41 * t)).astype(np.float32)

        with client.websocket_connect("/ws/tuner?sample_rate=16000") as ws:
            ws.send_bytes(audio[:4096].tobytes())
            first = ws.receive_json()
            ws.send_bytes(audio[4096:5120].tobytes())
            second = ws.receive_json()
            ws.send_bytes(audio[5120:].tobytes())
            third = ws.receive_json()

        assert first["signal_state"] == "unstable"
        assert second["signal_state"] == "unstable"
        assert third["signal_state"] == "stable"
        assert third["sample_count"] == 3
        assert third["target_note"] == "E2"
        assert third["analysis_time_ms"] >= 0.0

    def test_websocket_processes_every_crossed_hop_in_one_frame(self, client: TestClient) -> None:
        """一个大 PCM 帧跨过多个 hop 时不能只分析一次。"""
        sample_rate = 16000
        t = np.arange(6144, dtype=np.float64) / sample_rate
        audio = (0.8 * np.sin(2 * np.pi * 82.41 * t)).astype(np.float32)

        with client.websocket_connect("/ws/tuner?sample_rate=16000") as ws:
            ws.send_bytes(audio.tobytes())
            results = [ws.receive_json() for _ in range(3)]

        assert [result["sample_count"] for result in results] == [1, 2, 3]
        assert results[-1]["signal_state"] == "stable"

    def test_websocket_tuner_keeps_d2_accurate_at_browser_48khz(
        self,
        client: TestClient,
    ) -> None:
        """钢琴低音修复不能让同一 48 kHz 麦克风下的吉他 D2 回归。"""
        sample_rate = 48000
        total_samples = 8192
        t = np.arange(total_samples, dtype=np.float64) / sample_rate
        audio = (0.8 * np.sin(2 * np.pi * 73.41619198 * t)).astype(np.float32)

        with client.websocket_connect("/ws/tuner?sample_rate=48000") as ws:
            ws.send_bytes(audio[:4096].tobytes())
            first = ws.receive_json()
            ws.send_bytes(audio[4096:6144].tobytes())
            second = ws.receive_json()
            ws.send_bytes(audio[6144:].tobytes())
            third = ws.receive_json()

        assert first["signal_state"] == "unstable"
        assert second["signal_state"] == "unstable"
        assert third["signal_state"] == "stable"
        assert third["note"] == "D2"
        input_error = 1200.0 * np.log2(third["frequency"] / 73.41619198)
        assert abs(input_error) <= 15.0

    def test_websocket_json_fallback(self, client: TestClient) -> None:
        """WebSocket 发送 JSON 编码数据应被正确解析。"""
        with client.websocket_connect("/ws/tuner") as ws:
            # 发送 JSON 格式的静音数据
            data = json.dumps([0.0] * 4096).encode("utf-8")
            ws.send_bytes(data)

            response = ws.receive_json()
            assert response.get("silence") is True


class TestPianoApi:
    """Piano A0-C8 endpoint tests."""

    def test_analyze_a4(self, client: TestClient) -> None:
        samples = 8192
        t = np.arange(samples, dtype=np.float64) / 16000
        audio = (0.8 * np.sin(2 * np.pi * 440.0 * t)).tolist()

        response = client.post("/api/piano/analyze", json={"audio": audio, "sample_rate": 16000})

        assert response.status_code == 200
        data = response.json()
        assert data["note"] == "A4"
        assert data["midi_note"] == 69

    def test_websocket_becomes_stable_for_repeated_a4(self, client: TestClient) -> None:
        samples = 6144
        t = np.arange(samples, dtype=np.float64) / 16000
        audio = (0.8 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)

        with client.websocket_connect("/ws/piano?sample_rate=16000") as ws:
            ws.send_bytes(audio[:4096].tobytes())
            first = ws.receive_json()
            ws.send_bytes(audio[4096:5120].tobytes())
            second = ws.receive_json()
            ws.send_bytes(audio[5120:].tobytes())
            third = ws.receive_json()

        assert first["signal_state"] == "unstable"
        assert second["signal_state"] == "unstable"
        assert third["signal_state"] == "stable"
        assert third["note"] == "A4"
        assert third["analysis_time_ms"] >= 0.0

    def test_websocket_processes_every_crossed_hop_in_one_frame(self, client: TestClient) -> None:
        """钢琴 WebSocket 也必须保留单个大帧跨越的所有 hop。"""
        sample_rate = 16000
        t = np.arange(6144, dtype=np.float64) / sample_rate
        audio = (0.8 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)

        with client.websocket_connect("/ws/piano?sample_rate=16000") as ws:
            ws.send_bytes(audio.tobytes())
            results = [ws.receive_json() for _ in range(3)]

        assert [result["sample_count"] for result in results] == [1, 2, 3]
        assert results[-1]["signal_state"] == "stable"
        assert results[-1]["note"] == "A4"

    def test_websocket_detects_a0_at_browser_48khz(self, client: TestClient) -> None:
        """浏览器 48 kHz 流应使用低音安全窗口并稳定输出 A0。"""
        sample_rate = 48000
        window_size = 12288
        total_samples = window_size + 4096
        t = np.arange(total_samples, dtype=np.float64) / sample_rate
        audio = (0.8 * np.sin(2 * np.pi * 27.5 * t)).astype(np.float32)

        with client.websocket_connect("/ws/piano?sample_rate=48000") as ws:
            ws.send_bytes(audio[:window_size].tobytes())
            first = ws.receive_json()
            ws.send_bytes(audio[window_size : window_size + 2048].tobytes())
            second = ws.receive_json()
            ws.send_bytes(audio[window_size + 2048 :].tobytes())
            third = ws.receive_json()

        assert first["signal_state"] == "unstable"
        assert second["signal_state"] == "unstable"
        assert third["signal_state"] == "stable"
        assert third["note"] == "A0"
        assert third["midi_note"] == 21
        assert abs(third["cents_error"]) <= 10.0

    def test_websocket_rejects_sample_rate_that_cannot_cover_c8(
        self,
        client: TestClient,
    ) -> None:
        """无效音域采样率应返回可操作错误并以策略错误码关闭。"""
        with client.websocket_connect("/ws/piano?sample_rate=8000") as ws:
            payload = ws.receive_json()
            assert payload == {"error": "采样率无效: 采样率过低，无法覆盖钢琴 A0-C8 音域"}
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_json()

        assert exc_info.value.code == 1008
