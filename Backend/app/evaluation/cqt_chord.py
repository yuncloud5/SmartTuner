"""Locked Stage 4 CQT chord evaluator for steady public guitar clips.

This evaluator is intentionally separate from the 256 ms realtime STFT path.
Its 768 ms observation window was selected on GuitarSet development performers
00-01 and therefore cannot satisfy the product's 500 ms stable-display target.
Keeping the identifier and configuration explicit prevents an offline accuracy
number from being presented as realtime latency evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

import librosa
import numpy as np

from app.chord.classifier import ChordTemplateClassifier
from app.chord.recognizer import ChordFeatureResult, ChordRecognizer
from app.evaluation.chord import ChordEvaluator


STAGE4_SAMPLE_RATE = 16_000
STAGE4_WINDOW_SECONDS = 0.768
STAGE4_WINDOW_SIZE = 12_288
STAGE4_HOP_LENGTH = 256
STAGE4_FMIN_NOTE = "C2"
STAGE4_N_OCTAVES = 5
STAGE4_BINS_PER_OCTAVE = 36


@dataclass(frozen=True)
class CqtChromaFeatures(ChordFeatureResult):
    """Twelve-bin mean CQT chroma plus parameters needed for audit."""

    chroma: np.ndarray
    hop_length: int
    frame_count: int
    fmin_hz: float
    n_octaves: int
    bins_per_octave: int


class Stage4CqtChromaExtractor:
    """Extract the development-locked steady-chord CQT feature."""

    def __init__(
        self,
        sample_rate: int = STAGE4_SAMPLE_RATE,
        *,
        window_seconds: float = STAGE4_WINDOW_SECONDS,
    ) -> None:
        if sample_rate != STAGE4_SAMPLE_RATE:
            raise ValueError(
                "Stage 4 CQT evaluator is locked to 16000 Hz; " f"got {sample_rate}"
            )
        self._sample_rate = sample_rate
        self._fmin_hz = float(librosa.note_to_hz(STAGE4_FMIN_NOTE))
        if not 0.256 <= window_seconds <= STAGE4_WINDOW_SECONDS:
            raise ValueError("CQT experiment window_seconds must be in [0.256, 0.768]")
        self._window_seconds = window_seconds
        self._analysis_window_size = (
            math.ceil(window_seconds * sample_rate / 1024) * 1024
        )

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

    @property
    def analysis_window_size(self) -> int:
        return self._analysis_window_size

    def extract(self, audio: np.ndarray) -> CqtChromaFeatures:
        """Fold a fine CQT to 12 pitch classes and average across the clip."""
        if not isinstance(audio, np.ndarray):
            raise TypeError("audio must be numpy.ndarray")
        if audio.ndim != 1:
            raise ValueError("Stage 4 CQT extractor requires mono 1-D audio")
        if audio.size < self._analysis_window_size:
            raise ValueError(
                f"audio requires {self._analysis_window_size} samples, got {audio.size}"
            )
        window = np.asarray(audio[-self._analysis_window_size :], dtype=np.float32)
        if not np.all(np.isfinite(window)):
            raise ValueError("audio samples must be finite")
        frames = librosa.feature.chroma_cqt(
            y=window,
            sr=self._sample_rate,
            hop_length=STAGE4_HOP_LENGTH,
            fmin=self._fmin_hz,
            n_octaves=STAGE4_N_OCTAVES,
            bins_per_octave=STAGE4_BINS_PER_OCTAVE,
            tuning=0.0,
            norm=None,
        )
        chroma = np.mean(frames, axis=1, dtype=np.float64)
        chroma = np.nan_to_num(chroma, nan=0.0, posinf=0.0, neginf=0.0)
        norm = float(np.linalg.norm(chroma))
        if norm <= np.finfo(np.float64).eps:
            raise ValueError("CQT chroma energy is zero")
        chroma /= norm
        return CqtChromaFeatures(
            chroma=chroma,
            hop_length=STAGE4_HOP_LENGTH,
            frame_count=int(frames.shape[1]),
            fmin_hz=self._fmin_hz,
            n_octaves=STAGE4_N_OCTAVES,
            bins_per_octave=STAGE4_BINS_PER_OCTAVE,
        )


class Stage4CqtChordEvaluator(ChordEvaluator):
    """Evaluate locked steady clips without changing the realtime product path."""

    algorithm_identifier = "chord-cqt36-mean-template-stage4-steady-v1"
    evaluation_config = {
        "feature": "librosa.feature.chroma_cqt",
        "evidence_scope": "offline-steady-clip-not-realtime",
        "analysis_window_seconds": STAGE4_WINDOW_SECONDS,
        "analysis_window_size": STAGE4_WINDOW_SIZE,
        "feature_hop_length": STAGE4_HOP_LENGTH,
        "fmin_note": STAGE4_FMIN_NOTE,
        "n_octaves": STAGE4_N_OCTAVES,
        "bins_per_octave": STAGE4_BINS_PER_OCTAVE,
        "frame_aggregation": "arithmetic_mean",
        "tuning": 0.0,
        "minimum_similarity": 0.575,
        "minimum_margin": 0.0,
        "minimum_chord_tone_ratio": 0.35,
        "minimum_confidence": 0.45,
        "selection_source": "GuitarSet development performers 00-01 only",
    }

    def __init__(self, sample_rate: int = STAGE4_SAMPLE_RATE) -> None:
        extractor = Stage4CqtChromaExtractor(sample_rate)
        classifier = ChordTemplateClassifier(
            minimum_similarity=0.575,
            minimum_margin=0.0,
            minimum_chord_tone_ratio=0.35,
            minimum_confidence=0.45,
        )
        super().__init__(
            sample_rate=sample_rate,
            recognizer=ChordRecognizer(
                sample_rate=sample_rate,
                extractor=extractor,
                classifier=classifier,
            ),
        )
