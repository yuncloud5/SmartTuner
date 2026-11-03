"""Development-only A/B of the piano raw-RMS silence gate with noise safety.

Two questions answered on development data only:

1. Does lowering the piano path's raw-RMS silence gate recover pp notes
   without hurting accuracy? (development diagnostic set, onset-aligned)
2. At which gate does additive white noise or digital silence start to
   produce spurious recognized notes? (noise robustness / false-positive
   rate at several SNRs, deterministic)

The guitar path is untouched; any product change would be piano-specific.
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

from app.audio.preprocess import preprocess  # noqa: E402
from app.music.note_converter import frequency_to_note, note_name_to_midi  # noqa: E402
from app.piano.recognizer import PianoRecognizer  # noqa: E402

FMIN = 27.5
FMAX = 4400.0
GATES = (1e-3, 5e-4, 3e-4, 2e-4, 1e-4)
CLIP_DURATION_SECONDS = 0.512
ONSET_GUARD_SECONDS = 0.020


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


def dynamic_of(notes: str) -> str:
    for part in notes.split(";"):
        key, sep, value = part.strip().partition("=")
        if sep and key == "dynamic":
            return value
    return "?"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--sample-rate", type=int, default=16000)
    args = parser.parse_args()

    rows = list(csv.DictReader(args.manifest.open(encoding="utf-8")))
    frame = analysis_window(args.sample_rate)
    clip_length = int(round(CLIP_DURATION_SECONDS * args.sample_rate))

    clips = []
    for row in rows:
        mono = load_full(args.dataset_root / row["audio_path"], args.sample_rate)
        start = onset_sample(mono, args.sample_rate) + int(ONSET_GUARD_SECONDS * args.sample_rate)
        clips.append(mono[start : start + clip_length])

    print("=== development diagnostic (onset-aligned, 33 files) ===")
    print(f"{'gate':>8s} {'acc':>7s} {'cov':>7s} {'pp_cov':>7s} {'mf_cov':>7s} {'ff_cov':>7s}")
    for gate in GATES:
        recognizer = PianoRecognizer(sample_rate=args.sample_rate)
        recognizer._tuner._silence_threshold = gate
        correct = 0
        recognized = 0
        per_dynamic_total: dict[str, int] = {}
        per_dynamic_recognized: dict[str, int] = {}
        for row, clip in zip(rows, clips):
            dynamic = dynamic_of(row["notes"])
            per_dynamic_total[dynamic] = per_dynamic_total.get(dynamic, 0) + 1
            if clip.size < frame:
                continue
            note = recognizer.process(clip)
            if note is None:
                continue
            recognized += 1
            per_dynamic_recognized[dynamic] = per_dynamic_recognized.get(dynamic, 0) + 1
            if note.midi_note == note_name_to_midi(row["label"]):
                correct += 1
        total = len(rows)
        print(
            f"{gate:8.0e} {correct / total:7.4f} {recognized / total:7.4f} "
            f"{per_dynamic_recognized.get('pp', 0) / per_dynamic_total['pp']:7.4f} "
            f"{per_dynamic_recognized.get('mf', 0) / per_dynamic_total['mf']:7.4f} "
            f"{per_dynamic_recognized.get('ff', 0) / per_dynamic_total['ff']:7.4f}"
        )

    print()
    print("=== noise false-positive probe (deterministic, 200 windows per cell) ===")
    rng = np.random.default_rng(20261103)
    for gate in GATES:
        recognizer = PianoRecognizer(sample_rate=args.sample_rate)
        recognizer._tuner._silence_threshold = gate
        line = [f"gate={gate:.0e}"]
        # pure digital silence
        silence_false = 0
        for _ in range(50):
            if recognizer.process(np.zeros(frame, dtype=np.float32)) is not None:
                silence_false += 1
        line.append(f"silence_fp={silence_false}/50")
        # white noise at several RMS levels
        for level in (1e-4, 3e-4, 1e-3, 3e-3, 1e-2):
            false_positive = 0
            trials = 50
            for _ in range(trials):
                noise = (rng.standard_normal(frame) * level).astype(np.float32)
                if recognizer.process(noise) is not None:
                    false_positive += 1
            line.append(f"rms{level:.0e}_fp={false_positive}/{trials}")
        print("  " + " ".join(line))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
