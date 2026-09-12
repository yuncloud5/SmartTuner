"""Run locked Stage 4 window, noise, stabilization, and backend-latency studies."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

# Make the reproducibility command work without a caller-specific PYTHONPATH.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.chord.classifier import ChordTemplateClassifier
from app.chord.models import (
    CHORD_INTERVALS,
    CHORD_LABELS,
    PITCH_CLASS_NAMES,
    parse_chord_label,
)
from app.chord.recognizer import ChordRecognizer
from app.evaluation.audio import load_audio
from app.evaluation.cqt_chord import Stage4CqtChromaExtractor
from app.evaluation.environment import require_stage4_environment
from app.evaluation.manifest import (
    ManifestRow,
    load_manifest_snapshot,
    verified_audio_set_identity,
)
from app.evaluation.metrics import classification_metrics
from app.evaluation.publication import (
    staged_output_directory,
    validate_output_directory,
)
from app.realtime.chord_stabilizer import ChordStabilizer
from app.realtime.stabilizer import SignalState


SAMPLE_RATE = 16_000
LOCKED_THRESHOLDS = {
    "minimum_similarity": 0.575,
    "minimum_margin": 0.0,
    "minimum_chord_tone_ratio": 0.35,
    "minimum_confidence": 0.45,
}


def _cqt_recognizer(window_seconds: float) -> ChordRecognizer:
    return ChordRecognizer(
        sample_rate=SAMPLE_RATE,
        extractor=Stage4CqtChromaExtractor(SAMPLE_RATE, window_seconds=window_seconds),
        classifier=ChordTemplateClassifier(**LOCKED_THRESHOLDS),
    )


def _metric_record(
    expected: str, predicted: str, elapsed_ms: float | None
) -> dict[str, Any]:
    return {
        "expected_label": expected,
        "predicted_label": predicted,
        "recognized": bool(predicted),
        "correct": bool(predicted) and predicted == expected,
        "cents_error": None,
        "processing_time_ms": elapsed_ms,
    }


def synthetic_chord(label: str) -> np.ndarray:
    """Create one deterministic harmonic-rich 768 ms triad for smoke comparison."""
    root, quality = parse_chord_label(label)
    root_midi = 48 + PITCH_CLASS_NAMES.index(root)
    time = np.arange(12_288, dtype=np.float64) / SAMPLE_RATE
    audio = np.zeros_like(time)
    for interval in CHORD_INTERVALS[quality]:
        frequency = 440.0 * 2.0 ** ((root_midi + interval - 69) / 12.0)
        audio += np.sin(2.0 * np.pi * frequency * time)
        audio += 0.2 * np.sin(2.0 * np.pi * 2.0 * frequency * time)
    envelope = np.ones_like(audio)
    envelope[:256] = np.linspace(0.0, 1.0, 256, endpoint=False)
    envelope[-256:] = np.linspace(1.0, 0.0, 256, endpoint=False)
    return np.asarray(0.08 * audio * envelope, dtype=np.float32)


def add_white_noise(audio: np.ndarray, sample_id: str, snr_db: float) -> np.ndarray:
    """Add deterministic zero-mean white noise at a measured signal SNR."""
    signal = np.asarray(audio, dtype=np.float64)
    signal_rms = float(np.sqrt(np.mean(signal**2)))
    if signal_rms <= np.finfo(np.float64).eps:
        return np.asarray(signal, dtype=np.float32)
    seed_bytes = hashlib.sha256(f"{sample_id}|{snr_db:.1f}".encode()).digest()[:8]
    generator = np.random.default_rng(int.from_bytes(seed_bytes, "big"))
    noise = generator.standard_normal(signal.shape)
    noise -= float(np.mean(noise))
    noise_rms = float(np.sqrt(np.mean(noise**2)))
    target_noise_rms = signal_rms / (10.0 ** (snr_db / 20.0))
    mixed = signal + noise * (target_noise_rms / noise_rms)
    # Do not clip: clipping would add a second, unreported distortion variable.
    return np.ascontiguousarray(mixed, dtype=np.float32)


def jitter_rate(states: list[str]) -> float | None:
    """Return adjacent state changes per available transition."""
    if len(states) < 2:
        return None
    return sum(left != right for left, right in zip(states, states[1:])) / (
        len(states) - 1
    )


def _p95(values: list[float]) -> float | None:
    return float(np.percentile(values, 95)) if values else None


def _p50(values: list[float]) -> float | None:
    return float(np.percentile(values, 50)) if values else None


def _load_test_audio(
    manifest_path: Path,
) -> tuple[str, str, int, list[tuple[ManifestRow, np.ndarray]]]:
    snapshot = load_manifest_snapshot(manifest_path)
    rows = [row for row in snapshot.rows if row.split == "test"]
    if not rows or any(
        row.task != "chord" or row.instrument != "guitar" for row in rows
    ):
        raise ValueError("experiment requires a non-empty chord/guitar test split")
    identity = verified_audio_set_identity(snapshot.path, rows, "test")
    return (
        snapshot.sha256,
        identity.sha256,
        identity.file_count,
        [
            (row, load_audio(row, snapshot.path, target_sample_rate=SAMPLE_RATE))
            for row in rows
        ],
    )


def _cqt_studies(
    samples: list[tuple[ManifestRow, np.ndarray]],
    prediction_rows: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    windows: dict[str, Any] = {}
    clean_audio: dict[str, np.ndarray] = {
        row.sample_id: audio for row, audio in samples
    }
    for seconds in (0.384, 0.512, 0.768):
        recognizer = _cqt_recognizer(seconds)
        records: list[dict[str, Any]] = []
        for row, audio in samples:
            started = perf_counter()
            result = recognizer.process(audio)
            elapsed = (perf_counter() - started) * 1000.0
            predicted = result.label if result.recognized else ""
            record = _metric_record(row.label, predicted, elapsed)
            records.append(record)
            prediction_rows.append(
                {
                    "experiment": "cqt_window",
                    "condition": f"{seconds:.3f}s",
                    "sample_id": row.sample_id,
                    **record,
                }
            )
        windows[f"{seconds:.3f}"] = {
            "analysis_window_samples": recognizer.analysis_window_size,
            "metrics": classification_metrics(records),
        }

    noise: dict[str, Any] = {}
    recognizer = _cqt_recognizer(0.768)
    for snr in (None, 30.0, 20.0, 10.0, 0.0):
        condition = "clean" if snr is None else f"{snr:.0f}dB"
        records = []
        for row, _ in samples:
            audio = clean_audio[row.sample_id]
            tested = (
                audio if snr is None else add_white_noise(audio, row.sample_id, snr)
            )
            started = perf_counter()
            result = recognizer.process(tested)
            elapsed = (perf_counter() - started) * 1000.0
            predicted = result.label if result.recognized else ""
            record = _metric_record(row.label, predicted, elapsed)
            records.append(record)
            prediction_rows.append(
                {
                    "experiment": "white_noise",
                    "condition": condition,
                    "sample_id": row.sample_id,
                    **record,
                }
            )
        noise[condition] = {
            "snr_db": snr,
            "noise_type": "deterministic-zero-mean-white-noise",
            "clipping": False,
            "metrics": classification_metrics(records),
        }
    return windows, noise


def _synthetic_real_study(
    real_clean_metrics: dict[str, Any],
    prediction_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compare fixed synthetic triads with real isolated guitar clips."""
    results: dict[str, Any] = {}
    recognizers = {
        "locked_cqt": _cqt_recognizer(0.768),
        "product_stft": ChordRecognizer(sample_rate=SAMPLE_RATE),
    }
    for name, recognizer in recognizers.items():
        records: list[dict[str, Any]] = []
        for label in CHORD_LABELS:
            started = perf_counter()
            result = recognizer.process(synthetic_chord(label))
            elapsed = (perf_counter() - started) * 1000.0
            predicted = result.label if result.recognized else ""
            record = _metric_record(label, predicted, elapsed)
            records.append(record)
            prediction_rows.append(
                {
                    "experiment": "synthetic_vs_real",
                    "condition": f"synthetic-{name}",
                    "sample_id": f"synthetic-{label}",
                    **record,
                }
            )
        results[f"synthetic_{name}"] = classification_metrics(records)
    results["real_isolated_locked_cqt"] = real_clean_metrics
    results["boundary"] = (
        "Synthetic triads are deterministic equal-temperament smoke samples. "
        "Only the locked-CQT synthetic/real pair shares an algorithm."
    )
    return results


def _realtime_stft_study(
    samples: list[tuple[ManifestRow, np.ndarray]],
    prediction_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    study: dict[str, Any] = {}
    for hop in (512, 1024, 2048):
        first_records: list[dict[str, Any]] = []
        final_records: list[dict[str, Any]] = []
        first_latencies: list[float] = []
        correct_latencies: list[float] = []
        processing_times: list[float] = []
        cold_start_processing_times: list[float] = []
        steady_state_processing_times: list[float] = []
        raw_jitter: list[float] = []
        display_jitter: list[float] = []
        for row, audio in samples:
            recognizer = ChordRecognizer(sample_rate=SAMPLE_RATE)
            audio_time = [0.0]
            stabilizer = ChordStabilizer(clock=lambda: audio_time[0])
            raw_states: list[str] = []
            display_states: list[str] = []
            displayed = "<none>"
            stable_events: list[tuple[str, float]] = []
            for window_index, stop in enumerate(
                range(recognizer.analysis_window_size, len(audio) + 1, hop)
            ):
                audio_time[0] = stop / SAMPLE_RATE
                started = perf_counter()
                raw = recognizer.process(audio[:stop])
                outcome = stabilizer.push(raw)
                elapsed_ms = (perf_counter() - started) * 1000.0
                processing_times.append(elapsed_ms)
                if window_index == 0:
                    cold_start_processing_times.append(elapsed_ms)
                else:
                    steady_state_processing_times.append(elapsed_ms)
                raw_states.append(raw.label if raw.recognized else "<reject>")
                if outcome.signal_state == SignalState.STABLE:
                    displayed = outcome.result.label
                    stable_events.append((displayed, audio_time[0] * 1000.0))
                elif outcome.clear_display:
                    displayed = "<none>"
                display_states.append(displayed)
            first_label = stable_events[0][0] if stable_events else ""
            final_label = stable_events[-1][0] if stable_events else ""
            first_latency = stable_events[0][1] if stable_events else None
            first_correct = next(
                (latency for label, latency in stable_events if label == row.label),
                None,
            )
            if first_latency is not None:
                first_latencies.append(first_latency)
            if first_correct is not None:
                correct_latencies.append(first_correct)
            # Acquisition and dropout are availability events, not label
            # flicker.  Compare only consecutive visible labels so the metric
            # asks whether the displayed chord switches back and forth.
            raw_rate = jitter_rate(
                [state for state in raw_states if state != "<reject>"]
            )
            display_rate = jitter_rate(
                [state for state in display_states if state != "<none>"]
            )
            if raw_rate is not None:
                raw_jitter.append(raw_rate)
            if display_rate is not None:
                display_jitter.append(display_rate)
            # Realtime processing timing is measured per analyzed window below;
            # do not inject a fake 0 ms sample into classification metrics.
            first_record = _metric_record(row.label, first_label, None)
            final_record = _metric_record(row.label, final_label, None)
            first_records.append(first_record)
            final_records.append(final_record)
            prediction_rows.append(
                {
                    "experiment": "stft_realtime",
                    "condition": f"hop={hop}",
                    "sample_id": row.sample_id,
                    **first_record,
                    "final_predicted_label": final_label,
                    "first_stable_latency_ms": first_latency,
                    "first_correct_latency_ms": first_correct,
                    "raw_visible_label_jitter_rate": raw_rate,
                    "stabilized_visible_label_jitter_rate": display_rate,
                }
            )
        study[str(hop)] = {
            "analysis_window_samples": ChordRecognizer(
                SAMPLE_RATE
            ).analysis_window_size,
            "minimum_three_vote_audio_evidence_ms": (
                ChordRecognizer(SAMPLE_RATE).analysis_window_size + 2 * hop
            )
            / SAMPLE_RATE
            * 1000.0,
            "first_stable_metrics": classification_metrics(first_records),
            "final_stable_metrics": classification_metrics(final_records),
            "first_stable_contributor_count": len(first_latencies),
            "first_stable_missing_count": len(samples) - len(first_latencies),
            "first_correct_contributor_count": len(correct_latencies),
            "first_correct_missing_count": len(samples) - len(correct_latencies),
            "p50_first_stable_latency_ms": _p50(first_latencies),
            "p95_first_stable_latency_ms": _p95(first_latencies),
            "p50_first_correct_latency_ms": _p50(correct_latencies),
            "p95_first_correct_latency_ms": _p95(correct_latencies),
            "processing_window_count": len(processing_times),
            "p50_recognizer_plus_stabilizer_ms": _p50(processing_times),
            "p95_recognizer_plus_stabilizer_ms": _p95(processing_times),
            "warmup_policy": "none",
            "warmup_call_count": 0,
            "cold_start_included_in_aggregate": True,
            "cold_start_definition": (
                "first analyzed window after constructing one recognizer per clip"
            ),
            "cold_start_window_count": len(cold_start_processing_times),
            "p50_cold_start_recognizer_plus_stabilizer_ms": _p50(
                cold_start_processing_times
            ),
            "p95_cold_start_recognizer_plus_stabilizer_ms": _p95(
                cold_start_processing_times
            ),
            "steady_state_window_count": len(steady_state_processing_times),
            "p50_steady_state_recognizer_plus_stabilizer_ms": _p50(
                steady_state_processing_times
            ),
            "p95_steady_state_recognizer_plus_stabilizer_ms": _p95(
                steady_state_processing_times
            ),
            "raw_jitter_contributor_count": len(raw_jitter),
            "stabilized_jitter_contributor_count": len(display_jitter),
            "mean_raw_visible_label_jitter_rate": float(np.mean(raw_jitter)),
            "mean_stabilized_visible_label_jitter_rate": float(np.mean(display_jitter)),
            "latency_scope": (
                "steady clip start through backend stable decision; excludes "
                "capture, browser scheduling, WebSocket, and paint"
            ),
        }
    return study


def _write_predictions(path: Path, rows: list[dict[str, Any]]) -> None:
    fieldnames = sorted({key for row in rows for key in row})
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _plots(output: Path, summary: dict[str, Any]) -> None:
    windows = summary["cqt_window_study"]
    x = [float(value) * 1000.0 for value in windows]
    accuracy = [windows[key]["metrics"]["note_accuracy"] for key in windows]
    macro = [windows[key]["metrics"]["macro_f1"] for key in windows]
    fig, axis = plt.subplots(figsize=(7, 4))
    axis.plot(x, accuracy, marker="o", label="accuracy")
    axis.plot(x, macro, marker="s", label="Macro-F1")
    axis.axhline(0.75, color="tab:red", linestyle="--", label="minimum Macro-F1")
    axis.set(xlabel="CQT observation window (ms)", ylabel="score", ylim=(0, 1))
    axis.grid(alpha=0.25)
    axis.legend()
    fig.tight_layout()
    fig.savefig(output / "window_accuracy.png", dpi=160)
    plt.close(fig)

    comparison = summary["synthetic_vs_real_study"]
    conditions = ["synthetic_locked_cqt", "real_isolated_locked_cqt"]
    positions = np.arange(len(conditions))
    width = 0.36
    fig, axis = plt.subplots(figsize=(7, 4))
    axis.bar(
        positions - width / 2,
        [comparison[key]["note_accuracy"] for key in conditions],
        width,
        label="accuracy",
    )
    axis.bar(
        positions + width / 2,
        [comparison[key]["macro_f1"] for key in conditions],
        width,
        label="Macro-F1",
    )
    axis.set_xticks(positions, ["synthetic", "real isolated guitar"])
    axis.set_ylim(0, 1)
    axis.legend()
    axis.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(output / "synthetic_real_comparison.png", dpi=160)
    plt.close(fig)

    noise = summary["white_noise_study"]
    ordered = ["clean", "30dB", "20dB", "10dB", "0dB"]
    fig, axis = plt.subplots(figsize=(7, 4))
    axis.plot(
        ordered,
        [noise[k]["metrics"]["note_accuracy"] for k in ordered],
        marker="o",
        label="accuracy",
    )
    axis.plot(
        ordered,
        [noise[k]["metrics"]["macro_f1"] for k in ordered],
        marker="s",
        label="Macro-F1",
    )
    axis.set(xlabel="condition", ylabel="score", ylim=(0, 1))
    axis.grid(alpha=0.25)
    axis.legend()
    fig.tight_layout()
    fig.savefig(output / "noise_robustness.png", dpi=160)
    plt.close(fig)

    realtime = summary["stft_realtime_study"]
    hops = list(realtime)
    positions = np.arange(len(hops))
    width = 0.35
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    axes[0].bar(
        positions - width / 2,
        [realtime[h]["mean_raw_visible_label_jitter_rate"] for h in hops],
        width,
        label="raw",
    )
    axes[0].bar(
        positions + width / 2,
        [realtime[h]["mean_stabilized_visible_label_jitter_rate"] for h in hops],
        width,
        label="stabilized",
    )
    axes[0].set_xticks(positions, hops)
    axes[0].set(xlabel="hop samples", ylabel="mean adjacent-change rate")
    axes[0].legend()
    axes[1].plot(
        hops,
        [realtime[h]["p95_first_stable_latency_ms"] for h in hops],
        marker="o",
        label="observed P95",
    )
    axes[1].plot(
        hops,
        [realtime[h]["minimum_three_vote_audio_evidence_ms"] for h in hops],
        marker="s",
        label="minimum evidence",
    )
    axes[1].axhline(500, color="tab:red", linestyle="--", label="500 ms target")
    axes[1].set(xlabel="hop samples", ylabel="backend steady-clip latency (ms)")
    axes[1].legend()
    fig.tight_layout()
    fig.savefig(output / "stability_latency.png", dpi=160)
    plt.close(fig)


def run_experiments(
    manifest: Path, output: Path, overwrite: bool = False
) -> dict[str, Any]:
    workspace_root = Path(__file__).resolve().parents[2]
    # Path safety is independent of the expensive, exact Stage 4 environment
    # gate. Reject protected targets first so every supported Python environment
    # gets the same non-destructive behavior.
    validate_output_directory(output, workspace_root)
    environment = require_stage4_environment()
    with staged_output_directory(
        output,
        overwrite=overwrite,
        workspace_root=workspace_root,
        generator="stage4-isolated-holdout-experiments-v1",
    ) as staging:
        return _run_experiments_into(manifest, staging, environment)


def _run_experiments_into(
    manifest: Path, output: Path, environment: dict[str, Any]
) -> dict[str, Any]:
    digest, audio_digest, audio_file_count, samples = _load_test_audio(manifest)
    prediction_rows: list[dict[str, Any]] = []
    windows, noise = _cqt_studies(samples, prediction_rows)
    synthetic_real = _synthetic_real_study(noise["clean"]["metrics"], prediction_rows)
    realtime = _realtime_stft_study(samples, prediction_rows)
    summary = {
        "schema_version": "smarttuner-stage4-experiments-v1",
        "manifest_sha256": digest,
        "audio_set_sha256": audio_digest,
        "audio_file_count": audio_file_count,
        "environment": environment,
        "sample_count": len(samples),
        "sample_rate": SAMPLE_RATE,
        "locked_cqt_thresholds": LOCKED_THRESHOLDS,
        "cqt_window_study": windows,
        "white_noise_study": noise,
        "synthetic_vs_real_study": synthetic_real,
        "stft_realtime_study": realtime,
        "evidence_boundary": (
            "All latency begins at an already selected steady clip in backend "
            "memory; no result is browser-to-paint end-to-end latency."
        ),
    }
    _write_predictions(output / "predictions.csv", prediction_rows)
    (output / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    _plots(output, summary)
    return summary


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    summary = run_experiments(
        args.manifest.resolve(), args.output.resolve(), args.overwrite
    )
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
