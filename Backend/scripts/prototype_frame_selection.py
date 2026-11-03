"""Development-only prototype: spectral-scored YIN frame selection.

Observation from the C8 debug: librosa.yin returns one f0 per frame; for
high piano notes most frames lock onto subharmonics while one frame is
correct, and the median discards the correct frame.

Prototype rule (conservative, never invents frequencies):
1. run YIN over the clip (per-frame f0 values),
2. score every finite frame f0 by weighted harmonic support in the
   magnitude spectrum (own band + harmonics 2..6, requiring own energy),
3. pick the frame with the highest score; fall back to the median when
   no frame has spectral support.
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


def frame_score(f0: float, spectrum: np.ndarray, freqs: np.ndarray) -> float:
    half_width = max(6.0, f0 * 0.02)

    def mag_near(center: float) -> float:
        mask = (freqs >= center - half_width) & (freqs <= center + half_width)
        return float(spectrum[mask].max()) if mask.any() else 0.0

    own = mag_near(f0)
    if own <= 0:
        return 0.0
    score = own
    for harmonic in range(2, 7):
        target = f0 * harmonic
        if target > freqs[-1]:
            break
        score += mag_near(target) / harmonic
    return score


def lowest_significant_peak(spectrum: np.ndarray, freqs: np.ndarray) -> float:
    """Lowest local maximum above 5% of the global maximum."""
    threshold = 0.05 * spectrum.max()
    for index in range(2, len(spectrum) - 2):
        if (
            spectrum[index] >= spectrum[index - 1]
            and spectrum[index] >= spectrum[index + 1]
            and spectrum[index] > threshold
        ):
            return float(freqs[index])
    return 0.0


def explains_lowest_peak(f0: float, lowest_peak: float) -> bool:
    """The candidate must explain the lowest significant peak as one of its
    first three harmonics; otherwise it skips the note's foundation."""
    if lowest_peak <= 0:
        return True
    for harmonic in (1, 2, 3):
        target = f0 * harmonic
        if target > 0 and abs(1200 * math.log2(lowest_peak / target)) <= 100:
            return True
    return False


def select_f0(clip: np.ndarray, sample_rate: int, frame: int) -> float:
    f0_frames = librosa.yin(
        y=clip,
        fmin=FMIN,
        fmax=FMAX,
        sr=sample_rate,
        frame_length=frame,
        center=False,
    )
    valid = f0_frames[np.isfinite(f0_frames)]
    if valid.size == 0:
        return 0.0
    median_f0 = float(np.median(valid))
    if median_f0 < FMIN or median_f0 > FMAX:
        return 0.0

    spectrum = np.abs(np.fft.rfft(clip * np.hanning(len(clip))))
    freqs = np.fft.rfftfreq(len(clip), 1 / sample_rate)
    lowest_peak = lowest_significant_peak(spectrum, freqs)
    best_f0 = 0.0
    best_score = 0.0
    for value in valid:
        f0 = float(value)
        if f0 < FMIN or f0 > FMAX:
            continue
        if not explains_lowest_peak(f0, lowest_peak):
            continue
        score = frame_score(f0, spectrum, freqs)
        if score > best_score:
            best_score = score
            best_f0 = f0
    if best_f0 == 0.0:
        return round(median_f0, 1)
    return round(best_f0, 1)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--sample-rate", type=int, default=16000)
    args = parser.parse_args()

    rows = list(csv.DictReader(args.manifest.open(encoding="utf-8")))
    frame = analysis_window(args.sample_rate)
    clip_length = int(round(CLIP_DURATION * args.sample_rate))

    correct = 0
    failures = []
    for row in rows:
        expected = note_name_to_midi(row["label"])
        mono = load_full(args.dataset_root / row["audio_path"], args.sample_rate)
        start = onset_sample(mono, args.sample_rate) + int(ONSET_GUARD_S * args.sample_rate)
        clip = mono[start : start + clip_length]
        raw_rms = float(np.sqrt(np.mean(clip.astype(np.float64) ** 2)))
        if clip.size < frame or raw_rms < 1e-3:
            failures.append((row["sample_id"], row["label"], "reject"))
            continue
        processed = preprocess(clip, apply_dc_removal=True, apply_normalization=True).astype(np.float32)
        f0 = select_f0(processed, args.sample_rate, frame)
        if f0 == 0.0:
            failures.append((row["sample_id"], row["label"], "reject"))
            continue
        note = frequency_to_note(f0)
        if note.midi_note == expected:
            correct += 1
        else:
            failures.append((row["sample_id"], row["label"], note.note_name))
    print(f"[frame-select @{args.sample_rate}Hz] acc={correct / len(rows):.4f} correct={correct}/{len(rows)}")
    for sample_id, label, predicted in failures:
        print(f"    {sample_id:24s} expected={label:5s} predicted={predicted}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
