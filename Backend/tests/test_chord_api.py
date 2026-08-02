"""REST and raw-window WebSocket contract tests for chord recognition."""

from __future__ import annotations

import asyncio
import math

import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api.chord_websocket import websocket_chord
from app.main import app


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


def _window_size(sample_rate: int) -> int:
    minimum = max(4096, math.ceil(0.256 * sample_rate))
    return math.ceil(minimum / 1024) * 1024


def _c_major(sample_rate: int = 16000) -> np.ndarray:
    sample_count = _window_size(sample_rate)
    time = np.arange(sample_count, dtype=np.float64) / sample_rate
    signal = sum(
        np.sin(2.0 * np.pi * frequency * time)
        for frequency in (261.625565, 329.627557, 391.995436)
    )
    return (0.8 * signal / np.max(np.abs(signal))).astype(np.float32)


def test_chord_rest_returns_ranked_explainable_result(client: TestClient) -> None:
    audio = _c_major()

    response = client.post(
        "/api/chord/analyze",
        json={"audio": audio.tolist(), "sample_rate": 16000},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["recognized"] is True
    assert payload["label"] == "C_major"
    assert payload["root"] == "C"
    assert payload["quality"] == "major"
    assert 0.0 <= payload["confidence"] <= 1.0
    assert payload["rejection_reason"] == ""
    assert payload["analysis_window_size"] == 4096
    assert payload["analysis_time_ms"] >= 0.0
    assert len(payload["candidates"]) == 3
    assert payload["candidates"][0]["label"] == "C_major"


def test_chord_rest_returns_no_chord_state_for_silence(client: TestClient) -> None:
    response = client.post(
        "/api/chord/analyze",
        json={"audio": [0.0] * 4096, "sample_rate": 16000},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["recognized"] is False
    assert payload["label"] is None
    assert payload["root"] is None
    assert payload["quality"] is None
    assert payload["rejection_reason"] == "silence"
    assert payload["candidates"] == []


def test_chord_rest_returns_no_chord_for_constant_dc_signal(client: TestClient) -> None:
    response = client.post(
        "/api/chord/analyze",
        json={"audio": [0.1] * 4096, "sample_rate": 16000},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["recognized"] is False
    assert payload["silence"] is False
    assert payload["rejection_reason"] == "low_spectral_energy"


@pytest.mark.parametrize("sample_rate", [7999, 192001])
def test_chord_rest_rejects_unsupported_sample_rate(
    client: TestClient,
    sample_rate: int,
) -> None:
    response = client.post(
        "/api/chord/analyze",
        json={"audio": [0.0], "sample_rate": sample_rate},
    )

    assert response.status_code == 422


def test_chord_websocket_emits_raw_candidate_without_claiming_stability(
    client: TestClient,
) -> None:
    audio = _c_major(sample_rate=48000)

    with client.websocket_connect("/ws/chord?sample_rate=48000") as ws:
        ws.send_bytes(audio.tobytes())
        payload = ws.receive_json()

    assert payload["recognized"] is True
    assert payload["label"] == "C_major"
    assert payload["silence"] is False
    assert payload["analysis_window_size"] == 12288
    assert "signal_state" not in payload
    assert "stable" not in payload


def test_chord_websocket_reports_silence_and_recovers_after_invalid_bytes(
    client: TestClient,
) -> None:
    with client.websocket_connect("/ws/chord?sample_rate=16000") as ws:
        ws.send_bytes(b"\x00")
        assert ws.receive_json() == {"error": "音频数据必须是 float32 PCM"}
        ws.send_bytes(np.zeros(4096, dtype=np.float32).tobytes())
        payload = ws.receive_json()

    assert payload["recognized"] is False
    assert payload["silence"] is True
    assert payload["rejection_reason"] == "silence"


def test_chord_websocket_reports_text_and_non_finite_pcm_without_1011(
    client: TestClient,
) -> None:
    with client.websocket_connect("/ws/chord?sample_rate=16000") as ws:
        ws.send_text("not binary pcm")
        assert ws.receive_json() == {"error": "音频数据必须使用二进制 float32 PCM"}
        ws.send_bytes(np.full(1024, np.nan, dtype=np.float32).tobytes())
        assert ws.receive_json() == {"error": "音频样本必须全部为有限数值"}
        ws.send_bytes(np.zeros(4096, dtype=np.float32).tobytes())
        payload = ws.receive_json()

    assert payload["recognized"] is False
    assert payload["rejection_reason"] == "silence"


class _FakeChordWebSocket:
    def __init__(self, messages: list[dict[str, object]]) -> None:
        self.messages = messages
        self.sent: list[dict[str, object]] = []
        self.accepted = False
        self.close_code: int | None = None

    async def accept(self) -> None:
        self.accepted = True

    async def receive(self) -> dict[str, object]:
        if self.messages:
            return self.messages.pop(0)
        return {"type": "websocket.disconnect", "code": 1000}

    async def send_json(self, payload: dict[str, object]) -> None:
        self.sent.append(payload)

    async def close(self, code: int, reason: str = "") -> None:
        self.close_code = code


def test_chord_websocket_analyzes_every_crossed_1024_sample_hop() -> None:
    chunks = [512] * 8 + [1024, 2048, 4096]
    websocket = _FakeChordWebSocket(
        [
            {
                "type": "websocket.receive",
                "bytes": np.zeros(size, dtype=np.float32).tobytes(),
            }
            for size in chunks
        ]
    )

    asyncio.run(websocket_chord(websocket, sample_rate=16000))  # type: ignore[arg-type]

    assert websocket.accepted is True
    assert websocket.close_code is None
    # First result at sample 4096, then 1 + 2 + 4 results for later chunks.
    assert len(websocket.sent) == 8
    assert all(payload["rejection_reason"] == "silence" for payload in websocket.sent)


def test_chord_websocket_rejects_unsupported_sample_rate(
    client: TestClient,
) -> None:
    with client.websocket_connect("/ws/chord?sample_rate=4000") as ws:
        payload = ws.receive_json()
        with pytest.raises(WebSocketDisconnect) as exc_info:
            ws.receive_json()

    assert payload["error"].startswith("采样率无效:")
    assert exc_info.value.code == 1008
