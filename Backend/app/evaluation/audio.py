"""Deterministic file loading, clipping, downmixing, and resampling."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly
import soundfile as sf

from app.evaluation.errors import AudioLoadError
from app.evaluation.manifest import ManifestRow

RESAMPLE_METHOD = "scipy.signal.resample_poly-polyphase"


def load_audio(
    row: ManifestRow,
    manifest_path: str | Path,
    target_sample_rate: int = 16000,
) -> np.ndarray:
    """Return contiguous mono float32 audio at ``target_sample_rate``.

    Channels are averaged in float64. Clip boundaries use nearest-sample
    rounding at the source rate. Resampling uses SciPy's deterministic
    polyphase FIR implementation with the exact reduced integer ratio.
    """
    if target_sample_rate <= 0:
        raise ValueError("target_sample_rate must be > 0")
    audio_path = (Path(manifest_path).resolve().parent / row.audio_path).resolve()
    try:
        audio, source_sample_rate = sf.read(
            audio_path, dtype="float32", always_2d=True
        )
    except (OSError, RuntimeError, ValueError) as error:
        raise AudioLoadError(
            f"cannot decode sample {row.sample_id!r}: {error}"
        ) from error
    mono = np.mean(audio, axis=1, dtype=np.float64)

    start = (
        0
        if row.offset_seconds is None
        else int(round(row.offset_seconds * source_sample_rate))
    )
    stop = len(mono)
    if row.duration_seconds is not None:
        stop = start + int(round(row.duration_seconds * source_sample_rate))
    if start >= len(mono) or stop > len(mono):
        raise AudioLoadError(
            f"clip bounds exceed audio duration for sample {row.sample_id!r}"
        )
    mono = mono[start:stop]
    if mono.size == 0:
        raise AudioLoadError(f"clip is empty for sample {row.sample_id!r}")

    if source_sample_rate != target_sample_rate:
        divisor = math.gcd(source_sample_rate, target_sample_rate)
        try:
            mono = resample_poly(
                mono,
                up=target_sample_rate // divisor,
                down=source_sample_rate // divisor,
                padtype="constant",
            )
        except (ValueError, RuntimeError) as error:
            raise AudioLoadError(
                f"cannot resample sample {row.sample_id!r}: {error}"
            ) from error
    return np.ascontiguousarray(mono, dtype=np.float32)
