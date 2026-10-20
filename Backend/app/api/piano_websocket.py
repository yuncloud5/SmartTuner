"""Realtime WebSocket endpoint for piano single-note recognition."""

from __future__ import annotations

import asyncio
from time import perf_counter

import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.piano.recognizer import PianoRecognizer
from app.realtime.buffer import AudioBuffer
from app.realtime.note_stabilizer import NoteStabilizationOutcome, NoteStabilizer
from app.audio.pcm import decode_float32_frame

ANALYSIS_HOP_SIZE = 1024

router = APIRouter(tags=["piano-websocket"])


@router.websocket("/ws/piano")
async def websocket_piano(websocket: WebSocket, sample_rate: int = 16000) -> None:
    """Receive mono float32 little-endian PCM and emit stable piano notes."""
    try:
        recognizer = PianoRecognizer(sample_rate)
    except (TypeError, ValueError) as exc:
        await websocket.accept()
        await websocket.send_json({"error": f"采样率无效: {exc}"})
        await websocket.close(code=1008)
        return

    await websocket.accept()
    analysis_window_size = recognizer.analysis_window_size
    buffer = AudioBuffer(max_size=analysis_window_size * 2)
    stabilizer = NoteStabilizer()
    samples_since_analysis = 0
    try:
        while True:
            data = await websocket.receive_bytes()
            try:
                audio = decode_float32_frame(data)
            except ValueError as exc:
                await websocket.send_json({"error": str(exc)})
                continue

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

                started = perf_counter()
                note = await asyncio.to_thread(
                    recognizer.process,
                    buffer.read_window(analysis_window_size),
                )
                analysis_time_ms = (perf_counter() - started) * 1000.0
                await websocket.send_json(
                    _to_response(
                        stabilizer.push(note),
                        analysis_time_ms=analysis_time_ms,
                    )
                )
    except WebSocketDisconnect:
        return


def _to_response(
    outcome: NoteStabilizationOutcome,
    *,
    analysis_time_ms: float,
) -> dict[str, object]:
    if outcome.result is None:
        return {
            "silence": True,
            "signal_state": outcome.signal_state.value,
            "clear_display": outcome.clear_display,
            "analysis_time_ms": round(analysis_time_ms, 6),
        }
    return {
        "silence": False,
        "signal_state": outcome.signal_state.value,
        "stability": outcome.stability,
        "sample_count": outcome.sample_count,
        "frequency": outcome.result.frequency,
        "note": outcome.result.note_name,
        "midi_note": outcome.result.midi_note,
        "target_frequency": outcome.result.target_frequency,
        "cents_error": outcome.result.cents_error,
        "analysis_time_ms": round(analysis_time_ms, 6),
    }
