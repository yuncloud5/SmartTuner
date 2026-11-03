"""Development-only prototype of the three candidate piano improvements.

Measures the effect on the fixed Iowa 33-file diagnostic set of:
1. onset-aligned clips (prediction-independent energy onset + guard),
2. a lower raw-RMS silence gate for the piano path,
3. a conservative spectral subharmonic (octave-up) correction.

This script does not modify product behavior; it only informs the
design decision before any product change is made.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
import sys

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.pitch.pitch_detector import PitchDetector  # noqa: E402
from app.music.note_converter import frequency_to_note, note_name_to_midi  # noqa: E402

SR = 16000
FMIN = 27.5
FMAX = 4400.0
FRAME = 4096
ONSET_GUARD_S = 0.020
CLIP_DURATION = 0.512


def analysis_window(sample_rate: int) -> int:
    import math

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


def band_magnitude(spectrum: np.ndarray, freqs: np.ndarray, center: float, half_width_hz: float = 25.0) -> float:
    low = center - half_width_hz
    high = center + half_width_hz
    mask = (freqs >= low) & (freqs <= high)
    if not mask.any():
        return 0.0
    return float(spectrum[mask].max())


def octave_corrected(f0: float, audio: np.ndarray, sample_rate: int = SR) -> tuple[float, bool]:
    """Return (f0, corrected). Shift up one octave only when the candidate
    itself has negligible spectral energy (a subharmonic artifact), i.e.
    magnitude near f0 is far below magnitude near 2*f0."""
    if f0 <= 0:
        return f0, False
    spectrum = np.abs(np.fft.rfft(audio * np.hanning(len(audio))))
    freqs = np.fft.rfftfreq(len(audio), 1 / sample_rate)
    current = f0
    for _ in range(3):
        doubled = current * 2.0
        if doubled > FMAX:
            break
        mag_f = band_magnitude(spectrum, freqs, current)
        mag_2f = band_magnitude(spectrum, freqs, doubled)
        if mag_2f <= 0 or mag_f > 0.25 * mag_2f:
            break
        current = doubled
    return current, current != f0


def evaluate(rows, dataset_root: Path, mode: str, sample_rate: int = SR) -> dict:
    frame = analysis_window(sample_rate)
    detector = PitchDetector(
        sample_rate=sample_rate, fmin=FMIN, fmax=FMAX, frame_length=frame, center=False
    )
    gate = 1e-3 if mode == "fixed-clip" else 3e-4
    correct = mode == "all-fixes"
    onset_align = mode != "fixed-clip"
    clip_length = int(round(CLIP_DURATION * sample_rate))

    correct_count = 0
    recognized = 0
    total = 0
    details = []
    for row in rows:
        total += 1
        expected_midi = note_name_to_midi(row["label"])
        mono = load_full(dataset_root / row["audio_path"], sample_rate)
        if onset_align:
            start = onset_sample(mono, sample_rate) + int(ONSET_GUARD_S * sample_rate)
        else:
            start = int(round(0.150 * sample_rate))
        clip = mono[start : start + clip_length]
        raw_rms = float(np.sqrt(np.mean(clip.astype(np.float64) ** 2)))
        if clip.size < frame or raw_rms < gate:
            details.append((row["sample_id"], row["label"], "-", "reject"))
            continue
        from app.audio.preprocess import preprocess

        processed = preprocess(clip, apply_dc_removal=True, apply_normalization=True)
        f0 = detector.detect(processed)
        if f0 == 0.0:
            details.append((row["sample_id"], row["label"], "-", "reject"))
            continue
        if correct:
            f0, _ = octave_corrected(f0, processed, sample_rate)
        note = frequency_to_note(f0)
        recognized += 1
        ok = note.midi_note == expected_midi
        correct_count += ok
        details.append((row["sample_id"], row["label"], note.note_name, "ok" if ok else "wrong"))
    return {
        "mode": mode,
        "sample_rate": sample_rate,
        "accuracy": correct_count / total,
        "coverage": recognized / total,
        "correct": correct_count,
        "recognized": recognized,
        "total": total,
        "details": details,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--dataset-root", type=Path, required=True)
    args = parser.parse_args()

    rows = list(csv.DictReader(args.manifest.open(encoding="utf-8")))

    for sample_rate in (16000, 44100):
        result = evaluate(rows, args.dataset_root, "onset+gate", sample_rate)
        print(
            f"[onset+gate @{sample_rate:5d}Hz] acc={result['accuracy']:.4f} "
            f"cov={result['coverage']:.4f} correct={result['correct']}/{result['total']}"
        )
        print("  remaining failures:")
        for sample_id, label, predicted, status in result["details"]:
            if status != "ok":
                print(f"    {sample_id:24s} expected={label:5s} predicted={predicted:5s} {status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
