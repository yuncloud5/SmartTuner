"""High-register spectral assist for the piano pitch path.

Why this exists: for high piano notes the YIN difference function is
flat at the true period, so full-range YIN locks onto spurious low
minima (observed: C8 read as ~165 Hz, B6 as ~166 Hz, F#7 an octave low),
while the magnitude spectrum shows a strong, correct fundamental peak.
The assist corrects that case and declines everything else.

Contract (conservative by construction):

- it only fires at or above ``floor_hz`` (default 1500 Hz), so low and
  middle registers - where the strongest spectral peak is usually a
  harmonic rather than the fundamental - keep the plain YIN answer;
- it declines when a peak at P/2 or P/3 reaches ``guard_ratio`` of the
  strongest peak, i.e. when the strongest peak is itself explained as a
  harmonic of a lower note;
- it never invents a pitch where YIN found none: callers apply it only
  to a valid YIN estimate, so noise that YIN rejects stays rejected
  (verified: zero additional false positives on deterministic white
  noise probes).
"""

from __future__ import annotations

import math

import numpy as np


def high_register_f0(
    audio: np.ndarray,
    sample_rate: int,
    *,
    fmin: float,
    fmax: float,
    floor_hz: float = 1500.0,
    guard_ratio: float = 0.30,
) -> float:
    """Return a corrected f0 for strong high-register tones, else ``0.0``.

    Parameters
    ----------
    audio:
        Preprocessed mono frame (the same window the YIN call used).
    sample_rate:
        Sample rate of ``audio`` in Hz.
    fmin, fmax:
        Valid pitch range; a candidate outside it declines the assist.
    floor_hz:
        Minimum strongest-peak frequency for the assist to apply.
    guard_ratio:
        Subharmonic guard: decline when a peak at P/2 or P/3 reaches this
        fraction of the strongest peak's magnitude.
    """
    if audio.ndim != 1 or audio.size < 16:
        return 0.0

    windowed = audio * np.hanning(audio.size)
    spectrum = np.abs(np.fft.rfft(windowed))
    freqs = np.fft.rfftfreq(audio.size, 1 / sample_rate)
    if spectrum.size < 4 or spectrum.max() <= 0.0:
        return 0.0

    strongest_index = int(np.argmax(spectrum))
    strongest = float(spectrum[strongest_index])
    peak_hz = float(freqs[strongest_index])
    if peak_hz < floor_hz or peak_hz > fmax:
        return 0.0

    def magnitude_near(center: float) -> float:
        half_width = max(8.0, peak_hz * 0.02)
        mask = (freqs >= center - half_width) & (freqs <= center + half_width)
        return float(spectrum[mask].max()) if mask.any() else 0.0

    for divisor in (2, 3):
        if magnitude_near(peak_hz / divisor) >= guard_ratio * strongest:
            return 0.0

    if 1 <= strongest_index < spectrum.size - 1:
        alpha = math.log(float(spectrum[strongest_index - 1]) + 1e-12)
        beta = math.log(float(spectrum[strongest_index]) + 1e-12)
        gamma = math.log(float(spectrum[strongest_index + 1]) + 1e-12)
        denominator = alpha - 2.0 * beta + gamma
        if denominator != 0.0:
            delta = 0.5 * (alpha - gamma) / denominator
            bin_width = float(freqs[1] - freqs[0])
            peak_hz = float(freqs[strongest_index] + delta * bin_width)

    if peak_hz < fmin or peak_hz > fmax:
        return 0.0
    return peak_hz
