"""Realtime WebSocket endpoint for stabilized chord recognition."""

from __future__ import annotations

import asyncio
import logging
from time import perf_counter

import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.api.chord import chord_stabilization_payload
from app.chord.recognizer import ChordRecognizer
from app.realtime.buffer import AudioBuffer
from app.realtime.chord_stabilizer import ChordStabilizer


ANALYSIS_HOP_SIZE = 1024
logger = logging.getLogger(__name__)
router = APIRouter(tags=["chord-websocket"])


@router.websocket("/ws/chord")
async def websocket_chord(websocket: WebSocket, sample_rate: int = 16000) -> None:
    """Emit raw explanations plus per-connection temporal display decisions."""
    try:
        recognizer = ChordRecognizer(sample_rate=sample_rate)
    except (TypeError, ValueError) as exc:
        await websocket.accept()
        await websocket.send_json({"error": f"采样率无效: {exc}"})
        await websocket.close(code=1008)
        return

    await websocket.accept()
    analysis_window_size = recognizer.analysis_window_size
    buffer = AudioBuffer(max_size=analysis_window_size * 2)
    stabilizer = ChordStabilizer()
    samples_since_analysis = 0
    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return
            data = message.get("bytes")
            if data is None:
                await websocket.send_json(
                    {"error": "音频数据必须使用二进制 float32 PCM"}
                )
                continue
            if not data or len(data) % 4:
                await websocket.send_json({"error": "音频数据必须是 float32 PCM"})
                continue
            audio = np.frombuffer(data, dtype="<f4").copy()
            if not np.all(np.isfinite(audio)):
                await websocket.send_json(
                    {"error": "音频样本必须全部为有限数值"}
                )
                continue

            # Split arbitrary message sizes at hop boundaries. This preserves
            # the documented 1024-sample analysis cadence even when the
            # browser sends 2048 samples or a custom client sends a larger
            # packet; no crossed hop is silently discarded.
            offset = 0
            while offset < audio.size:
                samples_to_hop = ANALYSIS_HOP_SIZE - samples_since_analysis
                chunk_size = min(samples_to_hop, audio.size - offset)
                buffer.write(audio[offset : offset + chunk_size])
                offset += chunk_size
                samples_since_analysis += chunk_size
                if samples_since_analysis < ANALYSIS_HOP_SIZE:
                    continue
                samples_since_analysis = 0
                if buffer.available < analysis_window_size:
                    continue

                window = buffer.read_window(analysis_window_size)
                started = perf_counter()
                result = await asyncio.to_thread(recognizer.process, window)
                elapsed_ms = (perf_counter() - started) * 1000.0
                outcome = stabilizer.push(result)
                await websocket.send_json(
                    chord_stabilization_payload(
                        outcome,
                        analysis_window_size=analysis_window_size,
                        analysis_time_ms=elapsed_ms,
                    )
                )
    except WebSocketDisconnect:
        return
    except Exception as exc:
        logger.error("和弦 WebSocket 连接异常: %s", exc)
        try:
            await websocket.close(code=1011, reason=str(exc))
        except Exception:
            pass
    finally:
        # State is connection-local; explicit reset documents and enforces the
        # lifecycle boundary even if this object is retained during debugging.
        stabilizer.reset()
