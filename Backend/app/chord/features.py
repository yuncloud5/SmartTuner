"""Short-time power spectrum and 12-bin chroma extraction for chords."""

from __future__ import annotations

from dataclasses import dataclass
import math

import librosa
import numpy as np


MIN_CHORD_SAMPLE_RATE = 8000
MAX_CHORD_SAMPLE_RATE = 192000
CHORD_ANALYSIS_SECONDS = 0.256
CHORD_WINDOW_ALIGNMENT = 1024
CHORD_MINIMUM_WINDOW_SIZE = 4096


def chord_analysis_window_size(sample_rate: int) -> int:
    """Return a roughly 256 ms window aligned with the realtime hop grid."""
    if isinstance(sample_rate, bool) or not isinstance(sample_rate, int):
        raise TypeError("sample_rate 必须为整数")
    if not MIN_CHORD_SAMPLE_RATE <= sample_rate <= MAX_CHORD_SAMPLE_RATE:
        raise ValueError(
            "sample_rate 必须在 "
            f"{MIN_CHORD_SAMPLE_RATE} 到 {MAX_CHORD_SAMPLE_RATE} Hz 之间"
        )
    minimum = max(
        CHORD_MINIMUM_WINDOW_SIZE,
        math.ceil(CHORD_ANALYSIS_SECONDS * sample_rate),
    )
    return math.ceil(minimum / CHORD_WINDOW_ALIGNMENT) * CHORD_WINDOW_ALIGNMENT


def _analysis_fft_size(window_size: int) -> int:
    """Use the largest power-of-two FFT no larger than half the window."""
    return 1 << math.floor(math.log2(window_size // 2))


@dataclass(frozen=True)
class ChromaFeatures:
    """Time-aggregated chroma with the spectral parameters that produced it."""

    chroma: np.ndarray
    n_fft: int
    hop_length: int
    frame_count: int


class StftChromaExtractor:
    """Extract a normalized chroma vector from an already prepared mono window."""

    def __init__(self, sample_rate: int = 16000) -> None:
        self._sample_rate = sample_rate
        self._analysis_window_size = chord_analysis_window_size(sample_rate)
        self._n_fft = _analysis_fft_size(self._analysis_window_size)
        self._hop_length = self._n_fft // 4

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

    @property
    def analysis_window_size(self) -> int:
        return self._analysis_window_size

    def extract(self, audio: np.ndarray) -> ChromaFeatures:
        """Compute STFT power, fold it to pitch classes, and aggregate in time."""
        if not isinstance(audio, np.ndarray):
            raise TypeError("audio 必须为 numpy.ndarray")
        if audio.ndim != 1:
            raise ValueError("色度提取只支持一维单声道音频")
        if audio.size < self._analysis_window_size:
            raise ValueError(
                "音频不足一个和弦分析窗口: "
                f"需要 {self._analysis_window_size}，实际 {audio.size}"
            )
        window = np.asarray(
            audio[-self._analysis_window_size :],
            dtype=np.float32,
        )
        if not np.all(np.isfinite(window)):
            raise ValueError("音频样本必须全部为有限数值")

        # Chords are multi-pitch, so the product path deliberately uses an STFT
        # power spectrum instead of the monophonic YIN detector.
        spectrum = librosa.stft(
            y=window,
            n_fft=self._n_fft,
            hop_length=self._hop_length,
            window="hann",
            center=False,
        )
        power_spectrum = np.abs(spectrum) ** 2
        chroma_frames = librosa.feature.chroma_stft(
            S=power_spectrum,
            sr=self._sample_rate,
            n_fft=self._n_fft,
            hop_length=self._hop_length,
            # The product baseline uses twelve-tone A440 templates. Fixing the
            # offset avoids unstable tuning estimates on noise/no-chord input;
            # measured tuning compensation belongs in the Stage 4 experiment.
            tuning=0.0,
            norm=None,
        )
        chroma = np.median(chroma_frames, axis=1).astype(np.float64)
        chroma = np.nan_to_num(chroma, nan=0.0, posinf=0.0, neginf=0.0)
        norm = float(np.linalg.norm(chroma))
        if norm <= np.finfo(np.float64).eps:
            raise ValueError("色度特征能量为零")
        chroma /= norm
        return ChromaFeatures(
            chroma=chroma,
            n_fft=self._n_fft,
            hop_length=self._hop_length,
            frame_count=int(chroma_frames.shape[1]),
        )
