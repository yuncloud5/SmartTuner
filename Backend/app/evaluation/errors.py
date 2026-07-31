"""Declared recoverable per-sample evaluation failures."""

from __future__ import annotations


class RecoverableSampleError(RuntimeError):
    """A data/sample failure that may be recorded without aborting the run."""

    stage = "sample"


class AudioLoadError(RecoverableSampleError):
    """Audio decoding, clipping, or resampling failed for one sample."""

    stage = "audio_load"


class RecoverablePredictionError(RecoverableSampleError):
    """An evaluator-declared recoverable prediction failure."""

    stage = "prediction"
