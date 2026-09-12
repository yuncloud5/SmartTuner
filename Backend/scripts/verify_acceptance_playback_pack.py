"""Verify the acceptance playback pack against the product's own detector.

Building the pack is not enough: the excerpts have to actually contain the notes
the acceptance form expects. This script checks that with SmartTuner's own pitch
detector (``app.pitch.pitch_detector.PitchDetector``, librosa YIN), which is the
same algorithm the running product uses, so the result is directly meaningful for
acceptance.

* single notes -> detected f0 vs the expected f0, reported in cents;
* chords       -> YIN is monophonic, so chords are checked by looking for a
  spectral peak at each expected triad tone and printing the prominence ratio.

Usage:
    python Backend/scripts/verify_acceptance_playback_pack.py \
        --pack-dir experiments/generated/acceptance_playback_pack

Exit code is 0 when every pitched item matches, 1 otherwise.
Requires: numpy, soundfile, librosa (product dependency).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

TRIADS = {
    "C_major": ("C", "E", "G"),
    "G_major": ("G", "B", "D"),
    "A_minor": ("A", "C", "E"),
    "F_major": ("F", "A", "C"),
}
SEMITONE = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5,
    "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11,
}
TOLERANCE_CENTS = 50.0


def hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12.0)


def cents(measured: float, expected: float) -> float:
    return 1200.0 * np.log2(measured / expected)


def detect_f0(signal: np.ndarray, sample_rate: int, section: str, expected_hz: float) -> float:
    """Run the product detector with the same settings each mode uses.

    Guitar  -> Backend/app/realtime/tuner.py   (fmin 50,   fmax 1000, cycles 4)
    Piano   -> Backend/app/piano/recognizer.py (fmin 27.5, fmax 4400, cycles 7)
    """
    import math

    from app.pitch.pitch_detector import PitchDetector

    if section.upper() == "C":
        fmin, fmax, cycles = 50.0, 1000.0, 4.0
    else:
        fmin, fmax, cycles = 27.5, min(4400.0, sample_rate * 0.49), 7.0
    minimum = int(math.ceil(cycles * sample_rate / fmin))
    frame_length = max(4096, int(math.ceil(minimum / 1024) * 1024))
    detector = PitchDetector(
        sample_rate=sample_rate,
        fmin=fmin,
        fmax=fmax,
        frame_length=frame_length,
        center=False,
    )
    return float(detector.detect(signal))


def chord_report(signal: np.ndarray, sample_rate: int, label: str) -> tuple[bool, str]:
    notes = TRIADS.get(label)
    if not notes:
        return False, "no triad definition"
    window = np.hanning(signal.size)
    spectrum = np.abs(np.fft.rfft((signal - signal.mean()) * window))
    freqs = np.fft.rfftfreq(signal.size, 1.0 / sample_rate)
    floor = float(np.median(spectrum)) or 1e-12
    parts, ratios = [], []
    for note in notes:
        hit = None
        for octave in (2, 3, 4, 5):
            target = hz((octave + 1) * 12 + SEMITONE[note])
            if not 60.0 <= target <= freqs[-1] * 0.9:
                continue
            band = (freqs >= target * 0.975) & (freqs <= target * 1.025)
            if not band.any():
                continue
            ratio = float(np.max(spectrum[band])) / floor
            if ratio > 12.0:
                hit = f"{note}{octave}"
                ratios.append(ratio)
                break
        parts.append(hit or "-")
    return all(part != "-" for part in parts), (
        f"tones[{' '.join(parts)}] ratios[{' '.join(f'{r:.0f}' for r in ratios)}]"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pack-dir", default="experiments/generated/acceptance_playback_pack")
    parser.add_argument("--tolerance-cents", type=float, default=TOLERANCE_CENTS)
    args = parser.parse_args()

    pack_dir = Path(args.pack_dir)
    manifest = json.loads((pack_dir / "pack_manifest.json").read_text(encoding="utf-8"))

    print(f"pack: {pack_dir}   detector: PitchDetector(librosa YIN)   tolerance: {args.tolerance_cents:.0f} cents")
    print(f"{'item':6s} {'label':26s} {'expect':>8s} {'detected':>9s} {'deviation':>10s}  verdict")
    print("-" * 88)

    failures: list[str] = []
    for item in manifest["items"]:
        data, sample_rate = sf.read(str(pack_dir / item["file"]), dtype="float32", always_2d=True)
        mono = data.mean(axis=1)

        chord_label = item.get("expected_chord") or (
            item["expected_progression"][0] if item.get("expected_progression") else None
        )
        if chord_label:
            ok, detail = chord_report(mono, sample_rate, chord_label)
            if not ok:
                failures.append(item["item"])
            print(f"{item['item']:6s} {item['label'][:26]:26s} {'triad':>8s} {'--':>9s} {'--':>10s}"
                  f"  {detail} {'OK' if ok else 'CHECK'}")
            continue

        expected_hz = item.get("expected_hz")
        if expected_hz is None:
            print(f"{item['item']:6s} {item['label'][:26]:26s} {'-':>8s} {'-':>9s} {'-':>10s}  n/a")
            continue

        try:
            detected = detect_f0(mono, sample_rate, item["section"], expected_hz)
        except Exception as error:  # pragma: no cover - defensive
            failures.append(item["item"])
            print(f"{item['item']:6s} {item['label'][:26]:26s} {expected_hz:8.2f} {'ERROR':>9s}"
                  f" {'-':>10s}  {error}")
            continue

        if detected <= 0.0:
            failures.append(item["item"])
            print(f"{item['item']:6s} {item['label'][:26]:26s} {expected_hz:8.2f} {'none':>9s}"
                  f" {'-':>10s}  CHECK (detector returned no pitch)")
            continue

        deviation = cents(detected, expected_hz)
        ok = abs(deviation) <= args.tolerance_cents
        if not ok:
            failures.append(item["item"])
        print(f"{item['item']:6s} {item['label'][:26]:26s} {expected_hz:8.2f} {detected:9.2f}"
              f" {deviation:+8.1f}c  {'OK' if ok else 'CHECK'}")

    print()
    print(f"items checked: {len(manifest['items'])}   failures: {len(failures)} {failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
