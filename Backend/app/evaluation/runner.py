"""Manifest orchestration and transactional result artifact publication."""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
from time import perf_counter
from typing import Any
import uuid

from app.evaluation.audio import RESAMPLE_METHOD, load_audio
from app.evaluation.errors import AudioLoadError, RecoverablePredictionError
from app.evaluation.environment import (
    require_stage4_environment,
    stage4_environment_identity,
)
from app.evaluation.manifest import (
    MANIFEST_SCHEMA_VERSION,
    ManifestRow,
    load_manifest_snapshot,
    verified_audio_set_identity,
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
    "error_stage",
)


class MixedEvaluatorSelectionError(ValueError):
    """Raised when one selected split would require multiple evaluators."""


class ArtifactRollbackError(RuntimeError):
    """Raised when publication fails and filesystem rollback is incomplete."""


@dataclass(frozen=True)
class _OutputPlan:
    directory: Path
    overwrite: bool
    existed: bool
    directory_identity: tuple[int, int] | None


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


def _validate_known_targets(output: Path) -> None:
    for name in GENERATED_RESULT_FILES:
        generated = output / name
        if generated.is_symlink() or (generated.exists() and not generated.is_file()):
            raise ValueError(
                f"refusing to replace non-regular generated path: {generated}"
            )


def _plan_output_directory(output_path: str | Path, overwrite: bool) -> _OutputPlan:
    output = _validated_output_path(output_path)
    existed = output.exists()
    if existed and not output.is_dir():
        raise ValueError(f"output exists and is not a directory: {output}")
    if existed and not overwrite:
        raise FileExistsError(
            f"result directory already exists: {output}; pass --overwrite"
        )
    if existed:
        _validate_known_targets(output)
    identity = None
    if existed:
        stat = output.stat()
        identity = (stat.st_dev, stat.st_ino)
    return _OutputPlan(
        directory=output,
        overwrite=overwrite,
        existed=existed,
        directory_identity=identity,
    )


def _prediction_row(row: ManifestRow, prediction: Prediction) -> dict[str, Any]:
    result = row.as_csv_dict()
    result.update(asdict(prediction))
    return result


def _sample_error_prediction(
    row: ManifestRow,
    error: AudioLoadError | RecoverablePredictionError,
    processing_time_ms: float | None,
) -> Prediction:
    from app.music.note_converter import note_name_to_midi

    expected_midi = note_name_to_midi(row.label) if row.task == "single_note" else None
    return Prediction(
        expected_label=row.label,
        expected_midi=expected_midi,
        predicted_label="",
        predicted_midi=None,
        recognized=False,
        correct=False,
        cents_error=None,
        processing_time_ms=processing_time_ms,
        error_reason=f"{type(error).__name__}: {error}",
        error_stage=error.stage,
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


def _metrics_by_chord_quality(
    prediction_rows: list[dict[str, Any]],
) -> dict[str, dict[str, dict[str, Any]]]:
    """Keep major/minor accuracy separated inside each evidence source.

    Grouping uses the expected label, never the prediction.  Otherwise a major
    chord misclassified as minor would silently migrate into the wrong
    denominator and make both quality-specific accuracies look better.
    """
    quality_groups: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for record in prediction_rows:
        expected = str(record["expected_label"])
        quality = "major" if expected.endswith("_major") else "minor"
        quality_groups.setdefault(quality, {}).setdefault(
            str(record["source_kind"]), []
        ).append(record)
    return {
        quality: {
            source_kind: classification_metrics(records)
            for source_kind, records in sorted(source_groups.items())
        }
        for quality, source_groups in sorted(quality_groups.items())
    }


def _serialize_predictions(
    prediction_rows: list[dict[str, Any]],
) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        buffer,
        fieldnames=PREDICTION_FIELDS,
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(prediction_rows)
    return buffer.getvalue().encode("utf-8")


def _serialize_confusion_matrix(
    prediction_rows: list[dict[str, Any]],
    canonical_labels: tuple[str, ...],
) -> bytes:
    fieldnames = ["source_kind", "expected_label", *canonical_labels, "<reject>"]
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        buffer,
        fieldnames=fieldnames,
        lineterminator="\n",
    )
    writer.writeheader()
    for source_kind in sorted(
        {str(record["source_kind"]) for record in prediction_rows}
    ):
        source_records = [
            record for record in prediction_rows if record["source_kind"] == source_kind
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
    return buffer.getvalue().encode("utf-8")


def _serialize_artifacts(
    prediction_rows: list[dict[str, Any]],
    summary: dict[str, Any],
    canonical_labels: tuple[str, ...],
) -> dict[str, bytes]:
    """Serialize every artifact before the output directory is mutated."""
    prediction_bytes = _serialize_predictions(prediction_rows)
    confusion_bytes = _serialize_confusion_matrix(prediction_rows, canonical_labels)
    summary["artifact_sha256"] = {
        "predictions.csv": hashlib.sha256(prediction_bytes).hexdigest(),
        "confusion_matrix.csv": hashlib.sha256(confusion_bytes).hexdigest(),
    }
    summary_bytes = (
        json.dumps(
            summary,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")
    return {
        "predictions.csv": prediction_bytes,
        "summary.json": summary_bytes,
        "confusion_matrix.csv": confusion_bytes,
    }


def _write_temp_file(path: Path, content: bytes) -> None:
    with path.open("xb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())


def _claim_output_directory(path: Path) -> None:
    """Exclusively create a target that was absent during output planning."""
    path.mkdir(parents=True, exist_ok=False)


def _atomic_replace(source: Path, destination: Path) -> None:
    os.replace(source, destination)


def _copy_backup(source: Path, destination: Path) -> None:
    """Copy and fsync an old result before any destination is replaced."""
    with source.open("rb") as source_handle:
        with destination.open("xb") as destination_handle:
            shutil.copyfileobj(source_handle, destination_handle)
            destination_handle.flush()
            os.fsync(destination_handle.fileno())


def _restore_backup(source: Path, destination: Path) -> None:
    os.replace(source, destination)


def _remove_owned_file(path: Path, errors: list[Exception]) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        errors.append(error)


def _publish_artifacts(
    plan: _OutputPlan,
    artifacts: dict[str, bytes],
) -> None:
    """Publish known files with in-process rollback; not crash-atomic as a set."""
    if tuple(artifacts) != GENERATED_RESULT_FILES:
        raise ValueError("artifact registry does not match generated result files")

    output = plan.directory
    created_output = False
    token = uuid.uuid4().hex
    temporary = {
        name: output / f".{name}.tmp-{token}" for name in GENERATED_RESULT_FILES
    }
    backups = {name: output / f".{name}.bak-{token}" for name in GENERATED_RESULT_FILES}
    backed_up: list[str] = []
    attempted: list[str] = []

    try:
        if plan.existed:
            if not output.exists():
                raise FileNotFoundError(
                    f"output disappeared after output planning: {output}"
                )
            stat = output.stat()
            current_identity = (stat.st_dev, stat.st_ino)
            if current_identity != plan.directory_identity:
                raise RuntimeError(
                    f"output changed identity after output planning: {output}"
                )
        else:
            try:
                _claim_output_directory(output)
            except FileExistsError as error:
                raise FileExistsError(
                    f"output was created after output planning: {output}"
                ) from error
            created_output = True
        if not output.is_dir():
            raise ValueError(f"output is no longer a directory: {output}")
        _validate_known_targets(output)

        for name in GENERATED_RESULT_FILES:
            _write_temp_file(temporary[name], artifacts[name])

        for name in GENERATED_RESULT_FILES:
            destination = output / name
            if destination.exists():
                _copy_backup(destination, backups[name])
                backed_up.append(name)

        for name in GENERATED_RESULT_FILES:
            attempted.append(name)
            _atomic_replace(temporary[name], output / name)
    except BaseException as publication_error:
        rollback_errors: list[Exception] = []
        preserved_backups: set[str] = set()
        for name in reversed(attempted):
            if name in backed_up:
                try:
                    _restore_backup(backups[name], output / name)
                except OSError as error:
                    preserved_backups.add(name)
                    rollback_errors.append(
                        OSError(f"failed to restore backup {backups[name]}: {error}")
                    )
            else:
                _remove_owned_file(output / name, rollback_errors)
        for path in temporary.values():
            _remove_owned_file(path, rollback_errors)
        for name, path in backups.items():
            if name not in preserved_backups and path.exists():
                _remove_owned_file(path, rollback_errors)
        if created_output:
            try:
                output.rmdir()
            except OSError as error:
                rollback_errors.append(error)
        if rollback_errors:
            details = "; ".join(str(error) for error in rollback_errors)
            raise ArtifactRollbackError(
                f"artifact publication failed and rollback was incomplete: {details}"
            ) from publication_error
        raise

    cleanup_errors: list[Exception] = []
    for path in backups.values():
        _remove_owned_file(path, cleanup_errors)
    if cleanup_errors:
        details = "; ".join(str(error) for error in cleanup_errors)
        raise OSError(f"new artifacts published but backup cleanup failed: {details}")


def evaluate_manifest(
    manifest_path: str | Path,
    split: str,
    output_path: str | Path,
    sample_rate: int = 16000,
    overwrite: bool = False,
    registry: EvaluatorRegistry | None = None,
    require_environment_lock: bool = False,
) -> dict[str, Any]:
    """Evaluate one homogeneous split and transactionally publish artifacts."""
    if sample_rate <= 0:
        raise ValueError("sample_rate must be > 0")
    environment = (
        require_stage4_environment()
        if require_environment_lock
        else stage4_environment_identity()
    )
    snapshot = load_manifest_snapshot(manifest_path)
    selected_rows = [row for row in snapshot.rows if row.split == split]
    if not selected_rows:
        raise ValueError(f"manifest has no rows for split {split!r}")

    evaluator_pairs = sorted({(row.task, row.instrument) for row in selected_rows})
    if len(evaluator_pairs) != 1:
        formatted = ", ".join(
            f"{task}/{instrument}" for task, instrument in evaluator_pairs
        )
        raise MixedEvaluatorSelectionError(
            "selected split mixes multiple task/instrument evaluator pairs: "
            f"{formatted}"
        )

    task, instrument = evaluator_pairs[0]
    evaluator = (registry or EvaluatorRegistry()).create(
        task, instrument, sample_rate=sample_rate
    )
    canonical_labels = tuple(evaluator.canonical_labels)
    audio_identity = verified_audio_set_identity(snapshot.path, selected_rows, split)
    plan = _plan_output_directory(output_path, overwrite)

    prediction_rows: list[dict[str, Any]] = []
    for row in selected_rows:
        try:
            audio = load_audio(
                row,
                snapshot.path,
                target_sample_rate=sample_rate,
            )
        except AudioLoadError as error:
            prediction = _sample_error_prediction(row, error, None)
        else:
            started = perf_counter()
            try:
                prediction = evaluator.predict(row.label, audio)
            except RecoverablePredictionError as error:
                elapsed = (perf_counter() - started) * 1000.0
                prediction = _sample_error_prediction(row, error, elapsed)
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
    all_labels = sorted({str(record["expected_label"]) for record in prediction_rows})
    summary: dict[str, Any] = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "algorithm_identifier": evaluator.algorithm_identifier,
        "manifest_sha256": snapshot.sha256,
        "audio_set_sha256": audio_identity.sha256,
        "audio_file_count": audio_identity.file_count,
        "environment": environment,
        "split": split,
        "config": {
            "sample_rate": sample_rate,
            "downmix_method": "arithmetic-mean-float64",
            "clip_boundary_method": "nearest-source-sample",
            "resample_method": RESAMPLE_METHOD,
            "algorithm": getattr(evaluator, "evaluation_config", {}),
            "timing_policy": {
                "warmup_policy": "none",
                "warmup_call_count": 0,
                "cold_start_included": True,
                "scope": "evaluator.predict only; audio loading excluded",
            },
        },
        "sample_counts": {
            "all": len(prediction_rows),
            "recognized": sum(bool(record["recognized"]) for record in prediction_rows),
            "correct": sum(bool(record["correct"]) for record in prediction_rows),
            "rejected": sum(
                not bool(record["recognized"]) for record in prediction_rows
            ),
            "errors": sum(bool(record["error_stage"]) for record in prediction_rows),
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
                "linear-interpolated 95th percentile over actual evaluator "
                "calls only; audio-load failures have null timing"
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
        **{name: aggregate_metrics[name] for name in aggregate_metric_names},
        "metrics_by_source_kind": source_metrics,
        "metrics_by_split": _metrics_by_evidence(prediction_rows, "split"),
        "metrics_by_register": _metrics_by_evidence(prediction_rows, "register"),
        "metrics_by_chord_quality": (
            _metrics_by_chord_quality(prediction_rows) if task == "chord" else None
        ),
    }
    artifacts = _serialize_artifacts(
        prediction_rows,
        summary,
        canonical_labels,
    )
    _publish_artifacts(plan, artifacts)
    return summary
