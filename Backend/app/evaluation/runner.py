"""Manifest orchestration and stable result artifact writing."""

from __future__ import annotations

import csv
from dataclasses import asdict
import json
from pathlib import Path
from typing import Any

from app.evaluation.audio import RESAMPLE_METHOD, load_audio
from app.evaluation.manifest import (
    MANIFEST_SCHEMA_VERSION,
    ManifestRow,
    load_manifest,
    manifest_sha256,
)
from app.evaluation.metrics import classification_metrics
from app.evaluation.protocol import Prediction
from app.evaluation.registry import EvaluatorRegistry

GENERATED_RESULT_FILES = (
    "predictions.csv",
    "summary.json",
    "confusion_matrix.csv",
)
WORKSPACE_ROOT = Path(__file__).resolve().parents[3]
PREDICTION_FIELDS = (
    "sample_id",
    "task",
    "instrument",
    "split",
    "source_kind",
    "group_id",
    "audio_path",
    "label",
    "offset_seconds",
    "duration_seconds",
    "source_url",
    "license",
    "performer_id",
    "instrument_id",
    "notes",
    "register",
    "expected_label",
    "expected_midi",
    "predicted_label",
    "predicted_midi",
    "recognized",
    "correct",
    "cents_error",
    "processing_time_ms",
    "error_reason",
)


def _validated_output_path(output_path: str | Path) -> Path:
    raw = str(output_path).strip()
    if raw in {"", ".", ".."}:
        raise ValueError("output must be an explicit non-root result directory")
    resolved = Path(output_path).resolve()
    if (
        resolved == Path(resolved.anchor)
        or resolved == Path.cwd().resolve()
        or resolved == Path.home().resolve()
        or resolved == WORKSPACE_ROOT
    ):
        raise ValueError("output must be an explicit non-root result directory")
    return resolved


def _prepare_output_directory(
    output_path: str | Path, overwrite: bool
) -> Path:
    output = _validated_output_path(output_path)
    if output.exists() and not output.is_dir():
        raise ValueError(f"output exists and is not a directory: {output}")
    if output.exists() and not overwrite:
        raise FileExistsError(
            f"result directory already exists: {output}; pass --overwrite"
        )
    output.mkdir(parents=True, exist_ok=True)
    if overwrite:
        generated_paths = [output / name for name in GENERATED_RESULT_FILES]
        for generated in generated_paths:
            if generated.exists() and not generated.is_file():
                raise ValueError(
                    f"refusing to replace non-file generated path: {generated}"
                )
        for generated in generated_paths:
            if generated.exists():
                generated.unlink()
    return output


def _prediction_row(row: ManifestRow, prediction: Prediction) -> dict[str, Any]:
    result = row.as_csv_dict()
    result.update(asdict(prediction))
    return result


def _error_prediction(row: ManifestRow, error: Exception) -> Prediction:
    from app.music.note_converter import note_name_to_midi

    expected_midi = (
        note_name_to_midi(row.label) if row.task == "single_note" else None
    )
    return Prediction(
        expected_label=row.label,
        expected_midi=expected_midi,
        predicted_label="",
        predicted_midi=None,
        recognized=False,
        correct=False,
        cents_error=None,
        processing_time_ms=0.0,
        error_reason=f"audio_error: {type(error).__name__}: {error}",
    )


def _piano_register(expected_midi: int | None) -> str:
    if expected_midi is None:
        return "not_applicable"
    if 21 <= expected_midi <= 47:
        return "low"
    if 48 <= expected_midi <= 83:
        return "middle"
    if 84 <= expected_midi <= 108:
        return "high"
    return "out_of_range"


def _metrics_by_evidence(
    prediction_rows: list[dict[str, Any]], grouping_field: str
) -> dict[str, dict[str, dict[str, Any]]]:
    groups: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for record in prediction_rows:
        group_value = str(record[grouping_field])
        groups.setdefault(group_value, {}).setdefault(
            str(record["source_kind"]), []
        ).append(record)
    return {
        group_value: {
            source_kind: classification_metrics(records)
            for source_kind, records in sorted(source_groups.items())
        }
        for group_value, source_groups in sorted(groups.items())
    }


def _write_predictions(
    output: Path, prediction_rows: list[dict[str, Any]]
) -> None:
    with (output / "predictions.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=PREDICTION_FIELDS)
        writer.writeheader()
        writer.writerows(prediction_rows)


def _write_confusion_matrix(
    output: Path,
    prediction_rows: list[dict[str, Any]],
    canonical_labels: tuple[str, ...],
) -> None:
    fieldnames = ["source_kind", "expected_label", *canonical_labels, "<reject>"]
    with (output / "confusion_matrix.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for source_kind in sorted(
            {str(record["source_kind"]) for record in prediction_rows}
        ):
            source_records = [
                record
                for record in prediction_rows
                if record["source_kind"] == source_kind
            ]
            for expected_label in sorted(
                {str(record["expected_label"]) for record in source_records}
            ):
                matrix_row: dict[str, Any] = {
                    "source_kind": source_kind,
                    "expected_label": expected_label,
                    **{label: 0 for label in canonical_labels},
                    "<reject>": 0,
                }
                for record in source_records:
                    if record["expected_label"] != expected_label:
                        continue
                    predicted = str(record["predicted_label"])
                    column = predicted if predicted in canonical_labels else "<reject>"
                    matrix_row[column] += 1
                writer.writerow(matrix_row)


def evaluate_manifest(
    manifest_path: str | Path,
    split: str,
    output_path: str | Path,
    sample_rate: int = 16000,
    overwrite: bool = False,
    registry: EvaluatorRegistry | None = None,
) -> dict[str, Any]:
    """Evaluate one split and write the three versioned result artifacts."""
    if sample_rate <= 0:
        raise ValueError("sample_rate must be > 0")
    manifest = Path(manifest_path).resolve()
    rows = load_manifest(manifest)
    selected_rows = [row for row in rows if row.split == split]
    if not selected_rows:
        raise ValueError(f"manifest has no rows for split {split!r}")

    evaluator_registry = registry or EvaluatorRegistry()
    evaluators: dict[tuple[str, str], Any] = {}
    canonical_labels: list[str] = []
    algorithm_identifiers: set[str] = set()
    for row in selected_rows:
        key = (row.task, row.instrument)
        if key not in evaluators:
            evaluator = evaluator_registry.create(
                row.task, row.instrument, sample_rate=sample_rate
            )
            evaluators[key] = evaluator
            algorithm_identifiers.add(evaluator.algorithm_identifier)
            canonical_labels.extend(evaluator.canonical_labels)

    output = _prepare_output_directory(output_path, overwrite)
    prediction_rows: list[dict[str, Any]] = []
    for row in selected_rows:
        evaluator = evaluators[(row.task, row.instrument)]
        try:
            audio = load_audio(row, manifest, target_sample_rate=sample_rate)
            prediction = evaluator.predict(row.label, audio)
        except Exception as error:
            prediction = _error_prediction(row, error)
        record = _prediction_row(row, prediction)
        record["register"] = (
            _piano_register(prediction.expected_midi)
            if row.instrument == "piano"
            else "not_applicable"
        )
        prediction_rows.append(record)

    source_metrics = {
        source_kind: classification_metrics(
            [
                record
                for record in prediction_rows
                if record["source_kind"] == source_kind
            ]
        )
        for source_kind in sorted(
            {str(record["source_kind"]) for record in prediction_rows}
        )
    }
    aggregate_metric_names = (
        "note_accuracy",
        "recognition_coverage",
        "recognized_only_accuracy",
        "mean_absolute_cents_error",
        "macro_f1",
        "p95_processing_time_ms",
    )
    homogeneous_source_kind = (
        next(iter(source_metrics)) if len(source_metrics) == 1 else None
    )
    aggregate_metrics = (
        source_metrics[homogeneous_source_kind]
        if homogeneous_source_kind is not None
        else {name: None for name in aggregate_metric_names}
    )
    all_labels = sorted(
        {str(record["expected_label"]) for record in prediction_rows}
    )
    summary: dict[str, Any] = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "algorithm_identifier": (
            next(iter(algorithm_identifiers))
            if len(algorithm_identifiers) == 1
            else sorted(algorithm_identifiers)
        ),
        "manifest_sha256": manifest_sha256(manifest),
        "split": split,
        "config": {
            "sample_rate": sample_rate,
            "downmix_method": "arithmetic-mean-float64",
            "clip_boundary_method": "nearest-source-sample",
            "resample_method": RESAMPLE_METHOD,
        },
        "sample_counts": {
            "all": len(prediction_rows),
            "recognized": sum(
                bool(record["recognized"]) for record in prediction_rows
            ),
            "correct": sum(bool(record["correct"]) for record in prediction_rows),
            "rejected": sum(
                not bool(record["recognized"]) for record in prediction_rows
            ),
            "errors": sum(
                str(record["error_reason"]).startswith("audio_error:")
                or (
                    bool(record["error_reason"])
                    and record["error_reason"] != "unrecognized"
                )
                for record in prediction_rows
            ),
        },
        "evaluated_labels": all_labels,
        "metric_definitions": {
            "note_accuracy": "correct / all selected samples",
            "recognition_coverage": "recognized / all selected samples",
            "recognized_only_accuracy": "correct / recognized samples",
            "mean_absolute_cents_error": (
                "mean absolute cents error over correctly classified samples"
            ),
            "macro_f1": (
                "unweighted F1 over sorted labels present in expected rows; "
                "rejects contribute false negatives and are not a scored class"
            ),
            "p95_processing_time_ms": (
                "linear-interpolated 95th percentile recognizer processing time"
            ),
            "empty_denominator": "null",
        },
        "evidence_isolation": (
            "Metrics are never merged across synthetic, public, and real rows."
        ),
        "aggregate_metrics_source_kind": homogeneous_source_kind,
        "aggregate_metrics_suppressed_reason": (
            None
            if homogeneous_source_kind is not None
            else "selected rows contain multiple source_kind values"
        ),
        **{
            name: aggregate_metrics[name] for name in aggregate_metric_names
        },
        "metrics_by_source_kind": source_metrics,
        "metrics_by_split": _metrics_by_evidence(prediction_rows, "split"),
        "metrics_by_register": _metrics_by_evidence(
            prediction_rows, "register"
        ),
    }
    _write_predictions(output, prediction_rows)
    _write_confusion_matrix(
        output, prediction_rows, tuple(dict.fromkeys(canonical_labels))
    )
    with (output / "summary.json").open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
    return summary
