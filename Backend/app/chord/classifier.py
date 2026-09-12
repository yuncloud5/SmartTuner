"""Cosine-template baseline for 12 major and 12 minor triads."""

from __future__ import annotations

import numpy as np

from app.chord.models import (
    CHORD_INTERVALS,
    PITCH_CLASS_NAMES,
    ChordCandidate,
    ChordQuality,
    ChordResult,
    format_chord_label,
    rejected_chord_result,
)


class ChordTemplateClassifier:
    """Rank normalized chroma against explainable equal-weight triad templates."""

    def __init__(
        self,
        *,
        minimum_similarity: float = 0.65,
        minimum_margin: float = 0.02,
        minimum_chord_tone_ratio: float = 0.39,
        minimum_confidence: float = 0.55,
        candidate_count: int = 3,
    ) -> None:
        if not 0.0 <= minimum_similarity <= 1.0:
            raise ValueError("minimum_similarity 必须在 [0, 1]")
        if not 0.0 <= minimum_margin <= 1.0:
            raise ValueError("minimum_margin 必须在 [0, 1]")
        if not 0.0 <= minimum_chord_tone_ratio <= 1.0:
            raise ValueError("minimum_chord_tone_ratio 必须在 [0, 1]")
        if not 0.0 <= minimum_confidence <= 1.0:
            raise ValueError("minimum_confidence 必须在 [0, 1]")
        if not 1 <= candidate_count <= 24:
            raise ValueError("candidate_count 必须在 1 到 24 之间")

        self._minimum_similarity = minimum_similarity
        self._minimum_margin = minimum_margin
        self._minimum_chord_tone_ratio = minimum_chord_tone_ratio
        self._minimum_confidence = minimum_confidence
        self._candidate_count = candidate_count
        self._descriptors, self._templates = self._build_templates()

    @staticmethod
    def _build_templates() -> tuple[
        tuple[tuple[str, str, ChordQuality, tuple[int, int, int]], ...],
        np.ndarray,
    ]:
        descriptors: list[tuple[str, str, ChordQuality, tuple[int, int, int]]] = []
        templates: list[np.ndarray] = []
        for root_index, root in enumerate(PITCH_CLASS_NAMES):
            for quality in ChordQuality:
                pitch_classes = tuple(
                    (root_index + interval) % 12
                    for interval in CHORD_INTERVALS[quality]
                )
                template = np.zeros(12, dtype=np.float64)
                template[list(pitch_classes)] = 1.0
                template /= np.linalg.norm(template)
                descriptors.append(
                    (
                        format_chord_label(root, quality),
                        root,
                        quality,
                        pitch_classes,
                    )
                )
                templates.append(template)
        return tuple(descriptors), np.stack(templates)

    def classify(self, chroma: np.ndarray) -> ChordResult:
        """Return a ranked 24-class result or an explicit no-chord rejection."""
        values = np.asarray(chroma, dtype=np.float64)
        if values.shape != (12,):
            raise ValueError(f"chroma 必须是 12 维向量，当前 shape={values.shape}")
        if not np.all(np.isfinite(values)) or np.any(values < 0):
            raise ValueError("chroma 必须是非负有限数值")
        norm = float(np.linalg.norm(values))
        if norm <= np.finfo(np.float64).eps:
            raise ValueError("chroma 不能是全零向量")
        values = values / norm

        similarities = self._templates @ values
        ranking = np.argsort(-similarities, kind="stable")
        candidates: list[ChordCandidate] = []
        raw_chord_tone_ratios: list[float] = []
        total_energy = float(np.sum(values))
        for index in ranking[: self._candidate_count]:
            label, root, quality, pitch_classes = self._descriptors[int(index)]
            chord_tone_ratio = float(np.sum(values[list(pitch_classes)]) / total_energy)
            raw_chord_tone_ratios.append(chord_tone_ratio)
            candidates.append(
                ChordCandidate(
                    label=label,
                    root=root,
                    quality=quality,
                    similarity=round(float(similarities[index]), 6),
                    chord_tone_ratio=round(chord_tone_ratio, 6),
                )
            )

        best = candidates[0]
        best_similarity = float(similarities[ranking[0]])
        best_chord_tone_ratio = raw_chord_tone_ratios[0]
        second_similarity = float(similarities[ranking[1]])
        margin = max(0.0, best_similarity - second_similarity)
        # This is an explainable ranking heuristic, not a calibrated probability.
        margin_factor = min(1.0, margin / 0.10)
        confidence = min(1.0, best_similarity * (0.75 + 0.25 * margin_factor))

        reason = ""
        if best_similarity < self._minimum_similarity:
            reason = "low_similarity"
        elif best_chord_tone_ratio < self._minimum_chord_tone_ratio:
            reason = "low_chord_tone_ratio"
        elif margin < self._minimum_margin:
            reason = "ambiguous"
        elif confidence < self._minimum_confidence:
            reason = "low_confidence"

        confidence = round(confidence, 6)
        margin = round(margin, 6)
        candidate_tuple = tuple(candidates)
        if reason:
            return rejected_chord_result(
                reason,
                confidence=confidence,
                similarity=best.similarity,
                margin=margin,
                chord_tone_ratio=best.chord_tone_ratio,
                candidates=candidate_tuple,
            )
        return ChordResult(
            recognized=True,
            label=best.label,
            root=best.root,
            quality=best.quality,
            confidence=confidence,
            similarity=best.similarity,
            margin=margin,
            chord_tone_ratio=best.chord_tone_ratio,
            candidates=candidate_tuple,
            rejection_reason="",
        )
