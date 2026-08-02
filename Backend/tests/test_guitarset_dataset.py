"""Tests for the pinned GuitarSet fetch and manifest preparation scripts."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
import zipfile

import pytest

from app.chord.models import CHORD_LABELS
from app.evaluation.manifest import MANIFEST_FIELDS, load_manifest
from scripts.fetch_guitarset import (
    ArchiveSpec,
    download_archive,
    extract_archive,
    verify_archive,
)
from scripts.prepare_guitarset_manifest import _performed_family, write_manifest


def _make_archive(path: Path, members: dict[str, bytes]) -> ArchiveSpec:
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    content = path.read_bytes()
    return ArchiveSpec(
        name=path.name,
        size=len(content),
        md5=hashlib.md5(content, usedforsecurity=False).hexdigest(),
        extracted_directory="content",
    )


def test_archive_requires_pinned_size_and_digest_and_extracts_idempotently(
    tmp_path: Path,
) -> None:
    archive_path = tmp_path / "fixture.zip"
    spec = _make_archive(archive_path, {"nested/example.txt": b"verified"})

    verify_archive(archive_path, spec)
    destination = tmp_path / "content"
    extract_archive(archive_path, destination, spec)
    extract_archive(archive_path, destination, spec)

    assert (destination / "nested" / "example.txt").read_bytes() == b"verified"
    marker = json.loads(
        (destination / ".smarttuner-source.json").read_text(encoding="utf-8")
    )
    assert marker["archive_md5"] == spec.md5

    archive_path.write_bytes(archive_path.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="size mismatch"):
        verify_archive(archive_path, spec)


def test_archive_rejects_path_traversal_before_extraction(tmp_path: Path) -> None:
    archive_path = tmp_path / "unsafe.zip"
    spec = _make_archive(archive_path, {"../escape.txt": b"no"})

    with pytest.raises(ValueError, match="unsafe archive path"):
        extract_archive(archive_path, tmp_path / "content", spec)

    assert not (tmp_path / "escape.txt").exists()
    assert not (tmp_path / "content").exists()


class _DownloadResponse(io.BytesIO):
    status = 200
    headers: dict[str, str] = {}


def test_archive_download_verifies_partial_before_publish_and_recovers_corrupt_final(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = b"fixed"
    spec = ArchiveSpec(
        name="fixture.zip",
        size=len(expected),
        md5=hashlib.md5(expected, usedforsecurity=False).hexdigest(),
        extracted_directory="content",
    )
    target = tmp_path / spec.name
    responses = [b"wrong", expected]
    monkeypatch.setattr(
        "scripts.fetch_guitarset.urllib.request.urlopen",
        lambda *args, **kwargs: _DownloadResponse(responses.pop(0)),
    )

    with pytest.raises(ValueError, match="MD5 mismatch"):
        download_archive(target, spec)
    assert not target.exists()
    assert not target.with_name(target.name + ".part").exists()

    target.write_bytes(b"stale")
    download_archive(target, spec)
    assert target.read_bytes() == expected


def test_archive_resume_rejects_wrong_content_range(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = ArchiveSpec("fixture.zip", 6, "0" * 32, "content")
    target = tmp_path / spec.name
    partial = target.with_name(target.name + ".part")
    partial.write_bytes(b"abc")
    response = _DownloadResponse(b"def")
    response.status = 206
    response.headers = {"Content-Range": "bytes 2-5/6"}
    monkeypatch.setattr(
        "scripts.fetch_guitarset.urllib.request.urlopen",
        lambda *args, **kwargs: response,
    )

    with pytest.raises(ValueError, match="Content-Range"):
        download_archive(target, spec)
    assert not target.exists()
    assert not partial.exists()


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Bb:maj7/3", "A#_major"),
        ("C:9/1", "C_major"),
        ("F#:min7(4)/5", "F#_minor"),
        ("D:sus2/1", None),
        ("E:(1,5)/1", None),
        ("A:maj(*3)/1", None),
        ("G:aug/1", None),
    ],
)
def test_performed_family_reduction_requires_a_supported_third(
    value: str, expected: str | None
) -> None:
    assert _performed_family(value) == expected


def _guitarset_value(label: str) -> str:
    root, quality = label.split("_")
    return f"{root}:{'maj' if quality == 'major' else 'min'}"


def _write_minimal_dataset(root: Path) -> None:
    annotations = root / "annotation"
    audio = root / "audio_mono-mic"
    annotations.mkdir(parents=True)
    audio.mkdir()
    labels = list(CHORD_LABELS) + ["C_major"] * 6
    for player in range(6):
        for index, label in enumerate(labels):
            stem = f"{player:02d}_piece{index:02d}_comp"
            value = "Bb:maj" if label == "A#_major" else _guitarset_value(label)
            performed_value = f"{value}/1"
            document = {
                "annotations": [
                    {
                        "namespace": "chord",
                        "annotation_metadata": {"data_source": ""},
                        "data": [
                            {
                                "time": 1.0,
                                "duration": 2.0,
                                "value": value,
                            }
                        ],
                    },
                    {
                        "namespace": "chord",
                        "annotation_metadata": {
                            "data_source": "manual performed estimate"
                        },
                        "data": [
                            {
                                "time": 1.0,
                                "duration": 2.0,
                                "value": performed_value,
                            }
                        ],
                    },
                ]
            }
            (annotations / f"{stem}.jams").write_text(
                json.dumps(document), encoding="utf-8"
            )
            (audio / f"{stem}_mic.wav").write_bytes(b"fixture")


def test_manifest_is_performer_isolated_complete_and_deterministic(
    tmp_path: Path,
) -> None:
    _write_minimal_dataset(tmp_path)

    manifest, summary_path = write_manifest(tmp_path)
    rows = load_manifest(manifest)
    summary = json.loads(summary_path.read_text(encoding="utf-8"))

    assert len(rows) == 180
    assert summary["sample_counts"] == {"development": 60, "test": 120}
    assert summary["selection_counts"] == {"selected": 180}
    assert summary["split_policy"]["isolation_unit"] == "performer"
    assert set(summary["label_counts"]["development"]) == set(CHORD_LABELS)
    assert set(summary["label_counts"]["test"]) == set(CHORD_LABELS)
    assert {row.performer_id for row in rows if row.split == "development"} == {
        "guitarset-player-00",
        "guitarset-player-01",
    }
    assert {row.performer_id for row in rows if row.split == "test"} == {
        "guitarset-player-02",
        "guitarset-player-03",
        "guitarset-player-04",
        "guitarset-player-05",
    }
    assert not (
        {row.group_id for row in rows if row.split == "development"}
        & {row.group_id for row in rows if row.split == "test"}
    )
    assert all(row.duration_seconds == pytest.approx(0.768) for row in rows)
    assert any(row.label == "A#_major" for row in rows)

    with manifest.open(encoding="utf-8", newline="") as handle:
        assert next(csv.reader(handle)) == list(MANIFEST_FIELDS)
    with pytest.raises(FileExistsError, match="pass --overwrite"):
        write_manifest(tmp_path)
