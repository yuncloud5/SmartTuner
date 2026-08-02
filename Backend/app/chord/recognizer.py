"""Product orchestration for one independent major/minor chord window."""

from __future__ import annotations

from typing import Protocol

import numpy as np

from app.audio.preprocess import preprocess
from app.chord.classifier import ChordTemplateClassifier
from app.chord.features import StftChromaExtractor
from app.chord.models import ChordResult, rejected_chord_result


class ChordFeatureResult(Protocol):
    """Minimum feature shape consumed by the shared template classifier."""

    chroma: np.ndarray


class ChromaExtractor(Protocol):
    """Structural interface implemented by both product STFT and Stage 4 CQT."""

    @property
    def sample_rate(self) -> int: ...

    @property
    def analysis_window_size(self) -> int: ...

    def extract(self, audio: np.ndarray) -> ChordFeatureResult: ...


class ChordRecognizer:
    """Run raw-energy gating, STFT chroma, templates, confidence, and rejection."""

    def __init__(
        self,
        sample_rate: int = 16000,
        *,
        silence_threshold: float = 1e-3,
        extractor: ChromaExtractor | None = None,
        classifier: ChordTemplateClassifier | None = None,
    ) -> None:
        if silence_threshold < 0:
            raise ValueError("silence_threshold 不能小于 0")
        self._extractor = extractor or StftChromaExtractor(sample_rate=sample_rate)
        # Feature extractors are deliberately duck-typed so Stage 4 can compare
        # STFT and CQT while reusing the exact same energy gate, preprocessing,
        # classifier, and reject orchestration.  Runtime checks keep failures
        # local and explicit without coupling product code to experiment types.
        if not all(
            hasattr(self._extractor, attribute)
            for attribute in ("sample_rate", "analysis_window_size", "extract")
        ):
            raise TypeError(
                "extractor must provide sample_rate, analysis_window_size, and extract"
            )
        if self._extractor.sample_rate != sample_rate:
            raise ValueError("extractor.sample_rate 必须与 recognizer 一致")
        self._classifier = classifier or ChordTemplateClassifier()
        self._sample_rate = sample_rate
        self._silence_threshold = silence_threshold

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

    @property
    def analysis_window_size(self) -> int:
        return self._extractor.analysis_window_size

    def process(self, audio: np.ndarray) -> ChordResult:
        """Analyze the newest complete window without adding temporal voting."""
        if not isinstance(audio, np.ndarray):
            raise TypeError("audio 必须为 numpy.ndarray")
        if audio.size == 0:
            raise ValueError("audio 不能为空数组")
        if audio.ndim == 2:
            if audio.shape[1] != 1:
                raise ValueError("和弦识别只支持单声道音频")
            audio = audio[:, 0]
        elif audio.ndim != 1:
            raise ValueError("和弦识别只支持一维或单列二维单声道音频")
        if not np.all(np.isfinite(audio)):
            raise ValueError("音频样本必须全部为有限数值")
        if audio.size < self.analysis_window_size:
            return rejected_chord_result("insufficient_audio")

        window = np.asarray(audio[-self.analysis_window_size :], dtype=np.float32)
        raw_rms = float(np.sqrt(np.mean(window.astype(np.float64) ** 2)))
        if raw_rms < self._silence_threshold:
            return rejected_chord_result("silence")

        prepared = preprocess(window)
        # A legal PCM window may contain only a DC offset. The raw RMS gate
        # cannot identify that case, but after de-meaning there is no spectral
        # information to classify; return an explicit no-chord result instead
        # of surfacing a feature-extractor ValueError as an API failure.
        if not np.any(prepared):
            return rejected_chord_result("low_spectral_energy")
        features = self._extractor.extract(prepared)
        return self._classifier.classify(features.chroma)
