"""Canonical chord labels and transport-neutral result models."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


PITCH_CLASS_NAMES = (
    "C",
    "C#",
    "D",
    "D#",
    "E",
    "F",
    "F#",
    "G",
    "G#",
    "A",
    "A#",
    "B",
)


class ChordQuality(str, Enum):
    """The two triad qualities supported by the baseline classifier."""

    MAJOR = "major"
    MINOR = "minor"


CHORD_INTERVALS: dict[ChordQuality, tuple[int, int, int]] = {
    ChordQuality.MAJOR: (0, 4, 7),
    ChordQuality.MINOR: (0, 3, 7),
}


def format_chord_label(root: str, quality: ChordQuality) -> str:
    """Return the stable manifest/API label for a root and quality."""
    if root not in PITCH_CLASS_NAMES or not isinstance(quality, ChordQuality):
        raise ValueError(f"和弦标签组成无效: root={root!r}, quality={quality!r}")
    return f"{root}_{quality.value}"


CHORD_LABELS = tuple(
    format_chord_label(root, quality)
    for root in PITCH_CLASS_NAMES
    for quality in ChordQuality
)


def parse_chord_label(label: str) -> tuple[str, ChordQuality]:
    """Parse one canonical label without accepting enharmonic aliases."""
    if not isinstance(label, str):
        raise TypeError(f"和弦标签必须为字符串，当前类型: {type(label).__name__}")
    root, separator, quality_text = label.partition("_")
    try:
        quality = ChordQuality(quality_text)
    except ValueError as exc:
        raise ValueError(f"和弦标签不是规范 24 类之一: {label!r}") from exc
    if not separator or root not in PITCH_CLASS_NAMES or format_chord_label(root, quality) != label:
        raise ValueError(f"和弦标签不是规范 24 类之一: {label!r}")
    return root, quality


@dataclass(frozen=True)
class ChordCandidate:
    """One ranked template candidate for explainable API output."""

    label: str
    root: str
    quality: ChordQuality
    similarity: float
    chord_tone_ratio: float


@dataclass(frozen=True)
class ChordResult:
    """One independent analysis window, recognized or explicitly rejected."""

    recognized: bool
    label: str | None
    root: str | None
    quality: ChordQuality | None
    confidence: float
    similarity: float
    margin: float
    chord_tone_ratio: float
    candidates: tuple[ChordCandidate, ...]
    rejection_reason: str


def rejected_chord_result(
    reason: str,
    *,
    confidence: float = 0.0,
    similarity: float = 0.0,
    margin: float = 0.0,
    chord_tone_ratio: float = 0.0,
    candidates: tuple[ChordCandidate, ...] = (),
) -> ChordResult:
    """Build a no-chord result while preserving useful diagnostic scores."""
    return ChordResult(
        recognized=False,
        label=None,
        root=None,
        quality=None,
        confidence=confidence,
        similarity=similarity,
        margin=margin,
        chord_tone_ratio=chord_tone_ratio,
        candidates=candidates,
        rejection_reason=reason,
    )
