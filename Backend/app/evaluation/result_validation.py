"""Cross-check raw evaluator files before publishing derived reports."""

from __future__ import annotations

from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
from typing import Any

from app.evaluation.environment import (
    EXPECTED_POINTER_BITS,
    EXPECTED_PYTHON,
    EXPECTED_SYSTEM,
    STAGE4_LOCK_PATH,
    stage4_locked_packages,
)
from app.evaluation.metrics import classification_metrics


RESULT_FILES = ("predictions.csv", "summary.json", "confusion_matrix.csv")
COUNT_FIELDS = (
    "sample_count",
    "recognized_count",
    "correct_count",
    "rejected_count",
)
AGGREGATE_FIELDS = (
    "note_accuracy",
    "recognition_coverage",
    "recognized_only_accuracy",
    "mean_absolute_cents_error",
    "macro_f1",
    "p95_processing_time_ms",
    "evaluated_labels",
)


def _bool(value: str, field: str) -> bool:
    lowered = value.lower()
    if lowered not in {"true", "false"}:
        raise ValueError(f"prediction {field} must be true/false, got {value!r}")
    return lowered == "true"


def _optional_float(value: str) -> float | None:
    if value == "":
        return None
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("prediction numeric fields must be finite")
    return parsed


def _typed_prediction(row: dict[str, str]) -> dict[str, Any]:
    return {
        **row,
        "recognized": _bool(row["recognized"], "recognized"),
        "correct": _bool(row["correct"], "correct"),
        "cents_error": _optional_float(row["cents_error"]),
        "processing_time_ms": _optional_float(row["processing_time_ms"]),
    }


def _assert_equal(actual: Any, expected: Any, context: str) -> None:
    if isinstance(actual, float) or isinstance(expected, float):
        if (
            actual is None
            or expected is None
            or not math.isclose(
                float(actual), float(expected), rel_tol=1e-12, abs_tol=1e-12
            )
        ):
            raise ValueError(f"{context} differs: {actual!r} != {expected!r}")
        return
    if actual != expected:
        raise ValueError(f"{context} differs: {actual!r} != {expected!r}")


def _assert_metrics(
    summary_metrics: dict[str, Any],
    computed: dict[str, Any],
    context: str,
    *,
    include_counts: bool = True,
) -> None:
    fields = (*COUNT_FIELDS, *AGGREGATE_FIELDS) if include_counts else AGGREGATE_FIELDS
    for field in fields:
        _assert_equal(summary_metrics.get(field), computed[field], f"{context}.{field}")


def _validate_confusion(
    predictions: list[dict[str, str]], confusion: list[dict[str, str]]
) -> None:
    expected = Counter(
        (
            row["source_kind"],
            row["expected_label"],
            row["predicted_label"] or "<reject>",
        )
        for row in predictions
    )
    observed: Counter[tuple[str, str, str]] = Counter()
    row_keys: set[tuple[str, str]] = set()
    for row in confusion:
        key = (row["source_kind"], row["expected_label"])
        if key in row_keys:
            raise ValueError(f"duplicate confusion row: {key}")
        row_keys.add(key)
        for label, value in row.items():
            if label in {"source_kind", "expected_label"}:
                continue
            try:
                count = int(value)
            except ValueError as error:
                raise ValueError(
                    f"invalid confusion count for {key}/{label}"
                ) from error
            if count < 0:
                raise ValueError(f"negative confusion count for {key}/{label}")
            if count:
                observed[(key[0], key[1], label)] += count
    if observed != expected:
        raise ValueError("confusion matrix differs from predictions")


def _validate_environment_identity(environment: dict[str, Any]) -> None:
    expected_packages = stage4_locked_packages()
    expected_lock_sha256 = hashlib.sha256(STAGE4_LOCK_PATH.read_bytes()).hexdigest()
    if environment.get("lock_sha256") != expected_lock_sha256:
        raise ValueError("summary environment lock SHA differs from repository lock")
    if environment.get("python_implementation") != "CPython":
        raise ValueError("summary Python implementation differs from Stage 4 lock")
    if environment.get("python_version") != EXPECTED_PYTHON:
        raise ValueError("summary Python version differs from Stage 4 lock")
    if environment.get("expected_python_version") != EXPECTED_PYTHON:
        raise ValueError("summary expected Python version differs from Stage 4 lock")
    if environment.get("system") != EXPECTED_SYSTEM:
        raise ValueError("summary system differs from Stage 4 lock")
    if environment.get("pointer_bits") != EXPECTED_POINTER_BITS:
        raise ValueError("summary pointer width differs from Stage 4 lock")
    if environment.get("environment_matches_lock") is not True:
        raise ValueError("summary environment did not match the Stage 4 lock")
    if environment.get("package_count") != len(expected_packages):
        raise ValueError("summary package count differs from Stage 4 lock")
    if environment.get("installed_packages") != expected_packages:
        raise ValueError("summary installed packages differ from Stage 4 lock")
    if environment.get("mismatches") != []:
        raise ValueError("summary environment mismatch list must be empty")


def load_validated_result(
    directory: Path,
) -> tuple[dict[str, Any], list[dict[str, str]], list[dict[str, str]]]:
    """Load three raw files and reject every cross-file identity mismatch."""
    missing = [name for name in RESULT_FILES if not (directory / name).is_file()]
    if missing:
        raise FileNotFoundError(f"result misses files: {missing}")
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    artifact_sha256 = summary.get("artifact_sha256")
    if not isinstance(artifact_sha256, dict):
        raise ValueError("summary artifact_sha256 is missing")
    for name in ("predictions.csv", "confusion_matrix.csv"):
        expected = artifact_sha256.get(name)
        actual = hashlib.sha256((directory / name).read_bytes()).hexdigest()
        if expected != actual:
            raise ValueError(f"{name} content hash differs from summary")
    with (directory / "predictions.csv").open(encoding="utf-8", newline="") as handle:
        predictions = list(csv.DictReader(handle))
    with (directory / "confusion_matrix.csv").open(
        encoding="utf-8", newline=""
    ) as handle:
        confusion = list(csv.DictReader(handle))
    if not predictions:
        raise ValueError("result predictions must not be empty")

    typed = [_typed_prediction(row) for row in predictions]
    split_values = {row["split"] for row in predictions}
    source_values = {row["source_kind"] for row in predictions}
    if split_values != {summary.get("split")}:
        raise ValueError("prediction split differs from summary")
    if len(source_values) != 1:
        raise ValueError("Stage 4 report input must contain one evidence source kind")
    source = next(iter(source_values))
    if summary.get("aggregate_metrics_source_kind") != source:
        raise ValueError("aggregate source kind differs from predictions")

    computed = classification_metrics(typed)
    sample_counts = summary.get("sample_counts", {})
    expected_counts = {
        "all": computed["sample_count"],
        "recognized": computed["recognized_count"],
        "correct": computed["correct_count"],
        "rejected": computed["rejected_count"],
        "errors": sum(bool(row["error_stage"]) for row in predictions),
    }
    if sample_counts != expected_counts:
        raise ValueError("summary sample_counts differ from predictions")
    _assert_metrics(summary, computed, "summary", include_counts=False)
    _assert_metrics(
        summary.get("metrics_by_source_kind", {}).get(source, {}),
        computed,
        f"metrics_by_source_kind.{source}",
    )

    if all(row["task"] == "chord" for row in predictions):
        for quality in ("major", "minor"):
            records = [
                row for row in typed if row["expected_label"].endswith(f"_{quality}")
            ]
            _assert_metrics(
                summary.get("metrics_by_chord_quality", {})
                .get(quality, {})
                .get(source, {}),
                classification_metrics(records),
                f"metrics_by_chord_quality.{quality}.{source}",
            )

    for field in ("manifest_sha256", "audio_set_sha256"):
        value = summary.get(field)
        if not isinstance(value, str) or len(value) != 64:
            raise ValueError(f"summary {field} must be a SHA-256 hex digest")
    if (
        not isinstance(summary.get("audio_file_count"), int)
        or summary["audio_file_count"] <= 0
    ):
        raise ValueError("summary audio_file_count must be positive")
    environment = summary.get("environment", {})
    if not isinstance(environment, dict):
        raise ValueError("summary environment identity is missing")
    _validate_environment_identity(environment)

    _validate_confusion(predictions, confusion)
    return summary, predictions, confusion
