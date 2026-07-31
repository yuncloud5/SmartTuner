"""Dependency-light generic classification and reject metrics."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Optional

import numpy as np

MetricRecord = Mapping[str, Any]


def _ratio(numerator: int, denominator: int) -> Optional[float]:
    return numerator / denominator if denominator else None


def classification_metrics(records: Sequence[MetricRecord]) -> dict[str, Any]:
    """Compute metrics with ``None`` for every empty denominator."""
    count = len(records)
    recognized = sum(bool(record["recognized"]) for record in records)
    correct = sum(bool(record["correct"]) for record in records)
    labels = sorted({str(record["expected_label"]) for record in records})

    f1_values: list[float] = []
    for label in labels:
        true_positive = sum(
            record["expected_label"] == label
            and record.get("predicted_label") == label
            for record in records
        )
        false_positive = sum(
            record["expected_label"] != label
            and record.get("predicted_label") == label
            for record in records
        )
        false_negative = sum(
            record["expected_label"] == label
            and record.get("predicted_label") != label
            for record in records
        )
        denominator = 2 * true_positive + false_positive + false_negative
        f1_values.append(
            2 * true_positive / denominator if denominator else 0.0
        )

    correct_cents = [
        abs(float(record["cents_error"]))
        for record in records
        if record["correct"] and record.get("cents_error") is not None
    ]
    processing_times = [
        float(record["processing_time_ms"])
        for record in records
        if record.get("processing_time_ms") is not None
    ]
    return {
        "sample_count": count,
        "recognized_count": recognized,
        "correct_count": correct,
        "rejected_count": count - recognized,
        "note_accuracy": _ratio(correct, count),
        "recognition_coverage": _ratio(recognized, count),
        "recognized_only_accuracy": _ratio(correct, recognized),
        "mean_absolute_cents_error": (
            float(np.mean(correct_cents)) if correct_cents else None
        ),
        "macro_f1": float(np.mean(f1_values)) if f1_values else None,
        "p95_processing_time_ms": (
            float(np.percentile(processing_times, 95))
            if processing_times
            else None
        ),
        "evaluated_labels": labels,
    }
