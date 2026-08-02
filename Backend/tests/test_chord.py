"""Tests for the explainable 24-class major/minor chord baseline."""

from __future__ import annotations

import math

import numpy as np
import pytest

from app.chord.classifier import ChordTemplateClassifier
from app.chord.features import StftChromaExtractor
from app.chord.models import (
    CHORD_LABELS,
    PITCH_CLASS_NAMES,
    ChordQuality,
    format_chord_label,
    parse_chord_label,
)
from app.chord.recognizer import ChordRecognizer


QUALITY_INTERVALS = {
    ChordQuality.MAJOR: (0, 4, 7),
    ChordQuality.MINOR: (0, 3, 7),
}


def _window_size(sample_rate: int) -> int:
    minimum = max(4096, math.ceil(0.256 * sample_rate))
    return math.ceil(minimum / 1024) * 1024


def _synthesize_notes(
    semitone_offsets: tuple[int, ...],
    *,
    sample_rate: int = 16000,
    harmonic_rich: bool = False,
) -> np.ndarray:
    sample_count = _window_size(sample_rate)
    time = np.arange(sample_count, dtype=np.float64) / sample_rate
    attack = np.minimum(1.0, time / 0.01)
    signal = np.zeros(sample_count, dtype=np.float64)
    for offset in semitone_offsets:
        midi = 48 + offset
        frequency = 440.0 * 2.0 ** ((midi - 69) / 12.0)
        signal += np.sin(2.0 * np.pi * frequency * time)
        if harmonic_rich:
            signal += 0.35 * np.sin(2.0 * np.pi * 2.0 * frequency * time)
            signal += 0.15 * np.sin(2.0 * np.pi * 3.0 * frequency * time)
    signal *= attack
    signal *= 0.8 / np.max(np.abs(signal))
    return signal.astype(np.float32)


def _synthesize_chord(
    root_index: int,
    quality: ChordQuality,
    *,
    sample_rate: int = 16000,
    inversion: int = 0,
    harmonic_rich: bool = False,
) -> np.ndarray:
    notes = [root_index + interval for interval in QUALITY_INTERVALS[quality]]
    notes = notes[inversion:] + [note + 12 for note in notes[:inversion]]
    return _synthesize_notes(
        tuple(notes),
        sample_rate=sample_rate,
        harmonic_rich=harmonic_rich,
    )


def test_chord_labels_are_canonical_and_complete() -> None:
    assert len(CHORD_LABELS) == 24
    assert len(set(CHORD_LABELS)) == 24
    assert CHORD_LABELS[:4] == (
        "C_major",
        "C_minor",
        "C#_major",
        "C#_minor",
    )
    assert CHORD_LABELS[-2:] == ("B_major", "B_minor")

    for label in CHORD_LABELS:
        root, quality = parse_chord_label(label)
        assert format_chord_label(root, quality) == label


@pytest.mark.parametrize("label", ["C", "Cm", "Db_major", "H_minor", "C_dominant"])
def test_chord_label_parser_rejects_noncanonical_labels(label: str) -> None:
    with pytest.raises(ValueError, match="和弦标签"):
        parse_chord_label(label)


def test_template_classifier_ranks_root_quality_and_candidates() -> None:
    chroma = np.zeros(12, dtype=np.float64)
    chroma[[0, 4, 7]] = 1.0

    result = ChordTemplateClassifier().classify(chroma)

    assert result.recognized is True
    assert result.label == "C_major"
    assert result.root == "C"
    assert result.quality is ChordQuality.MAJOR
    assert 0.0 <= result.confidence <= 1.0
    assert len(result.candidates) == 3
    assert result.candidates[0].label == "C_major"
    assert result.candidates[0].similarity >= result.candidates[1].similarity


def test_template_classifier_rejects_uniform_ambiguous_chroma() -> None:
    result = ChordTemplateClassifier().classify(np.ones(12, dtype=np.float64))

    assert result.recognized is False
    assert result.label is None
    assert result.rejection_reason in {"low_similarity", "ambiguous"}


def test_template_classifier_default_low_confidence_gate_is_reachable() -> None:
    # This deterministic chroma clears similarity, chord-tone-ratio, and margin
    # gates, so the default confidence threshold must make the final decision.
    chroma = np.array(
        [
            0.1851559198881153,
            0.003708083241101897,
            0.12136858768353202,
            0.009431570813158858,
            0.06685097161817025,
            0.07106397405090417,
            0.03748596791202869,
            0.11249189905587964,
            0.14394031520865105,
            0.005810049883591709,
            0.08995449427566336,
            0.15273816636920315,
        ],
        dtype=np.float64,
    )

    result = ChordTemplateClassifier().classify(chroma)

    assert result.similarity >= 0.65
    assert result.chord_tone_ratio >= 0.39
    assert result.margin >= 0.02
    assert result.confidence < 0.55
    assert result.recognized is False
    assert result.rejection_reason == "low_confidence"


@pytest.mark.parametrize(
    ("sample_rate", "expected_window", "expected_n_fft"),
    [
        (16000, 4096, 2048),
        (44100, 12288, 4096),
        (48000, 12288, 4096),
        (96000, 24576, 8192),
    ],
)
def test_stft_chroma_window_tracks_actual_sample_rate(
    sample_rate: int,
    expected_window: int,
    expected_n_fft: int,
) -> None:
    extractor = StftChromaExtractor(sample_rate=sample_rate)
    audio = _synthesize_chord(0, ChordQuality.MAJOR, sample_rate=sample_rate)

    features = extractor.extract(audio)

    assert extractor.analysis_window_size == expected_window
    assert features.n_fft == expected_n_fft
    assert features.hop_length == expected_n_fft // 4
    assert features.chroma.shape == (12,)
    assert np.linalg.norm(features.chroma) == pytest.approx(1.0)
    assert np.all(np.isfinite(features.chroma))


@pytest.mark.parametrize("sample_rate", [16000, 48000])
def test_recognizer_classifies_all_24_synthetic_triads(sample_rate: int) -> None:
    recognizer = ChordRecognizer(sample_rate=sample_rate)

    for root_index, root in enumerate(PITCH_CLASS_NAMES):
        for quality in ChordQuality:
            result = recognizer.process(
                _synthesize_chord(root_index, quality, sample_rate=sample_rate)
            )
            assert result.recognized is True, (
                sample_rate,
                root,
                quality,
                result,
            )
            assert result.label == format_chord_label(root, quality)
            assert result.candidates[0].label == result.label


@pytest.mark.parametrize("sample_rate", [44100, 96000])
@pytest.mark.parametrize(
    ("root_index", "quality"),
    [(0, ChordQuality.MAJOR), (6, ChordQuality.MINOR), (9, ChordQuality.MAJOR)],
)
def test_recognizer_keeps_representative_chords_at_high_sample_rates(
    sample_rate: int,
    root_index: int,
    quality: ChordQuality,
) -> None:
    result = ChordRecognizer(sample_rate=sample_rate).process(
        _synthesize_chord(root_index, quality, sample_rate=sample_rate)
    )

    assert result.label == format_chord_label(PITCH_CLASS_NAMES[root_index], quality)


@pytest.mark.parametrize("quality", list(ChordQuality))
@pytest.mark.parametrize("inversion", [0, 1, 2])
def test_recognizer_maps_inversions_to_one_root_quality(
    quality: ChordQuality,
    inversion: int,
) -> None:
    result = ChordRecognizer(sample_rate=48000).process(
        _synthesize_chord(
            5,
            quality,
            sample_rate=48000,
            inversion=inversion,
            harmonic_rich=True,
        )
    )

    assert result.label == format_chord_label("F", quality)


def test_recognizer_rejects_silence_noise_and_non_triad_inputs() -> None:
    recognizer = ChordRecognizer(sample_rate=48000)
    sample_count = recognizer.analysis_window_size

    silence = recognizer.process(np.zeros(sample_count, dtype=np.float32))
    noise = recognizer.process(
        np.random.default_rng(7).normal(0.0, 0.1, sample_count).astype(np.float32)
    )
    single = recognizer.process(_synthesize_notes((0,), sample_rate=48000))
    augmented = recognizer.process(_synthesize_notes((0, 4, 8), sample_rate=48000))
    dominant_seventh = recognizer.process(
        _synthesize_notes((0, 4, 7, 10), sample_rate=48000)
    )

    assert silence.rejection_reason == "silence"
    assert noise.rejection_reason == "low_similarity"
    assert single.recognized is False
    assert augmented.rejection_reason == "ambiguous"
    assert dominant_seventh.rejection_reason == "low_chord_tone_ratio"
    assert all(result.label is None for result in (silence, noise, single, augmented, dominant_seventh))


def test_recognizer_reports_insufficient_audio_without_padding() -> None:
    recognizer = ChordRecognizer(sample_rate=48000)

    result = recognizer.process(np.ones(4096, dtype=np.float32))

    assert result.recognized is False
    assert result.rejection_reason == "insufficient_audio"
    assert result.candidates == ()


@pytest.mark.parametrize("sample_rate", [7999, 192001])
def test_recognizer_rejects_unsupported_sample_rates(sample_rate: int) -> None:
    with pytest.raises(ValueError, match="sample_rate"):
        ChordRecognizer(sample_rate=sample_rate)


def test_recognizer_rejects_multichannel_input() -> None:
    recognizer = ChordRecognizer()
    audio = np.zeros((recognizer.analysis_window_size, 2), dtype=np.float32)

    with pytest.raises(ValueError, match="单声道"):
        recognizer.process(audio)
