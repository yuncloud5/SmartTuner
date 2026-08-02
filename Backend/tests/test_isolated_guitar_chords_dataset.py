"""Tests for the fresh Isolated Guitar Chords holdout index."""

from __future__ import annotations

import json
import hashlib
import io
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from app.chord.models import CHORD_LABELS
from app.evaluation.manifest import load_manifest
from scripts.fetch_isolated_guitar_chords import (
    HoldoutFile,
    _download,
    _verify,
    load_holdout_index,
)
from scripts.prepare_isolated_guitar_chords_manifest import (
    canonical_label,
    write_manifest,
)


def _directory_label(label: str) -> str:
    root, quality = label.split("_")
    return root + ("m" if quality == "minor" else "")


def test_fixed_tree_index_excludes_noise_and_requires_24_by_6(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload: list[dict[str, object]] = []
    for label in CHORD_LABELS:
        directory = _directory_label(label)
        for index in range(6):
            payload.append(
                {
                    "type": "file",
                    "path": f"data/Test/{directory}/{directory}-{index}.wav",
                    "size": 10,
                    "lfs": {"oid": f"{index:064x}"},
                }
            )
    payload.append(
        {
            "type": "file",
            "path": "data/Test/Noise/noise.wav",
            "size": 10,
            "lfs": {"oid": "f" * 64},
        }
    )
    monkeypatch.setattr(
        "scripts.fetch_isolated_guitar_chords._read_json", lambda url: payload
    )

    files = load_holdout_index()

    assert len(files) == 144
    assert all("/Noise/" not in item.path for item in files)


def test_file_verification_requires_size_and_sha256(tmp_path: Path) -> None:
    path = tmp_path / "audio.wav"
    path.write_bytes(b"fixed")
    expected = HoldoutFile(
        path="data/Test/A/audio.wav",
        size=5,
        sha256=hashlib.sha256(b"fixed").hexdigest(),
    )
    _verify(path, expected)
    with pytest.raises(ValueError, match="size mismatch"):
        _verify(path, HoldoutFile(expected.path, 4, expected.sha256))


def test_holdout_download_verifies_partial_and_recovers_corrupt_final(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = b"fixed"
    item = HoldoutFile(
        path="data/Test/A/audio.wav",
        size=len(expected),
        sha256=hashlib.sha256(expected).hexdigest(),
    )
    responses = [b"wrong", expected]
    monkeypatch.setattr(
        "scripts.fetch_isolated_guitar_chords.urllib.request.urlopen",
        lambda *args, **kwargs: io.BytesIO(responses.pop(0)),
    )

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        _download(tmp_path, item)
    target = tmp_path / item.path
    assert not target.exists()
    assert not target.with_suffix(".wav.part").exists()

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"stale")
    _download(tmp_path, item)
    assert target.read_bytes() == expected


def test_manifest_indexes_fresh_test_only_with_all_24_classes(
    tmp_path: Path,
) -> None:
    audio = np.zeros(8_000, dtype=np.float32)
    for label in CHORD_LABELS:
        directory = tmp_path / "data" / "Test" / _directory_label(label)
        directory.mkdir(parents=True)
        for index in range(6):
            sf.write(directory / f"sample-{index}.wav", audio, 8_000)

    manifest, summary_path = write_manifest(tmp_path)
    rows = load_manifest(manifest)
    summary = json.loads(summary_path.read_text(encoding="utf-8"))

    assert len(rows) == 144
    assert {row.split for row in rows} == {"test"}
    assert {row.label for row in rows} == set(CHORD_LABELS)
    assert {row.group_id for row in rows} == {
        "isolated-guitar-chords-single-recording-setup"
    }
    assert summary["training_boundary"] == "upstream Train not used or indexed"
    assert canonical_label("A#m") == "A#_minor"
