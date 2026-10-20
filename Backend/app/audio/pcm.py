"""Shared WebSocket PCM decoding rules."""

from __future__ import annotations

import json

import numpy as np


def decode_float32_frame(
    data: bytes,
    *,
    allow_json: bool = False,
) -> np.ndarray:
    """Decode one mono little-endian float32 frame.

    Binary PCM is the production protocol.  ``allow_json`` exists only for
    the legacy tuner diagnostic client and is intentionally disabled for the
    piano and chord endpoints.
    """
    if not data:
        raise ValueError("音频数据必须是 float32 PCM")

    try:
        decoded = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        decoded = None
    if isinstance(decoded, list):
        if not allow_json:
            raise ValueError("音频数据必须是 float32 PCM")
        try:
            audio = np.asarray(decoded, dtype=np.float32)
        except (TypeError, ValueError) as exc:
            raise ValueError("音频数据必须是 float32 PCM") from exc
        if audio.ndim != 1 or audio.size == 0:
            raise ValueError("音频数据必须是 float32 PCM")
        if not np.all(np.isfinite(audio)):
            raise ValueError("音频样本必须全部为有限数值")
        return np.ascontiguousarray(audio)

    if len(data) % np.dtype("<f4").itemsize != 0:
        raise ValueError("音频数据必须是 float32 PCM")

    audio = np.frombuffer(data, dtype="<f4").copy()
    if audio.size == 0:
        raise ValueError("音频数据必须是 float32 PCM")
    if not np.all(np.isfinite(audio)):
        raise ValueError("音频样本必须全部为有限数值")
    return audio
