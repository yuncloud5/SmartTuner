"""Focused tests for the public-piano Stage 4 report."""

from pathlib import Path

import pytest

from scripts.summarize_stage4_piano import _write_csv, dynamic_from_notes, summarize


@pytest.mark.parametrize("dynamic", ["pp", "mf", "ff"])
def test_dynamic_is_read_from_explicit_manifest_notes(dynamic: str) -> None:
    assert dynamic_from_notes(f"dynamic={dynamic}; fixed clip") == dynamic


def test_dynamic_rejects_missing_or_unknown_value() -> None:
    with pytest.raises(ValueError, match="missing supported dynamic"):
        dynamic_from_notes("dynamic=fff; fixed clip")


def test_piano_report_refuses_workspace_output() -> None:
    with pytest.raises(ValueError, match="explicit non-root"):
        summarize(Path("missing"), Path.cwd())


def test_piano_report_can_publish_no_failure_rows(tmp_path: Path) -> None:
    path = tmp_path / "failures.csv"

    _write_csv(path, [], ["sample_id", "reason"])

    assert path.read_text(encoding="utf-8") == "sample_id,reason\n"
