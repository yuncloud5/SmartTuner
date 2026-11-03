"""Development-only probe: librosa.yin trough_threshold sweep on Iowa.

Hypothesis: octave-down errors happen when the true period's CMNDF trough
stays above the default 0.1 threshold, so YIN skips it and accepts the
deeper trough at 2*tau. Sweeping trough_threshold on onset-aligned clips
measures whether relaxing it recovers the high-register failures.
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


def yin_f0(clip: np.ndarray, sample_rate: int, frame: int, trough_threshold: float) -> float:
    f0 = librosa.yin(
        y=clip,
        fmin=FMIN,
        fmax=FMAX,
        sr=sample_rate,
        frame_length=frame,
        center=False,
        trough_threshold=trough_threshold,
    )
    valid = f0[~np.isnan(f0)]
    if valid.size == 0:
        return 0.0
    median = float(np.median(valid))
    if median < FMIN or median > FMAX:
        return 0.0
    return round(median, 1)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--sample-rate", type=int, default=16000)
    args = parser.parse_args()

    rows = list(csv.DictReader(args.manifest.open(encoding="utf-8")))
    frame = analysis_window(args.sample_rate)
    clip_length = int(round(CLIP_DURATION * args.sample_rate))

    clips = []
    for row in rows:
        mono = load_full(args.dataset_root / row["audio_path"], args.sample_rate)
        start = onset_sample(mono, args.sample_rate) + int(ONSET_GUARD_S * args.sample_rate)
        clip = mono[start : start + clip_length]
        raw_rms = float(np.sqrt(np.mean(clip.astype(np.float64) ** 2)))
        if clip.size < frame or raw_rms < 1e-3:
            clips.append(None)
            continue
        clips.append(preprocess(clip, apply_dc_removal=True, apply_normalization=True))

    for threshold in (0.1, 0.2, 0.3, 0.5, 0.8):
        correct = 0
        failures = []
        for row, clip in zip(rows, clips):
            expected = note_name_to_midi(row["label"])
            if clip is None:
                failures.append((row["sample_id"], row["label"], "reject"))
                continue
            f0 = yin_f0(clip, args.sample_rate, frame, threshold)
            if f0 == 0.0:
                failures.append((row["sample_id"], row["label"], "reject"))
                continue
            note = frequency_to_note(f0)
            if note.midi_note == expected:
                correct += 1
            else:
                failures.append((row["sample_id"], row["label"], note.note_name))
        print(f"[trough={threshold}] acc={correct / len(rows):.4f} correct={correct}/{len(rows)}")
        if threshold == 0.3:
            for sample_id, label, predicted in failures:
                print(f"    {sample_id:24s} expected={label:5s} predicted={predicted}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
