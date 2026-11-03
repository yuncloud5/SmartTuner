"""Development-only prototype: high-register spectral fallback for piano.

Observation from CMNDF debugging: for high piano notes the normalized
difference function is flat at the true period (no usable minimum), so
full-range YIN locks onto spurious low minima, while the magnitude
spectrum shows a strong, correct fundamental peak.

Prototype rule (piano path only, never touches guitar):
after YIN, if the strongest spectral peak P is at or above 1500 Hz and
no peak at P/2 or P/3 reaches 30% of P's magnitude, replace f0 with the
parabolically interpolated P. Otherwise keep YIN's answer unchanged.
"""

from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path
import sys

import numpy as np
import librosa
import soundfile as sf
from scipy.signal import resample_poly

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.audio.preprocess import preprocess  # noqa: E402
from app.music.note_converter import frequency_to_note, note_name_to_midi  # noqa: E402

FMIN = 27.5
FMAX = 4400.0
HIGH_REGISTER_FLOOR_HZ = 1500.0
SUBHARMONIC_GUARD_RATIO = 0.30
CLIP_DURATION_SECONDS = 0.512
ONSET_GUARD_SECONDS = 0.020


def analysis_window(sample_rate: int) -> int:
    minimum = math.ceil(7.0 * sample_rate / FMIN)
    return max(4096, math.ceil(minimum / 1024) * 1024)


def load_full(path: Path, target_sr: int) -> np.ndarray:
    audio, sr = sf.read(str(path), dtype="float32", always_2d=True)
    mono = audio.mean(axis=1)
    if sr == target_sr:
        return mono.astype(np.float32)
    gcd = np.gcd(sr, target_sr)
    return resample_poly(mono, target_sr // gcd, sr // gcd).astype(np.float32)


def onset_sample(mono: np.ndarray, sample_rate: int) -> int:
    frame = max(1, int(0.01 * sample_rate))
    peak = np.abs(mono).max()
    if peak <= 0:
        return 0
    threshold = peak * 10 ** (-40 / 20)
    for start in range(0, len(mono) - frame + 1, frame):
        if np.sqrt(np.mean(mono[start : start + frame] ** 2)) >= threshold:
            return start
    return 0


def spectral_peak_f0(clip: np.ndarray, sample_rate: int) -> float:
    """Return the strongest peak when it is safe to treat it as f0."""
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

    # parabolic interpolation around the strongest bin
    if 1 <= strongest_index < len(spectrum) - 1:
        alpha = math.log(spectrum[strongest_index - 1] + 1e-12)
        beta = math.log(spectrum[strongest_index] + 1e-12)
        gamma = math.log(spectrum[strongest_index + 1] + 1e-12)
        denominator = alpha - 2 * beta + gamma
        delta = 0.5 * (alpha - gamma) / denominator if denominator != 0 else 0.0
        bin_width = freqs[1] - freqs[0]
        peak_hz = float(freqs[strongest_index] + delta * bin_width)
    return peak_hz


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--sample-rate", type=int, default=16000)
    args = parser.parse_args()

    rows = list(csv.DictReader(args.manifest.open(encoding="utf-8")))
    frame = analysis_window(args.sample_rate)
    clip_length = int(round(CLIP_DURATION_SECONDS * args.sample_rate))

    baseline_correct = 0
    patched_correct = 0
    overrides = 0
    changes = []
    for row in rows:
        expected = note_name_to_midi(row["label"])
        mono = load_full(args.dataset_root / row["audio_path"], args.sample_rate)
        start = onset_sample(mono, args.sample_rate) + int(ONSET_GUARD_SECONDS * args.sample_rate)
        clip = mono[start : start + clip_length]
        if clip.size < frame:
            continue
        processed = preprocess(clip, apply_dc_removal=True, apply_normalization=True).astype(np.float32)
        f0_frames = librosa.yin(
            y=processed, fmin=FMIN, fmax=FMAX, sr=args.sample_rate,
            frame_length=frame, center=False,
        )
        valid = f0_frames[np.isfinite(f0_frames)]
        if valid.size == 0:
            continue
        yin_f0 = float(np.median(valid))
        baseline_note = frequency_to_note(yin_f0)
        baseline_correct += baseline_note.midi_note == expected

        patched_f0 = spectral_peak_f0(processed, args.sample_rate)
        if patched_f0 > 0:
            overrides += 1
            patched_note = frequency_to_note(patched_f0)
            if patched_note.midi_note != baseline_note.midi_note:
                changes.append(
                    (row["sample_id"], row["label"], baseline_note.note_name, patched_note.note_name)
                )
        else:
            patched_note = baseline_note
        patched_correct += patched_note.midi_note == expected

    total = len(rows)
    print(f"baseline (yin only):      {baseline_correct}/{total} = {baseline_correct / total:.4f}")
    print(f"patched (spectral hi-reg): {patched_correct}/{total} = {patched_correct / total:.4f}")
    print(f"spectral overrides applied: {overrides}")
    print("prediction changes (sample, expected, yin -> patched):")
    for sample_id, label, before, after in changes:
        print(f"    {sample_id:28s} {label:5s} {before:5s} -> {after}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
