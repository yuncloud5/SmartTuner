"""Development-only noise safety probe for the patched piano pipeline.

The high-register spectral fallback must not recognize noise that the
YIN path rejects. This probe runs the full patched decision chain
(gate -> preprocess -> YIN -> spectral high-register assist) on digital
silence and deterministic white noise at several RMS levels, counting
spurious recognized notes. The assist is only allowed to CORRECT a YIN
pitch, never to resurrect a YIN rejection.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys

import numpy as np
import librosa

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.audio.preprocess import preprocess  # noqa: E402
from app.music.note_converter import frequency_to_note  # noqa: E402

FMIN = 27.5
FMAX = 4400.0
GATE = 5e-4
HIGH_REGISTER_FLOOR_HZ = 1500.0
SUBHARMONIC_GUARD_RATIO = 0.30


def analysis_window(sample_rate: int) -> int:
    minimum = math.ceil(7.0 * sample_rate / FMIN)
    return max(4096, math.ceil(minimum / 1024) * 1024)


def spectral_assist(clip: np.ndarray, sample_rate: int) -> float:
    windowed = clip * np.hanning(len(clip))
    spectrum = np.abs(np.fft.rfft(windowed))
    freqs = np.fft.rfftfreq(len(clip), 1 / sample_rate)
    if spectrum.max() <= 0:
        return 0.0
    strongest_index = int(np.argmax(spectrum))
    strongest = float(spectrum[strongest_index])
    if freqs[strongest_index] < HIGH_REGISTER_FLOOR_HZ:
        return 0.0

    def mag_near(center: float, half_width: float) -> float:
        mask = (freqs >= center - half_width) & (freqs <= center + half_width)
        return float(spectrum[mask].max()) if mask.any() else 0.0

    peak_hz = float(freqs[strongest_index])
    half_width = max(8.0, peak_hz * 0.02)
    for divisor in (2, 3):
        if mag_near(peak_hz / divisor, half_width) >= SUBHARMONIC_GUARD_RATIO * strongest:
            return 0.0
    if 1 <= strongest_index < len(spectrum) - 1:
        alpha = math.log(spectrum[strongest_index - 1] + 1e-12)
        beta = math.log(spectrum[strongest_index] + 1e-12)
        gamma = math.log(spectrum[strongest_index + 1] + 1e-12)
        denominator = alpha - 2 * beta + gamma
        delta = 0.5 * (alpha - gamma) / denominator if denominator != 0 else 0.0
        peak_hz = float(freqs[strongest_index] + delta * (freqs[1] - freqs[0]))
    return peak_hz


def patched_predict(clip: np.ndarray, sample_rate: int, frame: int):
    raw_rms = float(np.sqrt(np.mean(clip.astype(np.float64) ** 2)))
    if raw_rms < GATE:
        return None, "gate"
    processed = preprocess(clip, apply_dc_removal=True, apply_normalization=True).astype(np.float32)
    f0_frames = librosa.yin(
        y=processed, fmin=FMIN, fmax=FMAX, sr=sample_rate, frame_length=frame, center=False
    )
    valid = f0_frames[np.isfinite(f0_frames)]
    if valid.size == 0:
        return None, "yin-no-frames"
    yin_f0 = float(np.median(valid))
    if yin_f0 < FMIN or yin_f0 > FMAX:
        return None, "yin-out-of-range"
    assisted = spectral_assist(processed, sample_rate)
    f0 = assisted if assisted > 0 else yin_f0
    return frequency_to_note(f0), "assisted" if assisted > 0 else "yin"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample-rate", type=int, default=16000)
    parser.add_argument("--trials", type=int, default=100)
    args = parser.parse_args()

    frame = analysis_window(args.sample_rate)
    rng = np.random.default_rng(20261103)

    print(f"patched pipeline: gate={GATE:.0e}, assist floor={HIGH_REGISTER_FLOOR_HZ}Hz, "
          f"guard={SUBHARMONIC_GUARD_RATIO}")
    for level in (0.0, 1e-4, 3e-4, 5e-4, 7e-4, 1e-3, 3e-3):
        false_positive = 0
        assisted_fp = 0
        for _ in range(args.trials):
            if level == 0.0:
                noise = np.zeros(frame, dtype=np.float32)
            else:
                noise = (rng.standard_normal(frame) * level).astype(np.float32)
            note, source = patched_predict(noise, args.sample_rate, frame)
            if note is not None:
                false_positive += 1
                if source == "assisted":
                    assisted_fp += 1
        label = "silence" if level == 0.0 else f"rms {level:.0e}"
        print(f"  {label:12s} false_positive={false_positive:3d}/{args.trials} (assisted={assisted_fp})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
