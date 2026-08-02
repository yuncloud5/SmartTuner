"""Unit tests for deterministic Stage 4 experiment helpers."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from scripts.run_stage4_experiments import (
    add_white_noise,
    jitter_rate,
    run_experiments,
    synthetic_chord,
)


def test_white_noise_is_deterministic_and_matches_requested_snr() -> None:
    time = np.arange(16_000, dtype=np.float64) / 16_000
    audio = np.asarray(0.2 * np.sin(2 * np.pi * 220 * time), dtype=np.float32)

    first = add_white_noise(audio, "sample-a", 20.0)
    second = add_white_noise(audio, "sample-a", 20.0)
    noise = first.astype(np.float64) - audio.astype(np.float64)
    measured = 20 * np.log10(
        np.sqrt(np.mean(audio.astype(np.float64) ** 2)) / np.sqrt(np.mean(noise**2))
    )

    assert np.array_equal(first, second)
    assert measured == pytest.approx(20.0, abs=1e-4)
    assert not np.array_equal(first, add_white_noise(audio, "sample-b", 20.0))


def test_jitter_rate_has_explicit_empty_and_transition_denominators() -> None:
    assert jitter_rate([]) is None
    assert jitter_rate(["C_major"]) is None
    assert jitter_rate(["C_major", "C_major", "G_major"]) == 0.5


def test_synthetic_comparison_chord_is_fixed_finite_and_non_silent() -> None:
    first = synthetic_chord("C_major")
    second = synthetic_chord("C_major")

    assert first.shape == (12_288,)
    assert first.dtype == np.float32
    assert np.array_equal(first, second)
    assert np.all(np.isfinite(first))
    assert np.sqrt(np.mean(first.astype(np.float64) ** 2)) > 1e-3


def test_experiment_refuses_workspace_or_implicit_output(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="explicit non-root"):
        run_experiments(tmp_path / "manifest.csv", Path.cwd())
