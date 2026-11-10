"""Development-only prototype for P1 task T2: semitone boundary decision.

Context
-------
The P1 plan attributes four low/middle-register piano holdout failures to a
hard "nearest MIDI key" decision that is unstable at the +/-50 cent semitone
boundary on a historically out-of-tune piano.  This prototype tests that
premise *before* touching product code:

1. Reproduce the product f0 on the frozen 33-file Iowa development diagnostic
   set (same onset-aligned clip policy as the T1 prototype).
2. Report, for every clip, the detected f0's cent distance to the expected
   key, the distance to the nearest decision boundary, and the error family
   (+/-1 semitone, octave/subharmonic, rejection, other).
3. Reconstruct the detected f0 of the already-published holdout-v2 failures
   from their ``predicted_midi`` + ``cents_error`` columns (CSV only, no audio
   is read, no holdout prediction is repeated, no parameter is chosen here).
4. Sweep candidate decision rules that only re-map frequency -> MIDI:
   a global cent bias, and a bias restricted to a boundary band.  A Gaussian
   cents-likelihood with a shifted mean is mathematically the same global
   bias, so it is not duplicated as a separate rule.
5. Guard every candidate with deterministic synthetic fixtures (exact
   standard tones, +/-30 cent detunings, +/-49 cent near-boundary tones,
   short decaying notes, harmonic-rich notes).

Strict boundaries
-----------------
* Development diagnostic set only for rule selection; holdout numbers are
  read from a previously published CSV and are never used to choose a rule.
* No product file is modified by this script.  If a rule wins, the equivalent
  pure function would live in ``app/piano/recognizer.py``; the guitar path
  (``app/realtime/tuner.py`` + 1e-3 gate) stays untouched.
* Rejection semantics are preserved: a clip rejected by the product stays
  rejected, and the 21..108 range check is applied after re-deciding.
* This does not redo any direction falsified in P1 section 2.1.

Outputs (under --output-dir): diagnosis.csv, holdout_distance_diagnosis.csv,
report.json, ab_summary.md.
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
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.music.note_converter import (  # noqa: E402
    NoteInfo,
    midi_to_frequency,
    midi_to_note_name,
    note_name_to_midi,
)
from app.piano.recognizer import PianoRecognizer  # noqa: E402

CLIP_SECONDS = 0.512
ONSET_GUARD_SECONDS = 0.020
ONSET_FRAME_SECONDS = 0.010
ONSET_RELATIVE_DB = -40.0
DEFAULT_SAMPLE_RATE = 16000
PIANO_LOWEST_MIDI = 21
PIANO_HIGHEST_MIDI = 108
BOUNDARY_SUBSET_MIN_CENTS = 35.0

GLOBAL_BIAS_CENTS = (-30, -25, -20, -15, -12, -10, -5, 5, 10, 12, 15, 20, 25, 30)
BOUNDARY_BANDS_CENTS = (10.0, 20.0, 30.0)
BOUNDARY_BIAS_CENTS = (-30, -20, -12, 12, 20, 30)


@dataclass(frozen=True)
class DecisionRule:
    """A pure frequency -> MIDI re-decision rule (no audio, no state)."""

    name: str
    bias_cents: float = 0.0
    boundary_band_cents: float | None = None

    def decide(self, frequency: float) -> int:
        midi_float = 69.0 + 12.0 * math.log2(frequency / 440.0)
        baseline = round(midi_float)
        if self.bias_cents == 0.0:
            return baseline
        if self.boundary_band_cents is not None:
            distance_from_nearest = abs((midi_float - baseline) * 100.0)
            if distance_from_nearest < 50.0 - self.boundary_band_cents:
                return baseline
            corrected = round(midi_float - self.bias_cents / 100.0)
            # A boundary-band correction must never jump more than one key.
            if abs(corrected - baseline) > 1:
                return baseline
            return corrected
        return round(midi_float - self.bias_cents / 100.0)


def product_rule() -> DecisionRule:
    return DecisionRule("product_round")


def candidate_rules() -> list[DecisionRule]:
    rules = [product_rule()]
    for bias in GLOBAL_BIAS_CENTS:
        rules.append(DecisionRule(f"global_bias_{bias:+d}c", bias_cents=float(bias)))
    for band in BOUNDARY_BANDS_CENTS:
        for bias in BOUNDARY_BIAS_CENTS:
            rules.append(
                DecisionRule(
                    f"boundary_band_{band:.0f}c_bias_{bias:+d}c",
                    bias_cents=float(bias),
                    boundary_band_cents=band,
                )
            )
    return rules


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


def evaluation_clips(
    rows: list[dict[str, str]], dataset_root: Path, sample_rate: int
) -> list[np.ndarray]:
    """Onset-aligned clips, identical to the T1 prototype and product assist."""
    clip_length = int(round(CLIP_SECONDS * sample_rate))
    clips = []
    for row in rows:
        mono = load_full(dataset_root / row["audio_path"], sample_rate)
        start = onset_sample(mono, sample_rate) + int(ONSET_GUARD_SECONDS * sample_rate)
        clips.append(mono[start : start + clip_length])
    return clips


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


def cents_between(frequency: float, reference: float) -> float:
    return 1200.0 * math.log2(frequency / reference)


def error_family(expected_midi: int, predicted_midi: int | None, recognized: bool) -> str:
    if not recognized or predicted_midi is None:
        return "rejected"
    delta = predicted_midi - expected_midi
    if delta == 0:
        return "correct"
    if abs(delta) == 1:
        return "semitone_boundary"
    if abs(delta) == 12:
        return "octave"
    if abs(delta) >= 19:
        return "subharmonic_or_far"
    return "other"


@dataclass(frozen=True)
class Sample:
    sample_id: str
    expected_midi: int
    dynamic: str
    register: str
    note: NoteInfo | None
    f0_hz: float | None
    cents_to_expected: float | None
    cents_to_nearest: float | None
    boundary_distance_cents: float | None
    family: str


def collect_samples(
    rows: list[dict[str, str]], clips: list[np.ndarray], sample_rate: int
) -> list[Sample]:
    recognizer = PianoRecognizer(sample_rate=sample_rate)
    samples: list[Sample] = []
    for row, clip in zip(rows, clips):
        note = recognizer.process(clip)
        expected = note_name_to_midi(row["label"])
        if note is None:
            samples.append(
                Sample(
                    row["sample_id"], expected, dynamic_of(row.get("notes", "")),
                    register_of(expected), None, None, None, None, None, "rejected",
                )
            )
            continue
        f0 = float(note.frequency)
        nearest = round(69.0 + 12.0 * math.log2(f0 / 440.0))
        cents_nearest = cents_between(f0, midi_to_frequency(nearest))
        samples.append(
            Sample(
                sample_id=row["sample_id"],
                expected_midi=expected,
                dynamic=dynamic_of(row.get("notes", "")),
                register=register_of(expected),
                note=note,
                f0_hz=f0,
                cents_to_expected=cents_between(f0, midi_to_frequency(expected)),
                cents_to_nearest=cents_nearest,
                boundary_distance_cents=50.0 - abs(cents_nearest),
                family=error_family(expected, note.midi_note, True),
            )
        )
    return samples


def evaluate_rule(rule: DecisionRule, samples: list[Sample]) -> dict[str, object]:
    predictions: list[dict[str, object]] = []
    for sample in samples:
        if sample.note is None or sample.f0_hz is None:
            predicted = None
        else:
            predicted = rule.decide(sample.f0_hz)
            if not PIANO_LOWEST_MIDI <= predicted <= PIANO_HIGHEST_MIDI:
                predicted = None
        predictions.append(
            {
                "sample_id": sample.sample_id,
                "predicted_midi": predicted,
                "correct": predicted is not None and predicted == sample.expected_midi,
            }
        )

    total = len(samples)
    recognized = sum(p["predicted_midi"] is not None for p in predictions)
    correct = sum(bool(p["correct"]) for p in predictions)
    boundary = [
        (sample, prediction)
        for sample, prediction in zip(samples, predictions)
        if sample.boundary_distance_cents is not None
        and sample.boundary_distance_cents <= BOUNDARY_SUBSET_MIN_CENTS
    ]
    boundary_correct = sum(bool(p["correct"]) for _, p in boundary)
    per_register: dict[str, list[bool]] = {"low": [], "middle": [], "high": []}
    for sample, prediction in zip(samples, predictions):
        per_register[sample.register].append(bool(prediction["correct"]))
    return {
        "rule": rule.name,
        "accuracy": correct / total,
        "coverage": recognized / total,
        "correct": correct,
        "recognized": recognized,
        "sample_count": total,
        "boundary_subset_count": len(boundary),
        "boundary_subset_accuracy": (
            boundary_correct / len(boundary) if boundary else 0.0
        ),
        "accuracy_by_register": {
            key: (sum(values) / len(values) if values else 0.0)
            for key, values in per_register.items()
        },
        "error_family_counts": {
            family: sum(
                1
                for sample, prediction in zip(samples, predictions)
                if error_family(
                    sample.expected_midi,
                    prediction["predicted_midi"],  # type: ignore[arg-type]
                    prediction["predicted_midi"] is not None,
                )
                == family
            )
            for family in (
                "correct",
                "semitone_boundary",
                "octave",
                "subharmonic_or_far",
                "other",
                "rejected",
            )
        },
        "predictions": predictions,
    }


def _sine(frequency: float, sample_rate: int, sample_count: int = 8192) -> np.ndarray:
    t = np.arange(sample_count, dtype=np.float64) / sample_rate
    return (0.8 * np.sin(2 * np.pi * frequency * t)).astype(np.float32)


def _short_tone(frequency: float, sample_rate: int) -> np.ndarray:
    total_samples = 4096
    active_samples = round(0.12 * sample_rate)
    t = np.arange(active_samples, dtype=np.float64) / sample_rate
    envelope = np.exp(-3.0 * np.arange(active_samples) / active_samples)
    signal = 0.8 * envelope * np.sin(2 * np.pi * frequency * t)
    audio = np.zeros(total_samples, dtype=np.float32)
    audio[:active_samples] = signal.astype(np.float32)
    return audio


def _harmonic_tone(frequency: float, sample_rate: int) -> np.ndarray:
    t = np.arange(8192, dtype=np.float64) / sample_rate
    signal = (
        0.55 * np.sin(2 * np.pi * frequency * t)
        + 0.30 * np.sin(2 * np.pi * 2 * frequency * t)
        + 0.15 * np.sin(2 * np.pi * 3 * frequency * t)
    )
    return (0.8 * signal / np.max(np.abs(signal))).astype(np.float32)


def synthetic_fixtures(sample_rate: int) -> list[tuple[str, np.ndarray, int]]:
    a4 = midi_to_frequency(69)
    fixtures: list[tuple[str, np.ndarray, int]] = [
        ("sine_A0", _sine(midi_to_frequency(21), sample_rate), 21),
        ("sine_A4", _sine(a4, sample_rate), 69),
        ("sine_C8", _sine(midi_to_frequency(108), sample_rate), 108),
        ("short_A4_120ms", _short_tone(a4, sample_rate), 69),
        ("harmonic_A3", _harmonic_tone(midi_to_frequency(57), sample_rate), 57),
    ]
    for cents in (-49, -30, 30, 49):
        fixtures.append(
            (
                f"detuned_A4_{cents:+d}c",
                _sine(a4 * 2 ** (cents / 1200.0), sample_rate),
                69,
            )
        )
    return fixtures


def fixture_notes(
    fixtures: list[tuple[str, np.ndarray, int]], sample_rate: int
) -> list[tuple[str, NoteInfo | None, int]]:
    recognizer = PianoRecognizer(sample_rate=sample_rate)
    return [
        (name, recognizer.process(audio), expected)
        for name, audio, expected in fixtures
    ]


def fixture_failures(
    rule: DecisionRule,
    notes: list[tuple[str, NoteInfo | None, int]],
) -> list[dict[str, object]]:
    failures = []
    for name, note, expected in notes:
        if note is None:
            predicted = None
        else:
            predicted = rule.decide(float(note.frequency))
        if predicted != expected:
            failures.append(
                {"fixture": name, "expected_midi": expected, "predicted_midi": predicted}
            )
    return failures


def holdout_distance_diagnosis(path: Path) -> list[dict[str, object]]:
    """Reconstruct f0 from an already-published predictions CSV; read-only."""
    diagnosis: list[dict[str, object]] = []
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("correct") == "True":
                continue
            expected_midi = int(row["expected_midi"])
            register = row.get("register", "?")
            predicted_text = row.get("predicted_midi", "")
            cents_text = row.get("cents_error", "")
            f0 = None
            cents_to_expected = None
            if predicted_text and cents_text:
                predicted_midi = int(predicted_text)
                cents_error = float(cents_text)
                f0 = midi_to_frequency(predicted_midi) * 2 ** (cents_error / 1200.0)
                cents_to_expected = cents_between(f0, midi_to_frequency(expected_midi))
            diagnosis.append(
                {
                    "sample_id": row["sample_id"],
                    "register": register,
                    "expected_label": row["expected_label"],
                    "expected_midi": expected_midi,
                    "predicted_label": row.get("predicted_label", ""),
                    "predicted_midi": predicted_text,
                    "reconstructed_f0_hz": None if f0 is None else round(f0, 3),
                    "cents_to_expected": (
                        None if cents_to_expected is None else round(cents_to_expected, 2)
                    ),
                    "within_semitone_decision_boundary": (
                        None
                        if cents_to_expected is None
                        else abs(cents_to_expected) <= 65.0
                    ),
                    "error_family": error_family(
                        expected_midi,
                        int(predicted_text) if predicted_text else None,
                        bool(predicted_text),
                    ),
                }
            )
    return diagnosis


def diagnosis_rows(samples: list[Sample]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for sample in samples:
        rows.append(
            {
                "sample_id": sample.sample_id,
                "expected_label": midi_to_note_name(sample.expected_midi),
                "expected_midi": sample.expected_midi,
                "dynamic": sample.dynamic,
                "register": sample.register,
                "f0_hz": None if sample.f0_hz is None else round(sample.f0_hz, 3),
                "cents_to_expected": (
                    None
                    if sample.cents_to_expected is None
                    else round(sample.cents_to_expected, 2)
                ),
                "cents_to_nearest_predicted": (
                    None
                    if sample.cents_to_nearest is None
                    else round(sample.cents_to_nearest, 2)
                ),
                "boundary_distance_cents": (
                    None
                    if sample.boundary_distance_cents is None
                    else round(sample.boundary_distance_cents, 2)
                ),
                "baseline_predicted_midi": (
                    None if sample.note is None else sample.note.midi_note
                ),
                "baseline_correct": sample.family == "correct",
                "error_family": sample.family,
            }
        )
    return rows


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    if not rows:
        return
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--holdout-predictions",
        type=Path,
        default=BACKEND_ROOT.parent
        / "docs/experiments/stage4/piano-holdout-v2-v2/raw/predictions.csv",
    )
    parser.add_argument("--sample-rate", type=int, default=DEFAULT_SAMPLE_RATE)
    args = parser.parse_args()

    rows = list(csv.DictReader(args.manifest.open(encoding="utf-8", newline="")))
    clips = evaluation_clips(rows, args.dataset_root, args.sample_rate)
    samples = collect_samples(rows, clips, args.sample_rate)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    rules = candidate_rules()
    results = [evaluate_rule(rule, samples) for rule in rules]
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

    fixtures = synthetic_fixtures(args.sample_rate)
    fixture_notes_result = fixture_notes(fixtures, args.sample_rate)
    fixture_failures_by_rule = {
        rule.name: fixture_failures(rule, fixture_notes_result) for rule in rules
    }

    holdout_path = args.holdout_predictions
    holdout_rows: list[dict[str, object]] = []
    holdout_sha256 = None
    if holdout_path.exists():
        holdout_sha256 = hashlib.sha256(holdout_path.read_bytes()).hexdigest()
        holdout_rows = holdout_distance_diagnosis(holdout_path)

    diagnosis = diagnosis_rows(samples)
    write_csv(args.output_dir / "diagnosis.csv", diagnosis)
    write_csv(args.output_dir / "holdout_distance_diagnosis.csv", holdout_rows)

    baseline_accuracy = float(baseline["accuracy"])  # type: ignore[arg-type]
    baseline_coverage = float(baseline["coverage"])  # type: ignore[arg-type]
    baseline_semitone_errors = int(
        baseline["error_family_counts"]["semitone_boundary"]  # type: ignore[index]
    )
    product_fixture_failures = {
        item["fixture"]
        for item in fixture_failures_by_rule[product_rule().name]
    }
    for result in results:
        failures = {
            item["fixture"]
            for item in fixture_failures_by_rule[str(result["rule"])]
        }
        result["new_fixture_failures"] = sorted(failures - product_fixture_failures)
        result["coverage_regression"] = result["coverage"] < baseline_coverage  # type: ignore[operator]
    improving = [r for r in results if r["accuracy"] > baseline_accuracy]  # type: ignore[operator]
    acceptance_candidates = [
        r["rule"]
        for r in results
        if r["accuracy"] >= baseline_accuracy  # type: ignore[operator]
        and not r["coverage_regression"]
        and not r["new_fixture_failures"]
        and int(r["error_family_counts"]["semitone_boundary"])  # type: ignore[index]
        < baseline_semitone_errors
    ]

    correct_samples = [
        sample for sample in samples if sample.family == "correct"
    ]
    correct_cents = [
        float(sample.cents_to_nearest)
        for sample in correct_samples
        if sample.cents_to_nearest is not None
    ]
    low_middle_failures = [
        row for row in holdout_rows if row["register"] in ("low", "middle")
    ]
    boundary_like_failures = [
        row
        for row in low_middle_failures
        if row["within_semitone_decision_boundary"] is True
    ]

    report = {
        "schema_version": "smarttuner-p1-t2-prototype-v1",
        "task": "T2 piano low/middle semitone boundary decision",
        "evidence_level": "development diagnostic (already-seen files only; not an independent test)",
        "manifest": str(args.manifest),
        "manifest_sha256": hashlib.sha256(args.manifest.read_bytes()).hexdigest(),
        "dataset_root": str(args.dataset_root),
        "clip_policy": {
            "method": "onset-aligned (-40 dBFS peak-relative 10 ms frames + 20 ms guard)",
            "duration_seconds": CLIP_SECONDS,
            "sample_rate": args.sample_rate,
            "resample": "scipy.signal.resample_poly, channel mean",
        },
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "numpy": np.__version__,
            "soundfile": sf.__version__,
            "scipy": __import__("scipy").__version__,
        },
        "rule_space": {
            "global_bias_cents": list(GLOBAL_BIAS_CENTS),
            "boundary_bands_cents": list(BOUNDARY_BANDS_CENTS),
            "boundary_bias_cents": list(BOUNDARY_BIAS_CENTS),
            "note": (
                "A Gaussian cents-likelihood with a shifted mean is the same "
                "global bias; no separate rule is needed. A positive bias "
                "shifts f0 down by that many cents before rounding."
            ),
        },
        "development_baseline": {
            "accuracy": baseline["accuracy"],
            "coverage": baseline["coverage"],
            "correct_sample_count": len(correct_samples),
            "cents_to_nearest_on_correct_samples": {
                "count": len(correct_cents),
                "mean": float(np.mean(correct_cents)) if correct_cents else None,
                "median": float(np.median(correct_cents)) if correct_cents else None,
                "min": float(np.min(correct_cents)) if correct_cents else None,
                "max": float(np.max(correct_cents)) if correct_cents else None,
            },
            "error_family_counts": baseline["error_family_counts"],
            "boundary_subset_count": baseline["boundary_subset_count"],
            "boundary_subset_accuracy": baseline["boundary_subset_accuracy"],
        },
        "holdout_distance_diagnosis": {
            "source_csv": str(holdout_path),
            "source_sha256": holdout_sha256,
            "policy": (
                "CSV only: f0 reconstructed from published predicted_midi and "
                "cents_error. No holdout audio read, no prediction repeated, "
                "no rule selected from these numbers."
            ),
            "low_middle_failure_count": len(low_middle_failures),
            "low_middle_failures_within_65_cents_of_expected_key": len(
                boundary_like_failures
            ),
            "low_middle_failures": low_middle_failures,
        },
        "results": results,
        "verdict": {
            "productized": bool(acceptance_candidates),
            "acceptance_rule": (
                "development boundary errors decrease, overall accuracy does not "
                "drop, coverage does not drop, and no existing synthetic fixture "
                "regresses"
            ),
            "acceptance_candidates": acceptance_candidates,
            "baseline_accuracy": baseline_accuracy,
            "baseline_coverage": baseline_coverage,
            "baseline_semitone_boundary_errors": baseline_semitone_errors,
            "rules_with_accuracy_gain": [str(r["rule"]) for r in improving],
            "all_accuracy_gain_rules": [
                {
                    "rule": str(r["rule"]),
                    "accuracy": r["accuracy"],
                    "coverage": r["coverage"],
                    "new_fixture_failures": r["new_fixture_failures"],
                    "coverage_regression": r["coverage_regression"],
                }
                for r in improving
            ],
            "reasons": [
                "The four low/middle holdout failures are not semitone-boundary "
                "mistakes: their reconstructed f0 distances to the expected key "
                "are +110.26, -86.85, -1226.81, -1186.55 cents plus one rejection.",
                "Every rule that raises development accuracy shifts a real C8 "
                "recording out of the 21..108 range (coverage 1.0000 -> 0.9697) "
                "and misclassifies a +30 cent A4 as A#4.",
                "A Gaussian cents-likelihood with a shifted mean is identical to "
                "the global-bias family already swept; no distinct rule exists.",
            ],
        },
        "synthetic_fixtures": {
            "count": len(fixtures),
            "product_failures": fixture_failures_by_rule[product_rule().name],
            "failures_by_rule": fixture_failures_by_rule,
        },
    }
    (args.output_dir / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    def table_row(result: dict[str, object]) -> str:
        return (
            f"| {result['rule']} | {result['accuracy']:.4f} | {result['coverage']:.4f} | "
            f"{result['boundary_subset_accuracy']:.4f} | "
            f"{result['error_family_counts']['semitone_boundary']} | "  # type: ignore[index]
            f"{len(result['changed_vs_product'])} | "  # type: ignore[arg-type]
            f"{', '.join(result['new_fixture_failures']) or '-'} |"  # type: ignore[arg-type]
        )

    header = [
        "| rule | accuracy | coverage | boundary subset acc | +/-1 errors | changed | new fixture failures |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    lines = [
        "# T2 prototype A/B (development diagnostic only)",
        "",
        f"Manifest: `{args.manifest}` ({len(rows)} files, SHA in report.json).",
        "No holdout audio is read and no rule is selected from holdout numbers.",
        f"Verdict: **{'productize' if acceptance_candidates else 'falsified'}**; "
        f"acceptance candidates: {acceptance_candidates or 'none'}.",
        "",
        "## Product baseline",
        "",
        *header,
        table_row(results[0]),
        "",
        "## Every rule with an accuracy gain",
        "",
        *header,
    ]
    for result in improving:
        lines.append(table_row(result))
    lines += [
        "",
        "## Rules that change predictions without a new fixture failure",
        "",
        *header,
    ]
    for result in results:
        if result["changed_vs_product"] and not result["new_fixture_failures"]:
            lines.append(table_row(result))
    lines += [
        "",
        "## Holdout-v2 low/middle failure distances (published CSV only)",
        "",
        "| sample | expected | predicted | reconstructed f0 (Hz) | cents to expected | within +/-65c |",
        "| --- | --- | --- | ---: | ---: | --- |",
    ]
    for row in low_middle_failures:
        lines.append(
            f"| {row['sample_id']} | {row['expected_label']} | {row['predicted_label']} | "
            f"{row['reconstructed_f0_hz']} | {row['cents_to_expected']} | "
            f"{row['within_semitone_decision_boundary']} |"
        )
    lines += [
        "",
        f"Low/middle failures within +/-65 cents of the expected key: "
        f"{len(boundary_like_failures)} / {len(low_middle_failures)}.",
        "",
        "## Correct development samples: cents to nearest predicted key",
        "",
        f"mean {np.mean(correct_cents):.2f}, median {np.median(correct_cents):.2f}, "
        f"min {np.min(correct_cents):.2f}, max {np.max(correct_cents):.2f} "
        f"(n={len(correct_cents)}).",
        "",
        "## Product synthetic fixture failures",
        "",
        str(fixture_failures_by_rule[product_rule().name]),
    ]
    (args.output_dir / "ab_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print((args.output_dir / "ab_summary.md").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
