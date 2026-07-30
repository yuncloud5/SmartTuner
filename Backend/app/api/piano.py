"""REST API for 88-key piano single-note recognition."""

from __future__ import annotations

import numpy as np
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.piano.recognizer import PianoRecognizer


class PianoAnalyzeRequest(BaseModel):
    audio: list[float] = Field(..., min_length=1, description="单声道 float PCM")
    sample_rate: int = Field(default=16000, gt=0)


class PianoNoteResponse(BaseModel):
    frequency: float
    note: str
    midi_note: int
    target_frequency: float
    cents_error: float


router = APIRouter(prefix="/api/piano", tags=["piano"])


@router.post("/analyze", response_model=PianoNoteResponse)
async def analyze_piano_note(request: PianoAnalyzeRequest) -> PianoNoteResponse:
    """Detect the nearest piano key from a single PCM clip."""
    audio = np.asarray(request.audio, dtype=np.float32)
    try:
        result = PianoRecognizer(request.sample_rate).process(audio)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"音频分析失败: {exc}",
        ) from exc
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="未检测到 A0-C8 范围内的有效单音",
        )
    return PianoNoteResponse(
        frequency=result.frequency,
        note=result.note_name,
        midi_note=result.midi_note,
        target_frequency=result.target_frequency,
        cents_error=result.cents_error,
    )
