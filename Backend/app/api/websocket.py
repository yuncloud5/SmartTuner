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
from time import perf_counter
from typing import Optional

import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.realtime.buffer import AudioBuffer
from app.realtime.tuner import RealTimeTuner
from app.realtime.stabilizer import ResultStabilizer, StabilizationOutcome
from app.music.note_converter import frequency_to_note
from app.tuning.tuning_engine import TuningEngine

logger = logging.getLogger(__name__)

# ============================================================
# 常量
# ============================================================

# 默认采样率（Hz）
DEFAULT_SAMPLE_RATE: int = 16000

# 最小分析窗口大小（采样帧数）；高采样率会由 RealTimeTuner 向上扩展。
ANALYSIS_WINDOW_SIZE: int = 4096

# 每次分析窗口向前移动的采样数。固定 hop 让稳定层的采样节奏不受
# 浏览器 ScriptProcessor 分包大小影响。
ANALYSIS_HOP_SIZE: int = 1024

# ============================================================
# WebSocket Router
# ============================================================

router = APIRouter(tags=["websocket"])


def _create_tuning_engine(target_notes: Optional[str]) -> TuningEngine:
    """从查询参数创建目标调弦；不参与音频门限或基频检测。"""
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
    # 目标调弦仅影响已识别频率的匹配结果，音频直接进入原始检测路径。
    tuner = RealTimeTuner(sample_rate=sample_rate, tuning_engine=tuning_engine)
    analysis_window_size = max(
        ANALYSIS_WINDOW_SIZE,
        tuner.analysis_window_size,
    )
    buffer = AudioBuffer(max_size=analysis_window_size * 2)
    stabilizer = ResultStabilizer()
    samples_since_analysis = 0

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

            # 写入滑动窗口缓冲区
            buffer.write(audio)
            samples_since_analysis += audio.size

            # 数据不足分析窗口时跳过
            if buffer.available < analysis_window_size:
                continue

            # 缓冲区填满后，按固定 hop 做重叠窗口分析。单个较大的音频
            # 分包最多触发一次分析；余量会保留到下个分包。
            if samples_since_analysis < ANALYSIS_HOP_SIZE:
                continue
            samples_since_analysis %= ANALYSIS_HOP_SIZE

            # 取出分析窗口
            window = buffer.read_window(analysis_window_size)

            # 执行调音分析（在线程池中运行以避免阻塞事件循环）
            started = perf_counter()
            result = await asyncio.to_thread(tuner.process, window)
            analysis_time_ms = (perf_counter() - started) * 1000.0

            outcome = stabilizer.push(result)
            await websocket.send_json(
                _outcome_to_response(outcome, analysis_time_ms=analysis_time_ms)
            )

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


def _outcome_to_response(
    outcome: StabilizationOutcome,
    *,
    analysis_time_ms: float,
) -> dict[str, object]:
    """Encode a stabilizer outcome without leaking its internal state model."""
    if outcome.result is None:
        return {
            "silence": True,
            "signal_state": outcome.signal_state.value,
            "clear_display": outcome.clear_display,
            "analysis_time_ms": round(analysis_time_ms, 6),
        }

    note_info = frequency_to_note(outcome.result.frequency)
    return {
        "silence": False,
        "signal_state": outcome.signal_state.value,
        "stability": outcome.stability,
        "sample_count": outcome.sample_count,
        "frequency": outcome.result.frequency,
        "note": note_info.note_name,
        "target_note": outcome.result.target_note,
        "target_frequency": outcome.result.target_frequency,
        "cents_error": outcome.result.cents_error,
        "status": outcome.result.status.value,
        "string_index": outcome.result.string_index,
        "midi_note": note_info.midi_note,
        "analysis_time_ms": round(analysis_time_ms, 6),
    }
