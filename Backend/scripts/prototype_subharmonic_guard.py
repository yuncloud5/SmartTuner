"""Development-only prototype for P1 task T1: subharmonic-guard refusal.

Context
-------
The product high-register assist (``app.pitch.spectral_assist``) replaces a
valid YIN estimate with the strongest spectral peak P only when P >= 1500 Hz
*and* no peak at P/2 or P/3 reaches 30% of P.  The v2 holdout showed a
residual failure family (A#7/Bb7) where the true fundamental peak is present
but a subharmonic peak also exceeds the guard, so the assist declines and the
spurious YIN answer survives.

This prototype asks whether the two observations can be reconciled with a
harmonic model instead of a binary "any subharmonic energy" guard:

* a real f0 = P/2 would carry a harmonic series, including the odd harmonic
  3P/2, which is *not* an integer multiple of P;
* a real f0 = P would carry P, 2P, ... but no 3P/2, 2P/3, 4P/3 components.
  An isolated P/2 or P/3 peak without such support is better explained as a
  sympathetic resonance / room mode / neighbouring string than as a lower f0.

Two candidate rules are compared with the shipped product rule:

* ``harmonic_support`` (B): keep the existing guard, but exempt a triggered
  divisor when its subharmonic peak is weak relative to P and lacks
  non-P-multiple harmonic support;
* ``harmonic_sum`` (C): replace the guard with a weighted harmonic-sum score
  for f0 in {P, P/2, P/3}, and accept P only when its score clearly wins.

Strict boundaries
-----------------
* Development diagnostic set only (the frozen 33 Iowa files, re-clipped with
  the prediction-independent onset rule). No holdout file is read here.
* Candidates are injected by rebinding ``app.pitch.pitch_detector``'s imported
  ``high_register_f0`` symbol for the duration of the run; product files are
  never modified by this script.
* The assist contract is unchanged: it only ever *replaces* an already valid
  YIN estimate, never resurrects a silence/range rejection.
* This does not redo the three falsified directions (single-window spectral
  octave correction, trough_threshold, frame selection).

Outputs (under --output-dir): features.csv, report.json, ab_summary.md.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import platform
import sys
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import app.pitch.pitch_detector as pitch_detector_module  # noqa: E402
from app.audio.preprocess import preprocess  # noqa: E402
from app.music.note_converter import note_name_to_midi  # noqa: E402
from app.piano.recognizer import PianoRecognizer  # noqa: E402
from app.pitch.spectral_assist import high_register_f0 as product_assist  # noqa: E402

FMIN = 27.5
FMAX = 4400.0
FLOOR_HZ = 1500.0
GUARD_RATIO = 0.30
CLIP_SECONDS = 0.512
ONSET_GUARD_SECONDS = 0.020
ONSET_FRAME_SECONDS = 0.010
ONSET_RELATIVE_DB = -40.0
DEFAULT_SUPPORT_RATIO = 0.35
DEFAULT_DOMINANCE_RATIO = 0.60
DEFAULT_COMPETITION_RATIO = 1.15
NOISE_SEED = 20261110
NOISE_TRIALS = 50
NOISE_LEVELS = (3e-4, 5e-4, 1e-3)

AssistFn = Callable[..., float]


@dataclass(frozen=True)
class SpectralFrame:
    spectrum: np.ndarray
    freqs: np.ndarray
    strongest: float
    peak_hz: float

    def mag(self, center: float, half_width: float | None = None) -> float:
        width = max(8.0, self.peak_hz * 0.02) if half_width is None else half_width
        mask = (self.freqs >= center - width) & (self.freqs <= center + width)
        return float(self.spectrum[mask].max()) if mask.any() else 0.0

    def ratio(self, center: float) -> float:
        return self.mag(center) / self.strongest


def spectral_frame(audio: np.ndarray, sample_rate: int) -> SpectralFrame | None:
    """Reproduce the product assist's windowing and parabolic interpolation."""
    if audio.ndim != 1 or audio.size < 16:
        return None
    windowed = audio * np.hanning(audio.size)
    spectrum = np.abs(np.fft.rfft(windowed))
    freqs = np.fft.rfftfreq(audio.size, 1 / sample_rate)
    if spectrum.size < 4 or spectrum.max() <= 0.0:
        return None
    index = int(np.argmax(spectrum))
    strongest = float(spectrum[index])
    peak_hz = float(freqs[index])
    if 1 <= index < spectrum.size - 1:
        alpha = math.log(float(spectrum[index - 1]) + 1e-12)
        beta = math.log(float(spectrum[index]) + 1e-12)
        gamma = math.log(float(spectrum[index + 1]) + 1e-12)
        denominator = alpha - 2.0 * beta + gamma
        if denominator != 0.0:
            delta = 0.5 * (alpha - gamma) / denominator
            peak_hz = float(freqs[index] + delta * float(freqs[1] - freqs[0]))
    return SpectralFrame(spectrum, freqs, strongest, peak_hz)


def guarded_divisors(frame: SpectralFrame, guard_ratio: float) -> list[tuple[int, float]]:
    """Divisors that trigger the shipped binary subharmonic guard."""
    triggered = []
    for divisor in (2, 3):
        ratio = frame.ratio(frame.peak_hz / divisor)
        if ratio >= guard_ratio:
            triggered.append((divisor, ratio))
    return triggered


def assist_harmonic_support(
    audio: np.ndarray,
    sample_rate: int,
    *,
    fmin: float,
    fmax: float,
    floor_hz: float,
    guard_ratio: float,
    support_ratio: float = DEFAULT_SUPPORT_RATIO,
    dominance_ratio: float = DEFAULT_DOMINANCE_RATIO,
    probe_mode: str = "all_max",
) -> float:
    """Candidate B: exempt an unsupported, non-dominant subharmonic peak.

    A triggered divisor is exempted only when (a) its peak is clearly weaker
    than P, and (b) the harmonics that would prove it is a lower fundamental
    (non-integer multiples of P) are weak relative to that peak.  If a probe
    frequency falls outside Nyquist the rule declines: it cannot be verified.

    ``probe_mode`` controls the P/3 probe set: ``all_max`` takes the strongest
    of 2P/3, 4P/3, 5P/3 (conservative, but high piano partials can inflate
    it); ``lowest`` uses only 2P/3, the first harmonic that cannot belong to
    f0 = P.
    """
    frame = spectral_frame(audio, sample_rate)
    if frame is None:
        return 0.0
    peak = frame.peak_hz
    if peak < floor_hz or peak > fmax:
        return 0.0
    nyquist = sample_rate / 2.0
    for divisor, ratio in guarded_divisors(frame, guard_ratio):
        sub_mag = frame.mag(peak / divisor)
        if divisor == 2:
            probes = [1.5 * peak]  # 3rd harmonic of P/2
        elif probe_mode == "lowest":
            probes = [2 * peak / 3]  # 2nd harmonic of P/3
        else:
            probes = [2 * peak / 3, 4 * peak / 3, 5 * peak / 3]  # 2nd/4th/5th of P/3
        probes = [probe for probe in probes if probe < nyquist]
        if not probes or sub_mag <= 0.0:
            return 0.0
        support = max(frame.mag(probe) for probe in probes) / sub_mag
        if ratio >= dominance_ratio or support >= support_ratio:
            return 0.0
    if peak < fmin or peak > fmax:
        return 0.0
    return peak


def assist_harmonic_sum(
    audio: np.ndarray,
    sample_rate: int,
    *,
    fmin: float,
    fmax: float,
    floor_hz: float,
    guard_ratio: float,
    competition_ratio: float = DEFAULT_COMPETITION_RATIO,
) -> float:
    """Candidate C: weighted harmonic-sum competition between P and its divisors."""
    frame = spectral_frame(audio, sample_rate)
    if frame is None:
        return 0.0
    peak = frame.peak_hz
    if peak < floor_hz or peak > fmax:
        return 0.0
    nyquist = sample_rate / 2.0

    def score(f0: float) -> float:
        total = 0.0
        for harmonic in range(1, 7):
            center = harmonic * f0
            if center >= nyquist:
                break
            total += frame.mag(center) / harmonic
        return total / frame.strongest

    own = score(peak)
    rival = max(score(peak / 2), score(peak / 3))
    if own < competition_ratio * rival:
        return 0.0
    if peak < fmin or peak > fmax:
        return 0.0
    return peak


def load_full(path: Path, target_sr: int) -> np.ndarray:
    audio, sr = sf.read(str(path), dtype="float32", always_2d=True)
    mono = audio.mean(axis=1)
    if sr == target_sr:
        return mono.astype(np.float32)
    gcd = int(np.gcd(sr, target_sr))
    return resample_poly(mono, target_sr // gcd, sr // gcd).astype(np.float32)


def onset_sample(mono: np.ndarray, sample_rate: int) -> int:
    frame = max(1, int(ONSET_FRAME_SECONDS * sample_rate))
    peak = float(np.abs(mono).max())
    if peak <= 0:
        return 0
    threshold = peak * 10 ** (ONSET_RELATIVE_DB / 20)
    for start in range(0, len(mono) - frame + 1, frame):
        if float(np.sqrt(np.mean(mono[start : start + frame] ** 2))) >= threshold:
            return start
    return 0


def dynamic_of(notes: str) -> str:
    for part in notes.split(";"):
        key, separator, value = part.strip().partition("=")
        if separator and key == "dynamic":
            return value
    return "?"


def register_of(midi: int) -> str:
    if midi <= 47:
        return "low"
    if midi <= 83:
        return "middle"
    return "high"


def evaluation_frame(rows: list[dict[str, str]], dataset_root: Path, sample_rate: int):
    """Return onset-aligned clips and their preprocessed equivalents."""
    clip_length = int(round(CLIP_SECONDS * sample_rate))
    raw_clips = []
    processed_clips = []
    for row in rows:
        mono = load_full(dataset_root / row["audio_path"], sample_rate)
        start = onset_sample(mono, sample_rate) + int(ONSET_GUARD_SECONDS * sample_rate)
        clip = mono[start : start + clip_length]
        raw_clips.append(clip)
        processed_clips.append(
            preprocess(clip, apply_dc_removal=True, apply_normalization=True).astype(np.float32)
            if clip.size >= 16
            else clip
        )
    return raw_clips, processed_clips


def evaluate(
    name: str,
    assist: AssistFn,
    rows: list[dict[str, str]],
    clips: list[np.ndarray],
    sample_rate: int,
) -> dict[str, object]:
    """Run the unchanged product recognizer with one injected assist rule."""
    previous = pitch_detector_module.high_register_f0
    pitch_detector_module.high_register_f0 = assist
    try:
        recognizer = PianoRecognizer(sample_rate=sample_rate)
        predictions: list[tuple[str, int | None, bool]] = []
        for row, clip in zip(rows, clips):
            note = recognizer.process(clip)
            expected = note_name_to_midi(row["label"])
            predictions.append(
                (
                    row["sample_id"],
                    None if note is None else note.midi_note,
                    note is not None and note.midi_note == expected,
                )
            )
    finally:
        pitch_detector_module.high_register_f0 = previous

    total = len(rows)
    recognized = sum(pred is not None for _, pred, _ in predictions)
    correct = sum(bool(correct) for _, _, correct in predictions)
    per_register: dict[str, list[bool]] = {"low": [], "middle": [], "high": []}
    for row, (_, pred, is_correct) in zip(rows, predictions):
        per_register[register_of(note_name_to_midi(row["label"]))].append(bool(is_correct))
    return {
        "rule": name,
        "accuracy": correct / total,
        "coverage": recognized / total,
        "correct": correct,
        "recognized": recognized,
        "sample_count": total,
        "accuracy_by_register": {
            key: (sum(values) / len(values) if values else 0.0)
            for key, values in per_register.items()
        },
        "predictions": [
            {"sample_id": sample_id, "predicted_midi": pred, "correct": bool(is_correct)}
            for sample_id, pred, is_correct in predictions
        ],
    }


def noise_probe(assist: AssistFn, sample_rate: int) -> dict[str, int]:
    """Count spurious recognitions on deterministic white noise (same clip size)."""
    previous = pitch_detector_module.high_register_f0
    pitch_detector_module.high_register_f0 = assist
    try:
        rng = np.random.default_rng(NOISE_SEED)
        recognizer = PianoRecognizer(sample_rate=sample_rate)
        frame = recognizer.analysis_window_size
        results: dict[str, int] = {}
        for level in NOISE_LEVELS:
            false_positives = 0
            for _ in range(NOISE_TRIALS):
                noise = (rng.standard_normal(frame) * level).astype(np.float32)
                if recognizer.process(noise) is not None:
                    false_positives += 1
            results[f"rms_{level:.0e}"] = false_positives
        return results
    finally:
        pitch_detector_module.high_register_f0 = previous


def synthetic_counterexamples(assist: AssistFn, sample_rate: int) -> dict[str, float]:
    """Mechanism checks on deterministic tones (not a public-data result).

    A candidate must still decline when P is genuinely the 2nd or 3rd
    harmonic of a lower f0, and must fire when an isolated subharmonic peak
    (no harmonic series of its own) accompanies a real high f0.
    """
    size = 4096
    t = np.arange(size, dtype=np.float64) / sample_rate

    def tone(components: list[tuple[float, float]]) -> np.ndarray:
        signal = sum(amplitude * np.sin(2 * np.pi * frequency * t) for frequency, amplitude in components)
        peak = float(np.abs(signal).max())
        return (signal / peak * 0.5).astype(np.float32)

    cases = {
        # P=2000 is the 2nd harmonic of the true 1000 Hz f0; decline required.
        "lower_f0_1000_with_2nd_harmonic": tone([(1000, 0.35), (2000, 1.0), (3000, 0.30), (4000, 0.12)]),
        # P=2700 is the 3rd harmonic of the true 900 Hz f0; decline required.
        "lower_f0_900_with_3rd_harmonic": tone([(900, 0.35), (1800, 0.20), (2700, 1.0)]),
        # P=3729 is the real f0; 1864 Hz is an isolated resonance without 3P/2.
        "true_f0_3729_with_isolated_subharmonic": tone([(1864.5, 0.35), (3729, 1.0), (7458, 0.15)]),
        # No subharmonic at all: all rules should behave like the product.
        "pure_high_tone_3000": tone([(3000, 1.0), (6000, 0.20)]),
    }
    return {
        name: round(
            assist(
                audio,
                sample_rate,
                fmin=FMIN,
                fmax=FMAX,
                floor_hz=FLOOR_HZ,
                guard_ratio=GUARD_RATIO,
            ),
            2,
        )
        for name, audio in cases.items()
    }


def feature_rows(
    rows: list[dict[str, str]],
    processed: list[np.ndarray],
    baseline: dict[str, object],
    sample_rate: int,
) -> list[dict[str, object]]:
    baseline_by_id = {
        str(item["sample_id"]): item for item in baseline["predictions"]  # type: ignore[index]
    }
    output = []
    for row, audio in zip(rows, processed):
        frame = spectral_frame(audio, sample_rate)
        if frame is None:
            continue
        peak = frame.peak_hz
        r2 = frame.ratio(peak / 2)
        r3 = frame.ratio(peak / 3)
        sub2 = frame.mag(peak / 2)
        sub3 = frame.mag(peak / 3)
        support2 = frame.mag(1.5 * peak) / sub2 if sub2 > 0 else float("nan")
        probes3 = [frame.mag(2 * peak / 3), frame.mag(4 * peak / 3), frame.mag(5 * peak / 3)]
        support3 = max(probes3) / sub3 if sub3 > 0 else float("nan")
        triggered = guarded_divisors(frame, GUARD_RATIO)
        pred = baseline_by_id[row["sample_id"]]
        output.append(
            {
                "sample_id": row["sample_id"],
                "label": row["label"],
                "expected_midi": note_name_to_midi(row["label"]),
                "dynamic": dynamic_of(row["notes"]),
                "register": register_of(note_name_to_midi(row["label"])),
                "peak_hz": round(peak, 3),
                "r2": round(r2, 5),
                "r3": round(r3, 5),
                "r_1_5P": round(frame.ratio(1.5 * peak), 5),
                "support2": round(support2, 5) if not math.isnan(support2) else "",
                "support3": round(support3, 5) if not math.isnan(support3) else "",
                "guard_triggered": ";".join(str(divisor) for divisor, _ in triggered) or "none",
                "assist_eligible_peak": peak >= FLOOR_HZ and peak <= FMAX,
                "baseline_predicted_midi": pred["predicted_midi"],
                "baseline_correct": pred["correct"],
            }
        )
    return output


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--sample-rate", type=int, default=16000)
    args = parser.parse_args()

    rows = list(csv.DictReader(args.manifest.open(encoding="utf-8")))
    raw_clips, processed = evaluation_frame(rows, args.dataset_root, args.sample_rate)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    candidates: list[tuple[str, AssistFn]] = [
        ("product_v2_binary_guard", product_assist),
        (
            "B_harmonic_support_default",
            partial(
                assist_harmonic_support,
                support_ratio=DEFAULT_SUPPORT_RATIO,
                dominance_ratio=DEFAULT_DOMINANCE_RATIO,
            ),
        ),
        (
            "B2_harmonic_support_lowest_probe",
            partial(
                assist_harmonic_support,
                support_ratio=DEFAULT_SUPPORT_RATIO,
                dominance_ratio=DEFAULT_DOMINANCE_RATIO,
                probe_mode="lowest",
            ),
        ),
        ("C_harmonic_sum", partial(assist_harmonic_sum, competition_ratio=DEFAULT_COMPETITION_RATIO)),
    ]
    # Threshold sensitivity on development data only; reported in full so a
    # single-sample win cannot be mistaken for a tuned, independent result.
    for support in (0.25, 0.50):
        for dominance in (0.50, 0.80):
            candidates.append(
                (
                    f"B_support_{support:.2f}_dominance_{dominance:.2f}",
                    partial(
                        assist_harmonic_support,
                        support_ratio=support,
                        dominance_ratio=dominance,
                    ),
                )
            )

    results = []
    for name, assist in candidates:
        results.append(evaluate(name, assist, rows, raw_clips, args.sample_rate))
    baseline = results[0]
    baseline_predictions = baseline["predictions"]

    for result in results:
        result["changed_vs_product"] = [
            {
                "sample_id": str(after["sample_id"]),
                "product_midi": before["predicted_midi"],
                "candidate_midi": after["predicted_midi"],
                "product_correct": before["correct"],
                "candidate_correct": after["correct"],
            }
            for before, after in zip(
                baseline_predictions, result["predictions"]  # type: ignore[index]
            )
            if before["predicted_midi"] != after["predicted_midi"]
        ]
        result.pop("predictions")

    noise = {
        name: noise_probe(assist, args.sample_rate) for name, assist in candidates[:4]
    }
    counterexamples = {
        name: synthetic_counterexamples(assist, args.sample_rate) for name, assist in candidates[:4]
    }

    features = feature_rows(
        rows, processed, {"predictions": baseline_predictions}, args.sample_rate
    )
    features_path = args.output_dir / "features.csv"
    with features_path.open("w", encoding="utf-8", newline="") as handle:
        fieldnames = list(features[0].keys())
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(features)

    report = {
        "schema_version": "smarttuner-p1-t1-prototype-v1",
        "task": "T1 piano subharmonic guard refusal",
        "evidence_level": "development diagnostic (already-seen files only; not an independent test)",
        "manifest": str(args.manifest),
        "manifest_sha256": hashlib.sha256(args.manifest.read_bytes()).hexdigest(),
        "dataset_root": str(args.dataset_root),
        "clip_policy": {
            "method": "onset-aligned (-40 dBFS peak-relative 10 ms frames + 20 ms guard)",
            "duration_seconds": CLIP_SECONDS,
            "sample_rate": args.sample_rate,
            "resample": "scipy.signal.resample_poly to 16 kHz, channel mean",
            "preprocess_for_features": "dc removal + peak normalization (same as product assist input)",
        },
        "algorithm": {
            "floor_hz": FLOOR_HZ,
            "guard_ratio": GUARD_RATIO,
            "default_support_ratio": DEFAULT_SUPPORT_RATIO,
            "default_dominance_ratio": DEFAULT_DOMINANCE_RATIO,
            "default_competition_ratio": DEFAULT_COMPETITION_RATIO,
        },
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "numpy": np.__version__,
            "soundfile": sf.__version__,
            "librosa": __import__("librosa").__version__,
            "scipy": __import__("scipy").__version__,
        },
        "results": results,
        "noise_false_positives_out_of": NOISE_TRIALS,
        "noise_probe": noise,
        "synthetic_counterexamples": counterexamples,
        "counterexample_expectations": {
            "lower_f0_1000_with_2nd_harmonic": "0.0 (P is a harmonic, not f0)",
            "lower_f0_900_with_3rd_harmonic": "0.0 (P is a harmonic, not f0)",
            "true_f0_3729_with_isolated_subharmonic": "near 3729 (assist should fire)",
            "pure_high_tone_3000": "near 3000 (unchanged product behavior)",
        },
        "guard_refusal_samples": [
            row["sample_id"]
            for row in features
            if row["assist_eligible_peak"] and row["guard_triggered"] != "none"
        ],
    }
    (args.output_dir / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    lines = [
        "# T1 prototype A/B (development diagnostic only)",
        "",
        f"Manifest: `{args.manifest}` ({len(rows)} files, SHA in report.json).",
        "No holdout file is read by this script; these numbers are not an independent test.",
        "",
        "| rule | accuracy | coverage | high-register acc | changed vs product |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for result in results:
        lines.append(
            f"| {result['rule']} | {result['accuracy']:.4f} | {result['coverage']:.4f} | "
            f"{result['accuracy_by_register']['high']:.4f} | {len(result['changed_vs_product'])} |"  # type: ignore[index]
        )
    lines += ["", "## Noise false positives", ""]
    for name, probe in noise.items():
        lines.append(f"- {name}: " + ", ".join(f"{key}={value}" for key, value in probe.items()))
    lines += ["", "## Synthetic counterexamples (assist f0 output; 0.0 = declined)", ""]
    lines.append("| rule | " + " | ".join(next(iter(counterexamples.values())).keys()) + " |")
    lines.append("| --- | " + " | ".join("---:" for _ in next(iter(counterexamples.values()))) + " |")
    for name, cases in counterexamples.items():
        lines.append(f"| {name} | " + " | ".join(f"{value:.1f}" for value in cases.values()) + " |")
    (args.output_dir / "ab_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print((args.output_dir / "ab_summary.md").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
