"""Development-only diagnosis of the Iowa piano 33-file diagnostic set.

For every manifest row this prints:
- the raw RMS of the fixed 0.150 s clip (silence-gate context),
- a prediction-independent onset estimate from the source recording,
- the product YIN f0 on the fixed clip,
- the spectral peak structure of the clip (subharmonic context).

It never changes product behavior; it only explains the recorded
0.4848 baseline so improvements can be designed on development data.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
import sys

import numpy as np
import soundfile as sf

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.piano.recognizer import PianoRecognizer  # noqa: E402

SR = 16000
CLIP_OFFSET = 0.150
CLIP_DURATION = 0.512


def load_clip(path: Path) -> np.ndarray:
    audio, sr = sf.read(str(path), dtype="float32", always_2d=True)
    mono = audio.mean(axis=1)
    # match evaluator resample: scipy polyphase to 16 kHz
    from scipy.signal import resample_poly

    gcd = np.gcd(sr, SR)
    resampled = resample_poly(mono, SR // gcd, sr // gcd).astype(np.float32)
    start = int(round(CLIP_OFFSET * SR))
    length = int(round(CLIP_DURATION * SR))
    return resampled[start : start + length]


def onset_seconds(path: Path) -> float:
    """Prediction-independent onset: first 10 ms frame above -40 dBFS peak."""
    audio, sr = sf.read(str(path), dtype="float32", always_2d=True)
    mono = audio.mean(axis=1).astype(np.float64)
    frame = max(1, int(0.01 * sr))
    peak = np.abs(mono).max()
    if peak <= 0:
        return float("nan")
    threshold = peak * 10 ** (-40 / 20)
    for start in range(0, len(mono) - frame + 1, frame):
        if np.sqrt(np.mean(mono[start : start + frame] ** 2)) >= threshold:
            return start / sr
    return float("nan")


def spectral_peaks(clip: np.ndarray, top: int = 5) -> list[tuple[float, float]]:
    windowed = clip * np.hanning(len(clip))
    spectrum = np.abs(np.fft.rfft(windowed))
    freqs = np.fft.rfftfreq(len(clip), 1 / SR)
    peaks = []
    for index in range(1, len(spectrum) - 1):
        if (
            spectrum[index] >= spectrum[index - 1]
            and spectrum[index] >= spectrum[index + 1]
            and spectrum[index] > 0.02 * spectrum.max()
        ):
            peaks.append((float(freqs[index]), float(spectrum[index])))
    peaks.sort(key=lambda item: item[1], reverse=True)
    return peaks[:top]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--dataset-root", type=Path, required=True)
    args = parser.parse_args()

    recognizer = PianoRecognizer(sample_rate=SR)
    rows = list(csv.DictReader(args.manifest.open(encoding="utf-8")))

    print(
        f"{'sample':24s} {'label':5s} {'dyn':3s} {'reg':6s} "
        f"{'clipRMS':>9s} {'onset_s':>7s} {'yinf0':>8s} {'pred':5s} "
        f"{'top spectral peaks (Hz)':40s}"
    )
    for row in rows:
        audio_path = args.dataset_root / row["audio_path"]
        clip = load_clip(audio_path)
        raw_rms = float(np.sqrt(np.mean(clip.astype(np.float64) ** 2)))
        onset = onset_seconds(audio_path)
        note = recognizer.process(clip)
        predicted = note.note_name if note else "-"
        f0 = ""
        if note is not None:
            f0 = f"{note.frequency:.1f}"
        peaks = spectral_peaks(clip)
        peak_text = ", ".join(f"{freq:.0f}" for freq, _ in peaks[:4])
        dynamic = ""
        for part in row["notes"].split(";"):
            key, sep, value = part.strip().partition("=")
            if sep and key == "dynamic":
                dynamic = value
        print(
            f"{row['sample_id']:24s} {row['label']:5s} {dynamic:3s} {'':6s} "
            f"{raw_rms:9.5f} {onset:7.2f} {f0:>8s} {predicted:5s} {peak_text:40s}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
