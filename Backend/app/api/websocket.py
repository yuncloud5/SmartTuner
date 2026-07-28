"""
WebSocket 实时调音接口
======================
提供基于 WebSocket 的实时音频流调音分析服务。

接口：
- ws://host/ws/tuner : 实时 PCM 音频流调音

协议：
- 客户端发送：二进制 PCM 数据（float32 little-endian）
- 服务端返回：JSON 格式的调音分析结果

依赖：FastAPI (WebSocket), asyncio, numpy
"""

from __future__ import annotations

import asyncio
import json
import logging
import struct
from typing import Optional

import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.realtime.buffer import AudioBuffer
from app.realtime.silence_gate import AdaptiveSilenceGate
from app.realtime.tuner import RealTimeTuner
from app.music.note_converter import frequency_to_note
from app.tuning.tuning_engine import TuningEngine

logger = logging.getLogger(__name__)

# ============================================================
# 常量
# ============================================================

# 默认采样率（Hz）
DEFAULT_SAMPLE_RATE: int = 16000

# 分析窗口大小（采样帧数）
ANALYSIS_WINDOW_SIZE: int = 4096

# 缓冲区大小（采样帧数），设为窗口的 2 倍以容纳滑动数据
BUFFER_SIZE: int = ANALYSIS_WINDOW_SIZE * 2

# 每个连接先用 1 秒原始音频估计环境噪声，再按噪声底动态设定门限。
SILENCE_CALIBRATION_SECONDS: float = 1.0
SILENCE_NOISE_MULTIPLIER: float = 2.5


# ============================================================
# WebSocket Router
# ============================================================

router = APIRouter(tags=["websocket"])


def _create_tuning_engine(target_notes: Optional[str]) -> TuningEngine:
    """从 WebSocket 查询参数创建目标调弦配置。

    ``target_notes`` 为 JSON 字符串，例如 ``[\"E4\", \"B3\", ..., \"E2\"]``。
    未传入时保持原有的标准吉他调弦，保证旧客户端兼容。
    """
    if target_notes is None:
        return TuningEngine.from_guitar_standard()

    try:
        parsed_notes = json.loads(target_notes)
    except json.JSONDecodeError as exc:
        raise ValueError("target_notes 必须是 JSON 音符列表") from exc

    return TuningEngine.from_note_names(parsed_notes)


@router.websocket("/ws/tuner")
async def websocket_tuner(
    websocket: WebSocket,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    target_notes: Optional[str] = None,
) -> None:
    """
    WebSocket 实时调音端点。

    协议：
    - 客户端持续发送二进制 PCM 数据（float32 little-endian，单声道）
    - 服务端将数据写入滑动窗口缓冲区
    - 当缓冲区数据达到分析窗口大小时，执行调音分析
    - 将 JSON 结果推送给客户端
    - 静音时发送 ``{"silence": true}``

    Parameters
    ----------
    websocket : WebSocket
        FastAPI WebSocket 连接对象。
    sample_rate : int
        音频采样率（Hz），通过查询参数传入，默认 16000。
    """
    try:
        tuning_engine = _create_tuning_engine(target_notes)
    except (TypeError, ValueError) as exc:
        await websocket.accept()
        await websocket.send_json({"error": f"目标调弦配置无效: {exc}"})
        await websocket.close(code=1008)
        return

    await websocket.accept()

    # 为每个连接创建独立的调音器和缓冲区
    tuner = RealTimeTuner(sample_rate=sample_rate, tuning_engine=tuning_engine)
    buffer = AudioBuffer(max_size=BUFFER_SIZE)
    silence_gate = AdaptiveSilenceGate(
        calibration_samples=max(1, round(sample_rate * SILENCE_CALIBRATION_SECONDS)),
        noise_multiplier=SILENCE_NOISE_MULTIPLIER,
    )

    logger.info(
        "WebSocket 调音连接已建立 (sample_rate=%d)", sample_rate
    )

    try:
        while True:
            # 接收二进制 PCM 数据
            data: bytes = await websocket.receive_bytes()

            # 将字节流解析为 float32 数组（little-endian）
            audio = _bytes_to_float32(data)
            if audio is None or audio.size == 0:
                await websocket.send_json({"error": "无效的音频数据"})
                continue

            input_rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))

            # 根据原始分帧校准/判断噪声；样本累计保证校准时长不依赖网络分帧大小。
            is_calibrating = silence_gate.is_calibrating
            should_analyze = silence_gate.accepts(audio)

            # 写入滑动窗口缓冲区
            buffer.write(audio)

            # 数据不足分析窗口时跳过
            if not buffer.filled and buffer.available < ANALYSIS_WINDOW_SIZE:
                continue

            # 取出分析窗口
            window = buffer.read_window(ANALYSIS_WINDOW_SIZE)

            # 校准和噪声片段不进入归一化与 YIN，避免弱环境低频被放大成音高。
            if not should_analyze:
                await websocket.send_json(
                    {
                        "silence": True,
                        "calibrating": is_calibrating,
                        "reason": "calibrating" if is_calibrating else "below_gate",
                        "input_rms": input_rms,
                        "gate_threshold": silence_gate.threshold,
                        "pitch_diagnostic": tuner.last_pitch_failure_reason,
                    }
                )
                continue

            # 执行调音分析（在线程池中运行以避免阻塞事件循环）
            result = await asyncio.to_thread(tuner.process, window)

            if result is None:
                await websocket.send_json(
                    {
                        "silence": True,
                        "reason": "no_stable_pitch",
                        "input_rms": input_rms,
                        "gate_threshold": silence_gate.threshold,
                    }
                )
            else:
                note_info = frequency_to_note(result.frequency)
                response = {
                    "silence": False,
                    "frequency": result.frequency,
                    "note": note_info.note_name,
                    "target_note": result.target_note,
                    "target_frequency": result.target_frequency,
                    "cents_error": result.cents_error,
                    "status": result.status.value,
                    "string_index": result.string_index,
                    "midi_note": note_info.midi_note,
                }
                await websocket.send_json(response)

    except WebSocketDisconnect:
        logger.info("WebSocket 调音连接已断开（客户端主动关闭）")
    except Exception as exc:
        logger.error("WebSocket 调音连接异常: %s", exc)
        try:
            await websocket.close(code=1011, reason=str(exc))
        except Exception:
            pass


# ============================================================
# 内部工具函数
# ============================================================

def _bytes_to_float32(data: bytes) -> Optional[np.ndarray]:
    """
    将字节流解析为 float32 numpy 数组。

    支持两种格式：
    1. 原生 float32 little-endian 二进制（推荐）
    2. JSON 编码的 float 列表（兼容文本客户端）

    Parameters
    ----------
    data : bytes
        原始字节数据。

    Returns
    -------
    np.ndarray or None
        解析后的 float32 数组，解析失败时返回 None。
    """
    if not data:
        return None

    # 尝试 JSON 解析（兼容文本客户端）
    try:
        text = data.decode("utf-8")
        values = json.loads(text)
        if isinstance(values, list):
            return np.array(values, dtype=np.float32)
    except (UnicodeDecodeError, json.JSONDecodeError):
        pass

    # 按 float32 little-endian 解析
    num_samples = len(data) // 4
    if num_samples == 0:
        return None

    try:
        samples = struct.unpack(f"<{num_samples}f", data[: num_samples * 4])
        return np.array(samples, dtype=np.float32)
    except struct.error:
        return None
