"""Tests for Stage 4 per-class reporting and path safety."""

from __future__ import annotations

import csv
import os
from pathlib import Path
import subprocess
import sys

import pytest
import soundfile as sf

from app.chord.models import CHORD_LABELS
from app.evaluation.manifest import MANIFEST_FIELDS
from app.evaluation.publication import staged_output_directory

from scripts.summarize_stage4_results import (
    _write_csv,
    consolidate,
    per_class_metrics,
)
from scripts.verify_stage4_environment import verify
from scripts.run_stage4_experiments import synthetic_chord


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


def test_report_refuses_resolved_workspace_alias() -> None:
    workspace = Path(__file__).resolve().parents[2]
    with pytest.raises(ValueError, match="explicit non-root"):
        consolidate({}, workspace / "Backend" / "..", overwrite=True)


def test_transactional_directory_publish_rolls_back_and_removes_stale_files(
    tmp_path: Path,
) -> None:
    target = tmp_path / "report"
    with staged_output_directory(
        target,
        overwrite=False,
        workspace_root=Path.cwd(),
        generator="fixture-report-v1",
    ) as staging:
        (staging / "old.txt").write_text("old", encoding="utf-8")

    with pytest.raises(RuntimeError, match="injected"):
        with staged_output_directory(
            target,
            overwrite=True,
            workspace_root=Path.cwd(),
            generator="fixture-report-v1",
        ) as staging:
            (staging / "new.txt").write_text("new", encoding="utf-8")
            raise RuntimeError("injected")
    assert (target / "old.txt").read_text(encoding="utf-8") == "old"

    with staged_output_directory(
        target,
        overwrite=True,
        workspace_root=Path.cwd(),
        generator="fixture-report-v1",
    ) as staging:
        (staging / "new.txt").write_text("new", encoding="utf-8")
    assert (target / "new.txt").read_text(encoding="utf-8") == "new"
    assert not (target / "old.txt").exists()


def test_transactional_directory_refuses_unowned_or_other_generator(
    tmp_path: Path,
) -> None:
    target = tmp_path / "ordinary-directory"
    target.mkdir()
    important = target / "important.txt"
    important.write_text("keep", encoding="utf-8")

    with pytest.raises(PermissionError, match="unowned"):
        with staged_output_directory(
            target,
            overwrite=True,
            workspace_root=Path.cwd(),
            generator="fixture-report-v1",
        ):
            pass
    assert important.read_text(encoding="utf-8") == "keep"

    owned = tmp_path / "owned"
    with staged_output_directory(
        owned,
        overwrite=False,
        workspace_root=Path.cwd(),
        generator="first-generator-v1",
    ):
        pass
    with pytest.raises(PermissionError, match="different generator"):
        with staged_output_directory(
            owned,
            overwrite=True,
            workspace_root=Path.cwd(),
            generator="second-generator-v1",
        ):
            pass


def test_transactional_directory_revalidates_target_moved_during_generation(
    tmp_path: Path,
) -> None:
    target = tmp_path / "report"
    displaced_owned = tmp_path / "displaced-owned"
    with staged_output_directory(
        target,
        overwrite=False,
        workspace_root=Path.cwd(),
        generator="fixture-report-v1",
    ):
        pass

    with pytest.raises(PermissionError, match="changed identity"):
        with staged_output_directory(
            target,
            overwrite=True,
            workspace_root=Path.cwd(),
            generator="fixture-report-v1",
        ) as staging:
            (staging / "new.txt").write_text("new", encoding="utf-8")
            os.replace(target, displaced_owned)
            target.mkdir()
            (target / "important.txt").write_text("keep", encoding="utf-8")

    assert (target / "important.txt").read_text(encoding="utf-8") == "keep"
    assert displaced_owned.is_dir()


def test_report_can_publish_header_only_failure_table(tmp_path: Path) -> None:
    path = tmp_path / "failures.csv"

    _write_csv(path, [], ["sample_id", "reason"])

    assert path.read_text(encoding="utf-8") == "sample_id,reason\n"


def test_active_stage4_environment_reports_lock_status_consistently() -> None:
    result = verify()

    assert result["package_count"] == 34
    assert result["matches"] is (result["mismatches"] == [])
    if not result["matches"]:
        assert all(isinstance(item, str) and item for item in result["mismatches"])


def test_root_level_selection_evaluation_and_summary_commands(
    tmp_path: Path,
) -> None:
    audio = tmp_path / "audio"
    audio.mkdir()
    rows = []
    for label in CHORD_LABELS:
        path = audio / f"{label}.wav"
        sf.write(path, synthetic_chord(label), 16_000, subtype="FLOAT")
        rows.append(
            {
                "sample_id": f"fixture-{label}",
                "task": "chord",
                "instrument": "guitar",
                "split": "development",
                "source_kind": "synthetic",
                "group_id": "fixture-development",
                "audio_path": path.relative_to(tmp_path).as_posix(),
                "label": label,
                "offset_seconds": "",
                "duration_seconds": "",
                "source_url": "",
                "license": "",
                "performer_id": "fixture",
                "instrument_id": "fixture",
                "notes": "root-level CLI fixture",
            }
        )
    manifest = tmp_path / "manifest.csv"
    with manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    workspace = Path(__file__).resolve().parents[2]
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    commands = [
        [
            sys.executable,
            "Backend/scripts/select_stage4_chord_config.py",
            "--manifest",
            str(manifest),
            "--output",
            str(tmp_path / "selection"),
        ],
        [
            sys.executable,
            "Backend/scripts/evaluate_stage4_chords.py",
            "--manifest",
            str(manifest),
            "--split",
            "development",
            "--output",
            str(tmp_path / "evaluation"),
        ],
        [
            sys.executable,
            "Backend/scripts/summarize_stage4_results.py",
            "--result",
            f"fixture={tmp_path / 'evaluation'}",
            "--output",
            str(tmp_path / "report"),
        ],
    ]
    lock_matches = bool(verify()["matches"])
    if not lock_matches:
        # Product/development environments must fail closed instead of
        # publishing artifacts under the historical Stage 4 evidence identity.
        for command in commands[:2]:
            completed = subprocess.run(
                command,
                cwd=workspace,
                env=environment,
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
            )
            assert completed.returncode != 0
            assert "differs from Stage 4 lock" in completed.stderr
        return

    for command in commands:
        completed = subprocess.run(
            command,
            cwd=workspace,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert completed.returncode == 0, completed.stderr

    assert (tmp_path / "selection" / "candidate_ledger.csv").is_file()
    assert (tmp_path / "report" / "dataset_comparison.csv").is_file()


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
        "select_stage4_chord_config.py",
        "verify_stage4_environment.py",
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
