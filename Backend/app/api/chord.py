"""REST API and shared serialization for 24-class chord recognition."""

from __future__ import annotations

import asyncio
from functools import lru_cache
from time import perf_counter

import numpy as np
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.chord.features import MAX_CHORD_SAMPLE_RATE, MIN_CHORD_SAMPLE_RATE
from app.chord.models import ChordResult
from app.chord.recognizer import ChordRecognizer
from app.realtime.chord_stabilizer import ChordStabilizationOutcome


class ChordAnalyzeRequest(BaseModel):
    audio: list[float] = Field(..., min_length=1, description="单声道 float PCM")
    sample_rate: int = Field(
        default=16000,
        ge=MIN_CHORD_SAMPLE_RATE,
        le=MAX_CHORD_SAMPLE_RATE,
    )


class ChordCandidateResponse(BaseModel):
    label: str
    root: str
    quality: str
    similarity: float
    chord_tone_ratio: float


class ChordAnalysisResponse(BaseModel):
    recognized: bool
    silence: bool
    label: str | None
    root: str | None
    quality: str | None
    confidence: float
    similarity: float
    margin: float
    chord_tone_ratio: float
    candidates: list[ChordCandidateResponse]
    rejection_reason: str
    analysis_window_size: int
    analysis_time_ms: float


router = APIRouter(prefix="/api/chord", tags=["chord"])


@lru_cache(maxsize=8)
def _get_chord_recognizer(sample_rate: int) -> ChordRecognizer:
    """Reuse common browser rates without retaining arbitrary rates forever."""
    return ChordRecognizer(sample_rate=sample_rate)


def chord_result_payload(
    result: ChordResult,
    *,
    analysis_window_size: int,
    analysis_time_ms: float,
) -> dict[str, object]:
    """Serialize one raw analysis window for both REST and WebSocket."""
    return {
        "recognized": result.recognized,
        "silence": result.rejection_reason == "silence",
        "label": result.label,
        "root": result.root,
        "quality": result.quality.value if result.quality is not None else None,
        "confidence": result.confidence,
        "similarity": result.similarity,
        "margin": result.margin,
        "chord_tone_ratio": result.chord_tone_ratio,
        "candidates": [
            {
                "label": candidate.label,
                "root": candidate.root,
                "quality": candidate.quality.value,
                "similarity": candidate.similarity,
                "chord_tone_ratio": candidate.chord_tone_ratio,
            }
            for candidate in result.candidates
        ],
        "rejection_reason": result.rejection_reason,
        "analysis_window_size": analysis_window_size,
        "analysis_time_ms": round(analysis_time_ms, 6),
    }


def chord_stabilization_payload(
    outcome: ChordStabilizationOutcome,
    *,
    analysis_window_size: int,
    analysis_time_ms: float,
) -> dict[str, object]:
    """Extend the raw classifier explanation with realtime display semantics.

    REST stays deliberately stateless and uses :func:`chord_result_payload`.
    Only the WebSocket response declares temporal stability, so a caller can
    never mistake one successful analysis window for a settled live result.
    """
    payload = chord_result_payload(
        outcome.result,
        analysis_window_size=analysis_window_size,
        analysis_time_ms=analysis_time_ms,
    )
    payload.update(
        {
            "signal_state": outcome.signal_state.value,
            "stability": outcome.stability,
            "sample_count": outcome.sample_count,
            "clear_display": outcome.clear_display,
        }
    )
    return payload


@router.post("/analyze", response_model=ChordAnalysisResponse)
async def analyze_chord(request: ChordAnalyzeRequest) -> ChordAnalysisResponse:
    """Analyze one independent PCM window; no temporal stability is implied."""
    audio = np.asarray(request.audio, dtype=np.float32)
    try:
        recognizer = _get_chord_recognizer(request.sample_rate)
        started = perf_counter()
        result = await asyncio.to_thread(recognizer.process, audio)
        elapsed_ms = (perf_counter() - started) * 1000.0
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"和弦分析失败: {exc}",
        ) from exc
    return ChordAnalysisResponse.model_validate(
        chord_result_payload(
            result,
            analysis_window_size=recognizer.analysis_window_size,
            analysis_time_ms=elapsed_ms,
        )
    )
