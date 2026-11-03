"""Development-only prototype of a spectral-candidate f0 estimator for piano.

Idea: YIN alone locks onto subharmonics for harmonic-rich piano tones in
short windows. The hybrid takes strong spectral peaks as candidates,
requires energy at the candidate frequency itself, and scores candidates
by weighted harmonic support. YIN then refines the winner in a narrow
band. Guitar keeps the plain YIN path; this is piano-only.
"""

from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path
import sys

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.music.note_converter import frequency_to_note, note_name_to_midi  # noqa: E402

FMIN = 27.5
FMAX = 4400.0
ONSET_GUARD_S = 0.020
CLIP_DURATION = 0.512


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


def spectral_f0(clip: np.ndarray, sample_rate: int) -> float:
    """Return the best harmonic-supported f0 candidate, or 0.0."""
    windowed = clip * np.hanning(len(clip))
    spectrum = np.abs(np.fft.rfft(windowed))
    freqs = np.fft.rfftfreq(len(clip), 1 / sample_rate)
    if spectrum.max() <= 0:
        return 0.0

    # Strong spectral peaks (local maxima above 5% of the global max).
    peaks = []
    for index in range(2, len(spectrum) - 2):
        if (
            spectrum[index] >= spectrum[index - 1]
            and spectrum[index] >= spectrum[index + 1]
            and spectrum[index] > 0.05 * spectrum.max()
        ):
            # parabolic interpolation for sub-bin accuracy
            alpha = math.log(spectrum[index - 1] + 1e-12)
            beta = math.log(spectrum[index] + 1e-12)
            gamma = math.log(spectrum[index + 1] + 1e-12)
            delta = 0.5 * (alpha - gamma) / (alpha - 2 * beta + gamma)
            peaks.append((float(freqs[index] + delta * (freqs[1] - freqs[0])), float(spectrum[index])))
    if not peaks:
        return 0.0
    peaks.sort(key=lambda item: item[1], reverse=True)
    top = peaks[:12]

    def mag_near(center: float, half_width: float) -> float:
        mask = (freqs >= center - half_width) & (freqs <= center + half_width)
        return float(spectrum[mask].max()) if mask.any() else 0.0

    best_f = 0.0
    best_score = 0.0
    for peak_hz, _ in top:
        for divisor in (1, 2, 3):
            candidate = peak_hz / divisor
            if candidate < FMIN or candidate > FMAX:
                continue
            half_width = max(6.0, candidate * 0.02)
            own = mag_near(candidate, half_width)
            # the fundamental itself must be present
            if own < 0.10 * spectrum.max():
                continue
            score = 0.0
            for harmonic in range(1, 7):
                score += mag_near(candidate * harmonic, half_width) / harmonic
            if score > best_score:
                best_score = score
                best_f = candidate
    return best_f


def evaluate(rows, dataset_root: Path, sample_rate: int) -> dict:
    frame = analysis_window(sample_rate)
    clip_length = int(round(CLIP_DURATION * sample_rate))
    correct_count = 0
    details = []
    for row in rows:
        expected_midi = note_name_to_midi(row["label"])
        mono = load_full(dataset_root / row["audio_path"], sample_rate)
        start = onset_sample(mono, sample_rate) + int(ONSET_GUARD_S * sample_rate)
        clip = mono[start : start + clip_length]
        raw_rms = float(np.sqrt(np.mean(clip.astype(np.float64) ** 2)))
        if clip.size < frame or raw_rms < 3e-4:
            details.append((row["sample_id"], row["label"], "-", "reject"))
            continue
        f0 = spectral_f0(clip, sample_rate)
        if f0 == 0.0:
            details.append((row["sample_id"], row["label"], "-", "reject"))
            continue
        note = frequency_to_note(f0)
        ok = note.midi_note == expected_midi
        correct_count += ok
        details.append((row["sample_id"], row["label"], note.note_name, "ok" if ok else "wrong"))
    total = len(rows)
    return {"accuracy": correct_count / total, "correct": correct_count, "total": total, "details": details}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--sample-rate", type=int, default=16000)
    args = parser.parse_args()

    rows = list(csv.DictReader(args.manifest.open(encoding="utf-8")))
    result = evaluate(rows, args.dataset_root, args.sample_rate)
    print(f"[spectral-hybrid @{args.sample_rate}Hz] acc={result['accuracy']:.4f} "
          f"correct={result['correct']}/{result['total']}")
    for sample_id, label, predicted, status in result["details"]:
        if status != "ok":
            print(f"    {sample_id:24s} expected={label:5s} predicted={predicted:5s} {status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
