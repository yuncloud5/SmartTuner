"""Tests for Stage 4 per-class reporting and path safety."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

from scripts.summarize_stage4_results import (
    _write_csv,
    consolidate,
    per_class_metrics,
)


def test_per_class_metrics_keeps_false_positive_and_reject_denominators() -> None:
    predictions = [
        {"expected_label": "C_major", "predicted_label": "C_major"},
        {"expected_label": "C_major", "predicted_label": "G_major"},
        {"expected_label": "G_major", "predicted_label": ""},
    ]

    rows = {row["label"]: row for row in per_class_metrics(predictions, "fixture")}

    assert rows["C_major"]["support"] == 2
    assert rows["C_major"]["recall"] == 0.5
    assert rows["G_major"]["false_positive"] == 1
    assert rows["G_major"]["false_negative"] == 1


def test_report_refuses_workspace_output() -> None:
    with pytest.raises(ValueError, match="explicit non-root"):
        consolidate({}, Path.cwd())


def test_report_can_publish_header_only_failure_table(tmp_path: Path) -> None:
    path = tmp_path / "failures.csv"

    _write_csv(path, [], ["sample_id", "reason"])

    assert path.read_text(encoding="utf-8") == "sample_id,reason\n"


@pytest.mark.parametrize(
    "script",
    [
        "prepare_guitarset_manifest.py",
        "prepare_isolated_guitar_chords_manifest.py",
        "fetch_iowa_piano.py",
        "prepare_iowa_piano_manifest.py",
        "evaluate_manifest.py",
        "evaluate_stage4_chords.py",
        "run_stage4_experiments.py",
        "summarize_stage4_results.py",
        "summarize_stage4_piano.py",
    ],
)
def test_stage4_script_help_runs_without_pythonpath(script: str) -> None:
    """Guard the exact clean-shell entrypoint published in the report."""
    backend_root = Path(__file__).resolve().parents[1]
    environment = {key: value for key, value in __import__("os").environ.items()}
    environment.pop("PYTHONPATH", None)

    completed = subprocess.run(
        [sys.executable, str(backend_root / "scripts" / script), "--help"],
        cwd=backend_root,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert "usage:" in completed.stdout.lower()
