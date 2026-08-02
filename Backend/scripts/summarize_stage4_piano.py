"""Publish reviewable Stage 4 public-piano evidence from a raw evaluator run."""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import shutil
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


KNOWN_RESULT_FILES = ("predictions.csv", "summary.json", "confusion_matrix.csv")


def dynamic_from_notes(notes: str) -> str:
    """Read the explicit manifest field without guessing from a local path."""
    for part in notes.split(";"):
        key, separator, value = part.strip().partition("=")
        if separator and key == "dynamic" and value in {"pp", "mf", "ff"}:
            return value
    raise ValueError(f"missing supported dynamic in notes: {notes!r}")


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


def _group_metrics(rows: list[dict[str, str]], field: str) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        groups[row[field]].append(row)
    output: list[dict[str, Any]] = []
    for name, records in sorted(groups.items()):
        recognized = [row for row in records if row["recognized"].lower() == "true"]
        correct = [row for row in records if row["correct"].lower() == "true"]
        cents = [
            abs(float(row["cents_error"])) for row in correct if row["cents_error"]
        ]
        output.append(
            {
                field: name,
                "sample_count": len(records),
                "recognized_count": len(recognized),
                "correct_count": len(correct),
                "accuracy": len(correct) / len(records),
                "coverage": len(recognized) / len(records),
                "mean_absolute_cents_error": float(np.mean(cents)) if cents else None,
            }
        )
    return output


def summarize(result: Path, output: Path, overwrite: bool = False) -> dict[str, Any]:
    """Copy raw evidence, derive transparent groups, and render two plots."""
    workspace_root = Path(__file__).resolve().parents[2]
    raw_output = str(output).strip()
    if raw_output in {"", ".", ".."} or output in {
        Path.cwd().resolve(),
        Path.home().resolve(),
        Path(output.anchor),
        workspace_root,
    }:
        raise ValueError("output must be an explicit non-root report directory")
    missing = [name for name in KNOWN_RESULT_FILES if not (result / name).is_file()]
    if missing:
        raise FileNotFoundError(f"result misses files: {missing}")
    if output.exists() and not output.is_dir():
        raise ValueError(f"output is not a directory: {output}")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output exists: {output}; pass --overwrite")
    output.mkdir(parents=True, exist_ok=True)

    raw_directory = output / "raw"
    raw_directory.mkdir(exist_ok=True)
    for name in KNOWN_RESULT_FILES:
        shutil.copy2(result / name, raw_directory / name)
    summary = json.loads((result / "summary.json").read_text(encoding="utf-8"))
    with (result / "predictions.csv").open(encoding="utf-8", newline="") as handle:
        predictions = list(csv.DictReader(handle))
    if summary["sample_counts"]["all"] != len(predictions):
        raise ValueError("prediction count differs from summary")

    enriched = []
    failures = []
    for row in predictions:
        item = {**row, "dynamic": dynamic_from_notes(row["notes"])}
        enriched.append(item)
        if row["correct"].lower() != "true":
            failures.append(item)
    dynamic_metrics = _group_metrics(enriched, "dynamic")
    register_metrics = _group_metrics(enriched, "register")
    _write_csv(output / "metrics_by_dynamic.csv", dynamic_metrics)
    _write_csv(output / "metrics_by_register.csv", register_metrics)
    _write_csv(
        output / "failure_cases.csv",
        failures,
        list(enriched[0]),
    )

    timings = [
        (float(row["processing_time_ms"]), row["sample_id"])
        for row in predictions
        if row["processing_time_ms"]
    ]
    maximum_time, maximum_sample = max(timings)
    report = {
        "schema_version": "smarttuner-stage4-piano-report-v1",
        "algorithm_identifier": summary["algorithm_identifier"],
        "manifest_sha256": summary["manifest_sha256"],
        "sample_count": summary["sample_counts"]["all"],
        "accuracy": summary["note_accuracy"],
        "coverage": summary["recognition_coverage"],
        "mean_absolute_cents_error": summary["mean_absolute_cents_error"],
        "p95_processing_time_ms": summary["p95_processing_time_ms"],
        "maximum_processing_time_ms": maximum_time,
        "maximum_processing_time_sample": maximum_sample,
        "failure_count": len(failures),
        "metrics_by_dynamic": dynamic_metrics,
        "metrics_by_register": register_metrics,
        "evidence_boundary": (
            "First untouched 33-file Iowa evaluation; no post-result tuning is "
            "reported as independent. One piano, performer, and 2001 session."
        ),
    }
    (output / "summary.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )

    names = [row["register"] for row in register_metrics]
    positions = np.arange(len(names))
    width = 0.36
    fig, axis = plt.subplots(figsize=(8, 4.5))
    axis.bar(
        positions - width / 2,
        [row["accuracy"] for row in register_metrics],
        width,
        label="accuracy",
    )
    axis.bar(
        positions + width / 2,
        [row["coverage"] for row in register_metrics],
        width,
        label="coverage",
    )
    axis.axhline(0.95, color="tab:red", linestyle="--", label="95% target")
    axis.set_xticks(positions, names)
    axis.set_ylim(0, 1)
    axis.set_ylabel("ratio")
    axis.legend()
    axis.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(output / "piano_accuracy_by_register.png", dpi=170)
    plt.close(fig)

    correct = [row for row in enriched if row["correct"].lower() == "true"]
    fig, axis = plt.subplots(figsize=(10, 4.5))
    axis.scatter(
        np.arange(len(correct)),
        [abs(float(row["cents_error"])) for row in correct],
        c=[{"low": 0, "middle": 1, "high": 2}[row["register"]] for row in correct],
        cmap="viridis",
    )
    axis.axhline(10, color="tab:red", linestyle="--", label="10 cents target")
    axis.set(xlabel="correct sample index", ylabel="absolute cents error")
    axis.legend()
    axis.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(output / "piano_cents_error.png", dpi=170)
    plt.close(fig)
    return report


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    report = summarize(args.result.resolve(), args.output.resolve(), args.overwrite)
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
