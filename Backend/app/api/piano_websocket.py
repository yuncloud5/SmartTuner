"""Realtime WebSocket endpoint for piano single-note recognition."""

from __future__ import annotations

import asyncio

import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.piano.recognizer import PianoRecognizer
from app.realtime.buffer import AudioBuffer
from app.realtime.note_stabilizer import NoteStabilizationOutcome, NoteStabilizer

ANALYSIS_WINDOW_SIZE = 4096
ANALYSIS_HOP_SIZE = 1024

router = APIRouter(tags=["piano-websocket"])


@router.websocket("/ws/piano")
async def websocket_piano(websocket: WebSocket, sample_rate: int = 16000) -> None:
    """Receive mono float32 little-endian PCM and emit stable piano notes."""
    await websocket.accept()
    recognizer = PianoRecognizer(sample_rate)
    buffer = AudioBuffer(max_size=ANALYSIS_WINDOW_SIZE * 2)
    stabilizer = NoteStabilizer()
    samples_since_analysis = 0
    try:
        while True:
            data = await websocket.receive_bytes()
            if not data or len(data) % 4:
                await websocket.send_json({"error": "音频数据必须是 float32 PCM"})
                continue
            audio = np.frombuffer(data, dtype="<f4").copy()
            buffer.write(audio)
            samples_since_analysis += audio.size
            if buffer.available < ANALYSIS_WINDOW_SIZE or samples_since_analysis < ANALYSIS_HOP_SIZE:
                continue
            samples_since_analysis %= ANALYSIS_HOP_SIZE
            note = await asyncio.to_thread(recognizer.process, buffer.read_window(ANALYSIS_WINDOW_SIZE))
            await websocket.send_json(_to_response(stabilizer.push(note)))
    except WebSocketDisconnect:
        return


def _to_response(outcome: NoteStabilizationOutcome) -> dict[str, object]:
    if outcome.result is None:
        return {
            "silence": True,
            "signal_state": outcome.signal_state.value,
            "clear_display": outcome.clear_display,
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
    }
