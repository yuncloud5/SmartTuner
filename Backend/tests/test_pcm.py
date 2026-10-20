"""Tests for the shared WebSocket PCM decoder."""

from __future__ import annotations

import numpy as np
import pytest

from app.audio.pcm import decode_float32_frame


def test_decode_float32_frame_uses_little_endian_and_copies_input() -> None:
    source = np.asarray([0.5, -0.25], dtype="<f4")

    result = decode_float32_frame(source.tobytes())

    assert result.dtype == np.dtype("float32")
    assert result.flags.c_contiguous
    assert result.flags.owndata
    np.testing.assert_allclose(result, source)


@pytest.mark.parametrize("data", [b"", b"\x00", b"\x00\x00\x00"])
def test_decode_float32_frame_rejects_empty_or_partial_binary(data: bytes) -> None:
    with pytest.raises(ValueError, match="float32 PCM"):
        decode_float32_frame(data)


def test_decode_float32_frame_rejects_non_finite_samples() -> None:
    with pytest.raises(ValueError, match="有限数值"):
        decode_float32_frame(np.asarray([np.nan], dtype="<f4").tobytes())


def test_json_fallback_is_explicit() -> None:
    payload = b"[0.25, -0.5]"

    with pytest.raises(ValueError, match="float32 PCM"):
        decode_float32_frame(payload)

    np.testing.assert_allclose(
        decode_float32_frame(payload, allow_json=True),
        np.asarray([0.25, -0.5], dtype=np.float32),
    )
