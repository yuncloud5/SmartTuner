"""Reproduce the development-only Stage 4 CQT candidate selection ledger."""

from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys
from typing import Any

import numpy as np

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.audio.preprocess import preprocess
from app.chord.classifier import ChordTemplateClassifier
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


SAMPLE_RATE = 16_000


@dataclass(frozen=True)
class Candidate:
    candidate_id: str
    window_seconds: float
    minimum_similarity: float
    minimum_margin: float
    minimum_chord_tone_ratio: float
    minimum_confidence: float
    tie_priority: int


CANDIDATES = (
    Candidate("locked-768", 0.768, 0.575, 0.0, 0.35, 0.45, 0),
    Candidate("window-512", 0.512, 0.575, 0.0, 0.35, 0.45, 1),
    Candidate("window-384", 0.384, 0.575, 0.0, 0.35, 0.45, 2),
    Candidate("similarity-600", 0.768, 0.600, 0.0, 0.35, 0.45, 3),
    Candidate("tone-ratio-400", 0.768, 0.575, 0.0, 0.40, 0.45, 4),
    Candidate("confidence-500", 0.768, 0.575, 0.0, 0.35, 0.50, 5),
    Candidate("margin-010", 0.768, 0.575, 0.01, 0.35, 0.45, 6),
)


def _features(
    samples: list[tuple[ManifestRow, np.ndarray]], window_seconds: float
) -> dict[str, np.ndarray | None]:
    extractor = Stage4CqtChromaExtractor(
        SAMPLE_RATE,
        window_seconds=window_seconds,
    )
    output: dict[str, np.ndarray | None] = {}
    for row, audio in samples:
        window = np.asarray(audio[-extractor.analysis_window_size :], dtype=np.float32)
        raw_rms = float(np.sqrt(np.mean(window.astype(np.float64) ** 2)))
        prepared = preprocess(window)
        output[row.sample_id] = (
            None
            if raw_rms < 1e-3 or not np.any(prepared)
            else extractor.extract(prepared).chroma
        )
    return output


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def select_candidates(
    manifest: Path, output: Path, overwrite: bool = False
) -> dict[str, Any]:
    workspace_root = Path(__file__).resolve().parents[2]
    validate_output_directory(output, workspace_root)
    environment = require_stage4_environment()
    with staged_output_directory(
        output,
        overwrite=overwrite,
        workspace_root=workspace_root,
        generator="stage4-development-selection-v1",
    ) as staging:
        return _select_into(manifest, staging, environment)


def _select_into(
    manifest: Path, output: Path, environment: dict[str, Any]
) -> dict[str, Any]:
    snapshot = load_manifest_snapshot(manifest)
    rows = [row for row in snapshot.rows if row.split == "development"]
    if not rows or any(
        row.task != "chord" or row.instrument != "guitar" for row in rows
    ):
        raise ValueError(
            "selection requires a non-empty chord/guitar development split"
        )
    audio_identity = verified_audio_set_identity(snapshot.path, rows, "development")
    samples = [
        (row, load_audio(row, snapshot.path, target_sample_rate=SAMPLE_RATE))
        for row in rows
    ]
    feature_cache = {
        window: _features(samples, window)
        for window in sorted({candidate.window_seconds for candidate in CANDIDATES})
    }

    ledger: list[dict[str, Any]] = []
    prediction_rows: list[dict[str, Any]] = []
    for candidate in CANDIDATES:
        classifier = ChordTemplateClassifier(
            minimum_similarity=candidate.minimum_similarity,
            minimum_margin=candidate.minimum_margin,
            minimum_chord_tone_ratio=candidate.minimum_chord_tone_ratio,
            minimum_confidence=candidate.minimum_confidence,
        )
        records: list[dict[str, Any]] = []
        for row in rows:
            chroma = feature_cache[candidate.window_seconds][row.sample_id]
            result = None if chroma is None else classifier.classify(chroma)
            predicted = result.label if result is not None and result.recognized else ""
            record = {
                "expected_label": row.label,
                "predicted_label": predicted,
                "recognized": bool(predicted),
                "correct": bool(predicted) and predicted == row.label,
                "cents_error": None,
                "processing_time_ms": None,
            }
            records.append(record)
            prediction_rows.append(
                {
                    "candidate_id": candidate.candidate_id,
                    "sample_id": row.sample_id,
                    **record,
                    "rejection_reason": (
                        "energy_gate" if result is None else result.rejection_reason
                    ),
                }
            )
        metrics = classification_metrics(records)
        ledger.append({**asdict(candidate), **metrics})

    selected = min(
        ledger,
        key=lambda row: (
            -float(row["macro_f1"]),
            -float(row["note_accuracy"]),
            -float(row["recognition_coverage"]),
            int(row["tie_priority"]),
        ),
    )
    _write_csv(output / "candidate_ledger.csv", ledger)
    _write_csv(output / "predictions.csv", prediction_rows)
    summary = {
        "schema_version": "smarttuner-stage4-development-selection-v1",
        "manifest_sha256": snapshot.sha256,
        "audio_set_sha256": audio_identity.sha256,
        "audio_file_count": audio_identity.file_count,
        "environment": environment,
        "split": "development",
        "sample_count": len(rows),
        "candidate_count": len(CANDIDATES),
        "decision_rule": (
            "maximize Macro-F1, then accuracy, then coverage; exact ties prefer "
            "the pre-registered frozen baseline before variants"
        ),
        "selected_candidate_id": selected["candidate_id"],
        "selected_candidate": selected,
        "test_data_access": "none; this script refuses to score test rows",
        "historical_boundary": (
            "This ledger reproduces the development-only rule and candidates. "
            "It supports configuration audit but cannot cryptographically prove "
            "the wall-clock order of an earlier test run."
        ),
    }
    (output / "selection.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return summary


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    result = select_candidates(args.manifest, args.output, args.overwrite)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
