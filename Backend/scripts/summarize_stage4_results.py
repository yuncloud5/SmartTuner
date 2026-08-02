"""Consolidate Stage 4 evaluator artifacts into reviewable tables and plots."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import shutil
import sys
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

# Keep the report command executable from Backend without setting PYTHONPATH.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.chord.models import CHORD_LABELS


KNOWN_RESULT_FILES = ("predictions.csv", "summary.json", "confusion_matrix.csv")


def per_class_metrics(
    predictions: list[dict[str, str]], dataset: str
) -> list[dict[str, Any]]:
    """Compute transparent one-vs-rest rows over the fixed 24-class space."""
    rows: list[dict[str, Any]] = []
    for label in CHORD_LABELS:
        true_positive = sum(
            row["expected_label"] == label and row["predicted_label"] == label
            for row in predictions
        )
        false_positive = sum(
            row["expected_label"] != label and row["predicted_label"] == label
            for row in predictions
        )
        false_negative = sum(
            row["expected_label"] == label and row["predicted_label"] != label
            for row in predictions
        )
        support = sum(row["expected_label"] == label for row in predictions)
        precision = (
            true_positive / (true_positive + false_positive)
            if true_positive + false_positive
            else None
        )
        recall = true_positive / support if support else None
        denominator = 2 * true_positive + false_positive + false_negative
        f1 = 2 * true_positive / denominator if denominator else 0.0
        rows.append(
            {
                "dataset": dataset,
                "label": label,
                "support": support,
                "true_positive": true_positive,
                "false_positive": false_positive,
                "false_negative": false_negative,
                "precision": precision,
                "recall": recall,
                "f1": f1,
            }
        )
    return rows


def _read_result(name: str, directory: Path) -> dict[str, Any]:
    missing = [file for file in KNOWN_RESULT_FILES if not (directory / file).is_file()]
    if missing:
        raise FileNotFoundError(f"{name} misses result files: {missing}")
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    with (directory / "predictions.csv").open(encoding="utf-8", newline="") as handle:
        predictions = list(csv.DictReader(handle))
    with (directory / "confusion_matrix.csv").open(
        encoding="utf-8", newline=""
    ) as handle:
        confusion = list(csv.DictReader(handle))
    if summary.get("sample_counts", {}).get("all") != len(predictions):
        raise ValueError(f"{name} prediction count differs from summary")
    return {"summary": summary, "predictions": predictions, "confusion": confusion}


def _write_csv(
    path: Path,
    rows: list[dict[str, Any]],
    fieldnames: list[str] | None = None,
) -> None:
    if fieldnames is None:
        if not rows:
            raise ValueError(f"fieldnames required for empty table: {path.name}")
        fieldnames = list(rows[0])
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _confusion_plot(name: str, rows: list[dict[str, str]], output: Path) -> None:
    columns = [*CHORD_LABELS, "<reject>"]
    expected_rows = {row["expected_label"]: row for row in rows}
    matrix = np.array(
        [
            [int(expected_rows[label][column]) for column in columns]
            for label in CHORD_LABELS
        ],
        dtype=np.int64,
    )
    normalized = matrix / np.maximum(matrix.sum(axis=1, keepdims=True), 1)
    fig, axis = plt.subplots(figsize=(13, 11))
    image = axis.imshow(normalized, cmap="Blues", vmin=0, vmax=1, aspect="auto")
    axis.set_xticks(np.arange(len(columns)), columns, rotation=90, fontsize=7)
    axis.set_yticks(np.arange(len(CHORD_LABELS)), CHORD_LABELS, fontsize=7)
    axis.set(
        xlabel="predicted", ylabel="expected", title=f"{name} row-normalized confusion"
    )
    fig.colorbar(image, ax=axis, fraction=0.03, pad=0.02)
    fig.tight_layout()
    fig.savefig(output / f"confusion_{name}.png", dpi=170)
    plt.close(fig)


def consolidate(
    result_specs: dict[str, Path], output: Path, overwrite: bool = False
) -> dict[str, Any]:
    raw = str(output).strip()
    workspace_root = Path(__file__).resolve().parents[2]
    if raw in {"", ".", ".."} or output in {
        Path.cwd().resolve(),
        Path.home().resolve(),
        Path(output.anchor),
        workspace_root,
    }:
        raise ValueError("output must be an explicit non-root report directory")
    if output.exists() and not output.is_dir():
        raise ValueError(f"output is not a directory: {output}")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output exists: {output}; pass --overwrite")
    output.mkdir(parents=True, exist_ok=True)

    loaded = {name: _read_result(name, path) for name, path in result_specs.items()}
    comparison: list[dict[str, Any]] = []
    class_rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    for name, result in loaded.items():
        summary = result["summary"]
        quality = summary.get("metrics_by_chord_quality") or {}
        source = summary.get("aggregate_metrics_source_kind")
        comparison.append(
            {
                "dataset": name,
                "split": summary["split"],
                "manifest_sha256": summary["manifest_sha256"],
                "sample_count": summary["sample_counts"]["all"],
                "accuracy": summary["note_accuracy"],
                "macro_f1": summary["macro_f1"],
                "coverage": summary["recognition_coverage"],
                "recognized_only_accuracy": summary["recognized_only_accuracy"],
                "major_accuracy": quality.get("major", {})
                .get(source, {})
                .get("note_accuracy"),
                "minor_accuracy": quality.get("minor", {})
                .get(source, {})
                .get("note_accuracy"),
                "p95_processing_time_ms": summary["p95_processing_time_ms"],
                "algorithm_identifier": summary["algorithm_identifier"],
            }
        )
        class_rows.extend(per_class_metrics(result["predictions"], name))
        for row in result["predictions"]:
            if row["correct"].lower() == "true":
                continue
            failures.append(
                {
                    "dataset": name,
                    "sample_id": row["sample_id"],
                    "expected_label": row["expected_label"],
                    "predicted_label": row["predicted_label"] or "<reject>",
                    "error_reason": row["error_reason"],
                    "performer_id": row["performer_id"],
                    "audio_path": row["audio_path"],
                    "notes": row["notes"],
                }
            )
        _confusion_plot(name, result["confusion"], output)

        raw_directory = output / "raw" / name
        raw_directory.mkdir(parents=True, exist_ok=True)
        for filename in KNOWN_RESULT_FILES:
            shutil.copy2(result_specs[name] / filename, raw_directory / filename)

    _write_csv(output / "dataset_comparison.csv", comparison)
    _write_csv(output / "per_class_metrics.csv", class_rows)
    _write_csv(
        output / "failure_cases.csv",
        failures,
        [
            "dataset",
            "sample_id",
            "expected_label",
            "predicted_label",
            "error_reason",
            "performer_id",
            "audio_path",
            "notes",
        ],
    )
    payload = {
        "schema_version": "smarttuner-stage4-report-v1",
        "datasets": comparison,
        "failure_counts": dict(Counter(row["dataset"] for row in failures)),
        "evidence_boundary": (
            "Metrics remain dataset-specific. Isolated Guitar Chords is a "
            "single-player holdout; GuitarSet measures cross-player generalization."
        ),
    }
    (output / "summary.json").write_text(
        json.dumps(payload, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )

    fig, axis = plt.subplots(figsize=(9, 4.5))
    names = [row["dataset"] for row in comparison]
    positions = np.arange(len(names))
    width = 0.27
    axis.bar(
        positions - width,
        [row["accuracy"] for row in comparison],
        width,
        label="accuracy",
    )
    axis.bar(
        positions, [row["macro_f1"] for row in comparison], width, label="Macro-F1"
    )
    axis.bar(
        positions + width,
        [row["coverage"] for row in comparison],
        width,
        label="coverage",
    )
    axis.axhline(0.75, color="tab:red", linestyle="--", label="minimum Macro-F1")
    axis.set_xticks(positions, names, rotation=15, ha="right")
    axis.set_ylim(0, 1)
    axis.legend()
    axis.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(output / "dataset_comparison.png", dpi=170)
    plt.close(fig)
    return payload


def _result_spec(value: str) -> tuple[str, Path]:
    if "=" not in value:
        raise argparse.ArgumentTypeError("result must be NAME=PATH")
    name, path = value.split("=", 1)
    if not name or not path or not name.replace("-", "").isalnum():
        raise argparse.ArgumentTypeError("result NAME must be alphanumeric/dashes")
    return name, Path(path)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result", action="append", type=_result_spec, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    specs = {name: path.resolve() for name, path in args.result}
    if len(specs) != len(args.result):
        raise ValueError("duplicate result names are not allowed")
    payload = consolidate(specs, args.output.resolve(), args.overwrite)
    print(json.dumps(payload, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
