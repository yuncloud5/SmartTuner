"""Strict version-1 CSV manifest loading and validation."""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
import hashlib
import io
import json
import math
from pathlib import Path
from typing import Any, Optional, cast

from app.chord.models import parse_chord_label
from app.music.note_converter import midi_to_note_name, note_name_to_midi

MANIFEST_SCHEMA_VERSION = "smarttuner-evaluation-manifest-v1"
MANIFEST_FIELDS = (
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
)
SUPPORTED_TASKS = frozenset({"single_note", "chord"})
SUPPORTED_INSTRUMENTS = frozenset({"piano", "guitar"})
SUPPORTED_SPLITS = frozenset({"development", "test", "acceptance"})
SUPPORTED_SOURCE_KINDS = frozenset({"synthetic", "public", "real"})


class ManifestValidationError(ValueError):
    """Raised when a manifest violates the declared schema or evidence rules."""


@dataclass(frozen=True)
class ManifestRow:
    sample_id: str
    task: str
    instrument: str
    split: str
    source_kind: str
    group_id: str
    audio_path: str
    label: str
    offset_seconds: Optional[float]
    duration_seconds: Optional[float]
    source_url: str
    license: str
    performer_id: str
    instrument_id: str
    notes: str

    def as_csv_dict(self) -> dict[str, object]:
        values = asdict(self)
        values["offset_seconds"] = (
            "" if self.offset_seconds is None else self.offset_seconds
        )
        values["duration_seconds"] = (
            "" if self.duration_seconds is None else self.duration_seconds
        )
        return values


@dataclass(frozen=True)
class ManifestSnapshot:
    """Immutable bytes, digest, and rows captured by one manifest read."""

    path: Path
    raw_bytes: bytes
    sha256: str
    rows: tuple[ManifestRow, ...]


@dataclass(frozen=True)
class AudioSetIdentity:
    """Digest of the unique audio files referenced by selected manifest rows."""

    sha256: str
    file_count: int


def _required(value: str | None, field: str, line_number: int) -> str:
    if value is None:
        raise ManifestValidationError(f"line {line_number}: missing value for {field}")
    if value != value.strip():
        raise ManifestValidationError(
            f"line {line_number}: {field} has leading/trailing whitespace"
        )
    if not value:
        raise ManifestValidationError(f"line {line_number}: {field} must not be empty")
    return value


def _optional_float(value: str | None, field: str, line_number: int) -> Optional[float]:
    if value is None:
        raise ManifestValidationError(f"line {line_number}: missing value for {field}")
    if value != value.strip():
        raise ManifestValidationError(
            f"line {line_number}: {field} has leading/trailing whitespace"
        )
    if not value:
        return None
    try:
        parsed = float(value)
    except ValueError as error:
        raise ManifestValidationError(
            f"line {line_number}: {field} must be a number"
        ) from error
    if not math.isfinite(parsed):
        raise ManifestValidationError(f"line {line_number}: {field} must be finite")
    if field == "offset_seconds" and parsed < 0:
        raise ManifestValidationError(
            f"line {line_number}: offset_seconds must be >= 0"
        )
    if field == "duration_seconds" and parsed <= 0:
        raise ManifestValidationError(
            f"line {line_number}: duration_seconds must be > 0"
        )
    return parsed


def _optional_text(value: str | None, field: str, line_number: int) -> str:
    if value is None:
        raise ManifestValidationError(f"line {line_number}: missing value for {field}")
    if value != value.strip():
        raise ManifestValidationError(
            f"line {line_number}: {field} has leading/trailing whitespace"
        )
    return value


def _validate_piano_label(label: str, line_number: int) -> None:
    try:
        midi = note_name_to_midi(label)
    except (TypeError, ValueError) as error:
        raise ManifestValidationError(
            f"line {line_number}: invalid piano label {label!r}"
        ) from error
    if not 21 <= midi <= 108 or midi_to_note_name(midi) != label:
        raise ManifestValidationError(
            f"line {line_number}: piano label must be canonical A0-C8, got {label!r}"
        )


def _validate_chord_label(label: str, line_number: int) -> None:
    try:
        parse_chord_label(label)
    except (TypeError, ValueError) as error:
        raise ManifestValidationError(
            f"line {line_number}: chord label must be one of the canonical 24 classes, "
            f"got {label!r}"
        ) from error


def _resolve_audio_path(manifest_path: Path, audio_path: str, line_number: int) -> Path:
    candidate = Path(audio_path)
    if candidate.is_absolute():
        raise ManifestValidationError(
            f"line {line_number}: audio_path must be relative to the manifest"
        )
    if candidate.suffix.lower() not in {".wav", ".flac"}:
        raise ManifestValidationError(
            f"line {line_number}: audio_path must reference WAV or FLAC"
        )
    manifest_directory = manifest_path.parent.resolve()
    resolved = (manifest_directory / candidate).resolve()
    if not resolved.is_relative_to(manifest_directory):
        raise ManifestValidationError(
            f"line {line_number}: audio_path escapes the manifest directory"
        )
    if not resolved.is_file():
        raise ManifestValidationError(
            f"line {line_number}: audio does not exist: {audio_path}"
        )
    return resolved


def _parse_row(
    raw: dict[str, str], manifest_path: Path, line_number: int
) -> ManifestRow:
    # csv.DictReader stores surplus columns under a None key even though valid
    # rows use string keys only; keep the public row type strict and cast only
    # for this documented parser sentinel.
    if cast(dict[Any, Any], raw).get(None):
        raise ManifestValidationError(
            f"line {line_number}: extra CSV values are not allowed"
        )
    missing_values = [field for field in MANIFEST_FIELDS if raw.get(field) is None]
    if missing_values:
        raise ManifestValidationError(
            f"line {line_number}: missing CSV values for {missing_values}"
        )
    required = {
        field: _required(raw[field], field, line_number)
        for field in (
            "sample_id",
            "task",
            "instrument",
            "split",
            "source_kind",
            "group_id",
            "audio_path",
            "label",
        )
    }
    task = required["task"]
    instrument = required["instrument"]
    split = required["split"]
    source_kind = required["source_kind"]
    if task not in SUPPORTED_TASKS:
        raise ManifestValidationError(
            f"line {line_number}: task must be one of {sorted(SUPPORTED_TASKS)}"
        )
    if instrument not in SUPPORTED_INSTRUMENTS:
        raise ManifestValidationError(
            f"line {line_number}: instrument must be one of "
            f"{sorted(SUPPORTED_INSTRUMENTS)}"
        )
    if split not in SUPPORTED_SPLITS:
        raise ManifestValidationError(
            f"line {line_number}: split must be one of {sorted(SUPPORTED_SPLITS)}"
        )
    if source_kind not in SUPPORTED_SOURCE_KINDS:
        raise ManifestValidationError(
            f"line {line_number}: source_kind must be one of "
            f"{sorted(SUPPORTED_SOURCE_KINDS)}"
        )

    label = required["label"]
    if task == "single_note" and instrument == "piano":
        _validate_piano_label(label, line_number)
    elif task == "chord":
        _validate_chord_label(label, line_number)
    _resolve_audio_path(manifest_path, required["audio_path"], line_number)

    source_url = _optional_text(raw["source_url"], "source_url", line_number)
    license_name = _optional_text(raw["license"], "license", line_number)
    if source_kind == "public":
        if not source_url:
            raise ManifestValidationError(
                f"line {line_number}: source_url is required for public audio"
            )
        if not license_name:
            raise ManifestValidationError(
                f"line {line_number}: license is required for public audio"
            )

    return ManifestRow(
        sample_id=required["sample_id"],
        task=task,
        instrument=instrument,
        split=split,
        source_kind=source_kind,
        group_id=required["group_id"],
        audio_path=required["audio_path"],
        label=label,
        offset_seconds=_optional_float(
            raw["offset_seconds"], "offset_seconds", line_number
        ),
        duration_seconds=_optional_float(
            raw["duration_seconds"], "duration_seconds", line_number
        ),
        source_url=source_url,
        license=license_name,
        performer_id=_optional_text(raw["performer_id"], "performer_id", line_number),
        instrument_id=_optional_text(
            raw["instrument_id"], "instrument_id", line_number
        ),
        notes=raw["notes"],
    )


def load_manifest_snapshot(path: str | Path) -> ManifestSnapshot:
    """Read once, then decode, hash, and parse the same immutable bytes."""
    manifest_path = Path(path).resolve()
    if not manifest_path.is_file():
        raise ManifestValidationError(f"manifest does not exist: {manifest_path}")

    try:
        raw_bytes = manifest_path.read_bytes()
    except OSError as error:
        raise ManifestValidationError(
            f"cannot read manifest: {manifest_path}: {error}"
        ) from error
    try:
        decoded = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ManifestValidationError("manifest must be UTF-8 CSV") from error

    try:
        reader = csv.DictReader(
            io.StringIO(decoded, newline=""),
            strict=True,
        )
        if reader.fieldnames != list(MANIFEST_FIELDS):
            raise ManifestValidationError(
                f"unsupported manifest schema; expected "
                f"{MANIFEST_SCHEMA_VERSION} fields in this exact order: "
                f"{list(MANIFEST_FIELDS)}"
            )
        rows = [
            _parse_row(raw, manifest_path, line_number)
            for line_number, raw in enumerate(reader, start=2)
        ]
    except csv.Error as error:
        raise ManifestValidationError(f"invalid CSV: {error}") from error

    if not rows:
        raise ManifestValidationError("manifest must contain at least one sample")

    sample_ids: set[str] = set()
    group_splits: dict[str, str] = {}
    for row in rows:
        if row.sample_id in sample_ids:
            raise ManifestValidationError(f"duplicate sample_id: {row.sample_id!r}")
        sample_ids.add(row.sample_id)
        previous_split = group_splits.setdefault(row.group_id, row.split)
        if previous_split != row.split:
            raise ManifestValidationError(
                f"split leak: group_id {row.group_id!r} appears in "
                f"{previous_split!r} and {row.split!r}"
            )
    return ManifestSnapshot(
        path=manifest_path,
        raw_bytes=raw_bytes,
        sha256=hashlib.sha256(raw_bytes).hexdigest(),
        rows=tuple(rows),
    )


def load_manifest(path: str | Path) -> list[ManifestRow]:
    """Load a strict v1 UTF-8 CSV without silently repairing any row."""
    return list(load_manifest_snapshot(path).rows)


def audio_set_identity(
    manifest_path: str | Path,
    rows: list[ManifestRow] | tuple[ManifestRow, ...],
) -> AudioSetIdentity:
    """Bind an evaluation to the exact bytes of its unique source audio files.

    The manifest digest alone only protects labels, paths, clips, and split
    metadata.  This second digest prevents changed local audio from producing a
    new result that still appears to use the same evidence.  Files are hashed
    once in canonical relative-path order even when many clips share a recording.
    """
    root = Path(manifest_path).resolve().parent
    unique_files: dict[str, Path] = {}
    for row in rows:
        resolved = (root / row.audio_path).resolve()
        if not resolved.is_relative_to(root) or not resolved.is_file():
            raise ManifestValidationError(
                f"audio cannot be identified for sample {row.sample_id!r}: "
                f"{row.audio_path}"
            )
        canonical = resolved.relative_to(root).as_posix()
        unique_files[canonical] = resolved

    aggregate = hashlib.sha256()
    for relative_path, resolved in sorted(unique_files.items()):
        file_digest = hashlib.sha256()
        with resolved.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                file_digest.update(block)
        aggregate.update(relative_path.encode("utf-8"))
        aggregate.update(b"\0")
        aggregate.update(str(resolved.stat().st_size).encode("ascii"))
        aggregate.update(b"\0")
        aggregate.update(file_digest.digest())
        aggregate.update(b"\n")
    return AudioSetIdentity(
        sha256=aggregate.hexdigest(),
        file_count=len(unique_files),
    )


def verified_audio_set_identity(
    manifest_path: str | Path,
    rows: list[ManifestRow] | tuple[ManifestRow, ...],
    split: str,
) -> AudioSetIdentity:
    """Verify actual bytes against a companion manifest summary when present."""
    identity = audio_set_identity(manifest_path, rows)
    summary_path = Path(manifest_path).resolve().with_name("manifest_summary.json")
    if not summary_path.is_file():
        return identity
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ManifestValidationError(
            f"cannot read companion audio identity: {summary_path}: {error}"
        ) from error
    audio_sets = summary.get("audio_sets")
    if not isinstance(audio_sets, dict) or not isinstance(audio_sets.get(split), dict):
        raise ManifestValidationError(
            f"companion summary does not declare audio_sets.{split}: {summary_path}"
        )
    declared = audio_sets[split]
    if (
        declared.get("sha256") != identity.sha256
        or declared.get("file_count") != identity.file_count
    ):
        raise ManifestValidationError(
            f"selected audio bytes differ from companion identity for split {split!r}"
        )
    return identity
