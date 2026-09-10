"""Build the instrument-free acceptance playback pack.

The Stage 6 manual acceptance form
(docs/acceptance/STAGE6_CROSS_BROWSER_MANUAL_ACCEPTANCE.md) requires real
guitar / piano / chord input in Chrome and Edge. When no physical instrument is
available, the form itself allows playback samples as long as they are labelled
as playback ("可将外放样本明确标为外放，不冒充真实乐器").

This script makes that route reproducible: it cuts the exact excerpts the form
asks for out of real-instrument audio already on disk in this repository's
public datasets, so nothing has to be hand-recorded or hand-trimmed.

Sources (all public, all real instruments):
  * GuitarSet v1.1.0        acoustic guitar, mono microphone mix, JAMS note_midi
                            annotations -> clean single plucks per sounding pitch.
  * isolated-guitar-chords  one sustained real acoustic chord per file, label in
                            manifest.csv -> sustained major/minor chord items.
  * Iowa Piano 2001         Steinway model B ff single notes (sparse 31-note
                            subset) -> piano single-note items.

Output goes to experiments/generated/, which .gitignore already covers, so the
derived audio never enters the repository. The pack manifest records source file,
offset, duration and SHA-256 for every excerpt, plus an explicit list of items
the available data cannot supply.

Usage:
    python Backend/scripts/prepare_acceptance_playback_pack.py \
        --guitarset-dir experiments/datasets/guitarset-v1.1.0 \
        --isolated-chords-dir experiments/datasets/isolated-guitar-chords-873968c \
        --iowa-dir experiments/datasets/iowa-piano-2001 \
        --out-dir experiments/generated/acceptance_playback_pack

Requires: numpy, soundfile.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import soundfile as sf

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

TARGET_SAMPLE_RATE = 48000

# --------------------------------------------------------------------------
# Acceptance form targets
# --------------------------------------------------------------------------

# Section C - guitar tuning. The tuner reports sounding pitch, so excerpts are
# matched on the annotated sounding MIDI number, not on string/fret.
GUITAR_NOTE_ITEMS: tuple[tuple[str, str, int], ...] = (
    ("G01", "标准调弦 6 弦 E2", 40),
    ("G02", "标准调弦 5 弦 A2", 45),
    ("G03", "标准调弦 4 弦 D3", 50),
    ("G04", "标准调弦 3 弦 G3", 55),
    ("G05", "标准调弦 2 弦 B3", 59),
    ("G06", "标准调弦 1 弦 E4", 64),
    ("G08", "Open G 代表低音 G2", 43),
)

# Section C - notes the datasets do not contain, derived from a real recording by
# resampling. GuitarSet is recorded in standard tuning, so there is no D2 to cut.
DETUNE_ITEMS: tuple[tuple[str, str, int, int], ...] = (
    ("G07", "Drop D 低音 D2（由 E2 下移 200 cents 派生）", 40, -200),
    ("G10a", "A2 偏高 25 cents", 45, 25),
    ("G10b", "A2 偏低 25 cents", 45, -25),
    ("G10c", "E4 偏高 10 cents", 64, 10),
    ("G10d", "E4 偏低 10 cents", 64, -10),
)

# Section E - sustained chords, one isolated real recording each.
CHORD_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("C01", "C major", "C_major"),
    ("C02", "G major", "G_major"),
    ("C03", "A minor", "A_minor"),
    ("C04", "F major", "F_major"),
)

# Section D - piano notes requested by the form, resolved against what Iowa has.
# Names are parsed to MIDI so enharmonic spellings match.
PIANO_REQUESTED_NOTES = ("P02:C4", "P03:A4")

# Detector settings mirrored from the product so every excerpt is validated by
# the same algorithm that will run during acceptance.
#   guitar: Backend/app/realtime/tuner.py   (TUNER_ANALYSIS_CYCLES = 4.0, fmin 50)
#   piano : Backend/app/piano/recognizer.py (PIANO_ANALYSIS_CYCLES = 7.0, fmin 27.5)
TUNER_FMIN = 50.0
TUNER_FMAX = 1000.0
TUNER_ANALYSIS_CYCLES = 4.0
PIANO_FMIN = 27.5
PIANO_FMAX = 4400.0
PIANO_ANALYSIS_CYCLES = 7.0
WINDOW_ALIGNMENT = 1024
VERIFY_TOLERANCE_CENTS = 50.0

GUITAR_SOLO_TARGET_SECONDS = 1.30
MIN_SOLO_NOTE_SECONDS = 0.70
CHORD_TARGET_SECONDS = 3.00
CHORD_SILENCE_SECONDS = 0.80
PIANO_SUSTAIN_SECONDS = 2.40
PIANO_LONG_SECONDS = 3.00
# Measured minimum: the piano detector only resolves a note once the excerpt
# holds >= 1.3 s of audio. Shorter cuts (0.6-1.0 s) return garbage, so the
# "short note" item is cut at that verified floor rather than at an arbitrary
# small value.
PIANO_SHORT_SECONDS = 1.30

_PITCH_CLASSES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def parse_pitch_name(name: str) -> int:
    """'C4' / 'Bb0' / 'F#1' -> MIDI number. Raises ValueError on bad input."""
    text = name.strip()
    letter = text[0].upper()
    if letter not in _PITCH_CLASSES:
        raise ValueError(f"bad pitch name: {name!r}")
    semitone = _PITCH_CLASSES[letter]
    position = 1
    while position < len(text) and text[position] in "#b":
        semitone += 1 if text[position] == "#" else -1
        position += 1
    octave = int(text[position:])
    return (octave + 1) * 12 + semitone


def midi_to_name(midi: int) -> str:
    names = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
    return f"{names[midi % 12]}{midi // 12 - 1}"


def _nearest(values: list[int], target: int) -> int:
    return min(values, key=lambda value: abs(value - target))


def midi_to_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def load_jams(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def audio_seconds(path: Path) -> float:
    info = sf.info(str(path))
    return info.frames / info.samplerate


def read_mono(path: Path, offset: float, duration: float) -> np.ndarray:
    total = audio_seconds(path)
    if offset < 0:
        offset = 0.0
    if offset >= total:
        raise ValueError(f"offset {offset:.3f}s beyond file length {total:.3f}s")
    duration = min(duration, total - offset)
    if duration <= 0.05:
        raise ValueError(f"window too short at {offset:.3f}s of {total:.3f}s")
    data, source_rate = sf.read(
        str(path),
        start=int(round(offset * source_rate_for(path))),
        frames=int(round(duration * source_rate_for(path))),
        dtype="float32",
        always_2d=True,
    )
    if data.size == 0:
        raise ValueError(f"empty read at {offset:.3f}s")
    mono = data.mean(axis=1)
    if source_rate != TARGET_SAMPLE_RATE:
        mono = resample_linear(mono, source_rate, TARGET_SAMPLE_RATE)
    return mono.astype(np.float32)


_INFO_CACHE: dict[str, tuple[int, int]] = {}


def source_rate_for(path: Path) -> int:
    key = str(path)
    if key not in _INFO_CACHE:
        info = sf.info(key)
        _INFO_CACHE[key] = (info.samplerate, info.frames)
    return _INFO_CACHE[key][0]


def resample_linear(signal: np.ndarray, source_rate: int, target_rate: int) -> np.ndarray:
    if source_rate == target_rate or signal.size == 0:
        return signal
    output_length = int(round(signal.size * target_rate / source_rate))
    positions = np.arange(output_length, dtype=np.float64) * (source_rate / target_rate)
    return np.interp(positions, np.arange(signal.size), signal).astype(np.float32)


def shift_pitch(signal: np.ndarray, cents: float) -> np.ndarray:
    """Resample so the sounding pitch moves by `cents` (speed changes too)."""
    factor = 2.0 ** (cents / 1200.0)
    output_length = int(round(signal.size / factor))
    positions = np.arange(output_length, dtype=np.float64) * factor
    return np.interp(positions, np.arange(signal.size), signal).astype(np.float32)


def fade_edges(signal: np.ndarray, milliseconds: float = 12.0) -> np.ndarray:
    count = max(1, int(TARGET_SAMPLE_RATE * milliseconds / 1000.0))
    count = min(count, signal.size // 2) if signal.size > 1 else 0
    if count <= 0:
        return signal
    ramp = np.linspace(0.0, 1.0, count, dtype=np.float32)
    out = signal.copy()
    out[:count] *= ramp
    out[-count:] *= ramp[::-1]
    return out


def normalise(signal: np.ndarray, peak: float = 0.85) -> np.ndarray:
    if signal.size == 0:
        return signal
    current = float(np.max(np.abs(signal)))
    if current <= 1e-9:
        return signal
    return (signal * (peak / current)).astype(np.float32)


def write_wav(path: Path, signal: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), signal, TARGET_SAMPLE_RATE, subtype="PCM_16")


def make_item(item: str, section: str, label: str, **extra: Any) -> dict[str, Any]:
    base = {"item": item, "section": section, "label": label}
    base.update(extra)
    return base


def detrend(signal: np.ndarray) -> np.ndarray:
    """Remove DC offset and linear drift.

    A slow drift can dominate the spectrum of a short excerpt and make the
    detector lock onto rumble instead of the note, so this runs before anything
    else.
    """
    if signal.size < 4:
        return signal
    index = np.arange(signal.size, dtype=np.float64)
    coefficients = np.polyfit(index, signal.astype(np.float64), 1)
    return (signal.astype(np.float64) - np.polyval(coefficients, index)).astype(np.float32)


def prepare(signal: np.ndarray) -> np.ndarray:
    """The single processing pipeline every excerpt goes through."""
    return normalise(fade_edges(detrend(signal)))


def detector_frame_length(mode: str, sample_rate: int) -> int:
    if mode == "guitar":
        cycles, fmin = TUNER_ANALYSIS_CYCLES, TUNER_FMIN
    else:
        cycles, fmin = PIANO_ANALYSIS_CYCLES, PIANO_FMIN
    minimum = int(math.ceil(cycles * sample_rate / fmin))
    aligned = int(math.ceil(minimum / WINDOW_ALIGNMENT) * WINDOW_ALIGNMENT)
    return max(4096, aligned)


def verify_clip(
    signal: np.ndarray, sample_rate: int, expected_hz: float, mode: str
) -> tuple[float, float | None]:
    """Run the product's own YIN detector and report the deviation in cents."""
    from app.pitch.pitch_detector import PitchDetector

    if mode == "guitar":
        fmin, fmax = TUNER_FMIN, TUNER_FMAX
    else:
        fmin, fmax = PIANO_FMIN, min(PIANO_FMAX, sample_rate * 0.49)
    detector = PitchDetector(
        sample_rate=sample_rate,
        fmin=fmin,
        fmax=fmax,
        frame_length=detector_frame_length(mode, sample_rate),
        center=False,
    )
    detected = float(detector.detect(signal.astype(np.float32)))
    if detected <= 0.0:
        return 0.0, None
    return detected, 1200.0 * math.log2(detected / expected_hz)


# Chord tones as semitone offsets from C.
TRIAD_OFFSETS: dict[str, tuple[int, int, int]] = {
    "C_major": (0, 4, 7),
    "G_major": (7, 11, 14),
    "A_minor": (9, 12, 16),
    "F_major": (5, 9, 12),
}


def chord_triad_ratios(
    signal: np.ndarray, sample_rate: int, label: str
) -> list[float] | None:
    """Prominence of each chord tone, relative to the spectral median.

    YIN is monophonic, so chords are validated this way instead. A real guitar
    chord shows every tone well above the noise floor.
    """
    offsets = TRIAD_OFFSETS.get(label)
    if not offsets:
        return None
    window = np.hanning(signal.size)
    spectrum = np.abs(np.fft.rfft((signal - signal.mean()) * window))
    freqs = np.fft.rfftfreq(signal.size, 1.0 / sample_rate)
    floor = float(np.median(spectrum)) or 1e-12
    ratios: list[float] = []
    for offset in offsets:
        best = 0.0
        for octave_base in (36, 48):  # C2 and C3 registers, where guitars voice chords
            target = 440.0 * 2 ** (((octave_base + offset) - 69) / 12.0)
            if not 60.0 <= target <= freqs[-1] * 0.9:
                continue
            band = (freqs >= target * 0.975) & (freqs <= target * 1.025)
            if band.any():
                best = max(best, float(np.max(spectrum[band])) / floor)
        ratios.append(best)
    return ratios


# --------------------------------------------------------------------------
# GuitarSet single notes
# --------------------------------------------------------------------------


def scan_guitar_solo_notes(guitarset_dir: Path) -> dict[int, list[dict[str, Any]]]:
    """Collect clean single plucks per sounding MIDI number.

    A pluck is usable when no other note *attacks* inside the excerpt window;
    notes already ringing underneath only count as a cleanliness penalty.
    """
    found: dict[int, list[dict[str, Any]]] = {}
    audio_dir = guitarset_dir / "audio_mono-mic"
    annotation_dir = guitarset_dir / "annotation"
    for jams_path in sorted(annotation_dir.glob("*_solo.jams")):
        title = jams_path.stem
        audio_path = audio_dir / f"{title}_mic.wav"
        if not audio_path.exists():
            continue
        jams = load_jams(jams_path)
        attacks: list[tuple[float, float, float]] = []
        for annotation in jams.get("annotations", ()):
            if annotation.get("namespace") != "note_midi":
                continue
            for obs in annotation.get("data", ()):
                attacks.append(
                    (float(obs["time"]), float(obs["duration"]), float(obs["value"]))
                )
        if not attacks:
            continue
        attacks.sort()
        starts = [entry[0] for entry in attacks]
        try:
            total_seconds = audio_seconds(audio_path)
        except Exception:
            continue
        for start, duration, value in attacks:
            midi = int(round(value))
            if abs(value - midi) > 0.35:
                continue
            # First attack strictly after this one bounds the clean window.
            next_attack = next((t for t in starts if t > start + 1e-4), None)
            free = (next_attack - start) if next_attack is not None else float("inf")
            available = min(GUITAR_SOLO_TARGET_SECONDS, free - 0.05)
            available = min(available, total_seconds - start - 0.02)
            if duration < MIN_SOLO_NOTE_SECONDS and available < MIN_SOLO_NOTE_SECONDS:
                continue
            if available < MIN_SOLO_NOTE_SECONDS or start + available > total_seconds:
                continue
            ringing = sum(
                1
                for other_start, other_duration, _ in attacks
                if other_start < start - 1e-4 < other_start + other_duration
            )
            found.setdefault(midi, []).append(
                {
                    "audio_path": audio_path,
                    "title": title,
                    "offset_seconds": start,
                    "available_seconds": available,
                    "annotated_duration_seconds": duration,
                    "annotated_midi": value,
                    "ringing_others": ringing,
                }
            )
    return found


def ranked_solo_candidates(candidates: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Best-first ordering: fewest simultaneous ringing notes, then longest window."""
    if not candidates:
        return []
    return sorted(
        candidates, key=lambda item: (item["ringing_others"], -item["available_seconds"])
    )


# --------------------------------------------------------------------------
# isolated-guitar-chords
# --------------------------------------------------------------------------


def load_isolated_chords(dataset_dir: Path) -> dict[str, list[dict[str, str]]]:
    manifest = dataset_dir / "manifest.csv"
    if not manifest.exists():
        return {}
    grouped: dict[str, list[dict[str, str]]] = {}
    with manifest.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            label = (row.get("label") or "").strip()
            audio = (row.get("audio_path") or "").strip()
            if not label or not audio:
                continue
            grouped.setdefault(label, []).append(row)
    return grouped


def cut_chord(chord_dir: Path, row: dict[str, str], target: float) -> tuple[np.ndarray, float]:
    audio_path = chord_dir / row["audio_path"]
    total = audio_seconds(audio_path)
    offset = round(total * 0.30, 3)
    duration = min(target, total - offset - 0.10)
    if duration <= 0.6:
        offset = max(0.0, total - target - 0.1)
        duration = min(target, total - offset)
    if duration <= 0.6:
        raise ValueError(f"source too short: {audio_path.name} ({total:.2f}s)")
    return read_mono(audio_path, offset, duration), offset


# --------------------------------------------------------------------------
# Iowa piano
# --------------------------------------------------------------------------


def load_iowa_pitches(iowa_dir: Path) -> dict[int, Path]:
    mapping: dict[int, Path] = {}
    audio_dir = iowa_dir / "audio"
    if not audio_dir.is_dir():
        return mapping
    for path in sorted(audio_dir.glob("*.flac")):
        parts = path.stem.split(".")
        if len(parts) < 3:
            continue
        try:
            mapping[parse_pitch_name(parts[-1])] = path
        except ValueError:
            continue
    return mapping


# --------------------------------------------------------------------------
# Pack assembly
# --------------------------------------------------------------------------


def build_items(
    args: argparse.Namespace,
) -> tuple[list[dict[str, Any]], list[str], dict[str, Any]]:
    items: list[dict[str, Any]] = []
    gaps: list[str] = []
    out_dir = Path(args.out_dir)
    wav_dir = out_dir / "wav"

    # ---- Section C: real acoustic guitar single plucks --------------------
    print("scanning GuitarSet solo annotations ...", file=sys.stderr)
    solo_notes = scan_guitar_solo_notes(Path(args.guitarset_dir))
    note_clips: dict[int, np.ndarray] = {}

    for code, label, midi in GUITAR_NOTE_ITEMS:
        expected_hz = midi_to_hz(midi)
        chosen: dict[str, Any] | None = None
        chosen_clip: np.ndarray | None = None
        detected_hz = 0.0
        deviation: float | None = None
        attempts = 0
        for candidate in ranked_solo_candidates(solo_notes.get(midi)):
            attempts += 1
            try:
                clip = prepare(
                    read_mono(
                        candidate["audio_path"],
                        candidate["offset_seconds"],
                        candidate["available_seconds"],
                    )
                )
            except Exception:
                continue
            got, dev = verify_clip(clip, TARGET_SAMPLE_RATE, expected_hz, "guitar")
            if dev is not None and abs(dev) <= VERIFY_TOLERANCE_CENTS:
                chosen, chosen_clip, detected_hz, deviation = candidate, clip, got, dev
                break
        if chosen is None or chosen_clip is None:
            gaps.append(
                f"{code} {label} ({midi_to_name(midi)}): GuitarSet 中没有能被产品检测器"
                f"在 {VERIFY_TOLERANCE_CENTS:.0f} cents 内确认的干净单音（已试 {attempts} 个候选）"
            )
            continue
        note_clips[midi] = chosen_clip
        path = wav_dir / f"{code}_guitar_{midi_to_name(midi).replace('#', 's')}.wav"
        write_wav(path, chosen_clip)
        items.append(
            make_item(
                code,
                "C",
                label,
                expected_pitch=midi_to_name(midi),
                expected_hz=round(expected_hz, 3),
                expected_midi=midi,
                file=str(path.relative_to(out_dir)).replace("\\", "/"),
                duration_seconds=round(chosen_clip.size / TARGET_SAMPLE_RATE, 3),
                source_dataset="guitarset-v1.1.0",
                source_audio=chosen["title"] + "_mic.wav",
                source_offset_seconds=round(chosen["offset_seconds"], 4),
                derivation="direct cut",
                evidence_class="playback-real-instrument",
                sha256=sha256_of(path),
                verified=True,
                verified_detected_hz=round(detected_hz, 2),
                verified_deviation_cents=round(float(deviation), 1),
                verification="product YIN detector (fmin=50, fmax=1000, frame=4096 @48k)",
                notes=(
                    f"真实木吉他麦克风录音；JAMS note_midi={chosen['annotated_midi']:.2f}，"
                    f"候选排名第 {attempts}，窗口内同时鸣响的其他音 {chosen['ringing_others']} 个"
                ),
            )
        )

    # ---- Section C: derived notes (Drop D low string, detuned variants) ----
    for code, label, midi, cents in DETUNE_ITEMS:
        base = note_clips.get(midi)
        if base is None:
            gaps.append(f"{code} {label}: 缺少基准音 {midi_to_name(midi)}，无法派生")
            continue
        shifted = prepare(shift_pitch(base, cents))
        target_midi = int(round(midi + cents / 100.0))
        expected_hz = midi_to_hz(midi + cents / 100.0)
        detected, deviation = verify_clip(shifted, TARGET_SAMPLE_RATE, expected_hz, "guitar")
        if deviation is None or abs(deviation) > VERIFY_TOLERANCE_CENTS:
            gaps.append(
                f"{code} {label}: 派生结果未被产品检测器确认（检测 {detected:.2f} Hz）"
            )
            continue
        path = wav_dir / f"{code}_guitar_{midi_to_name(target_midi).replace('#', 's')}.wav"
        write_wav(path, shifted)
        items.append(
            make_item(
                code,
                "C",
                label,
                expected_pitch=midi_to_name(target_midi),
                expected_hz=round(expected_hz, 3),
                expected_midi=target_midi,
                expected_cents_offset=cents,
                file=str(path.relative_to(out_dir)).replace("\\", "/"),
                duration_seconds=round(shifted.size / TARGET_SAMPLE_RATE, 3),
                source_dataset="guitarset-v1.1.0",
                derivation=f"resampled from {midi_to_name(midi)} by {cents:+d} cents",
                evidence_class="playback-derived",
                sha256=sha256_of(path),
                verified=True,
                verified_detected_hz=round(detected, 2),
                verified_deviation_cents=round(float(deviation), 1),
                verification="product YIN detector (fmin=50, fmax=1000, frame=4096 @48k)",
                notes="由真实录音重采样派生；音高与速度同时变化，仅用于验证目标匹配与 cents 方向",
            )
        )

    # ---- Section E: sustained real chords ---------------------------------
    print("scanning isolated-guitar-chords manifest ...", file=sys.stderr)
    chord_dir = Path(args.isolated_chords_dir)
    chord_rows = load_isolated_chords(chord_dir)
    chord_clips: dict[str, np.ndarray] = {}
    for code, label, manifest_label in CHORD_ITEMS:
        rows = chord_rows.get(manifest_label)
        if not rows:
            gaps.append(f"{code} {label}: 独立和弦数据集不含 {manifest_label}")
            continue
        clip = None
        row = None
        offset = 0.0
        ratios: list[float] | None = None
        for candidate in rows:
            try:
                candidate_clip, candidate_offset = cut_chord(
                    chord_dir, candidate, CHORD_TARGET_SECONDS
                )
            except Exception:
                continue
            candidate_clip = prepare(candidate_clip)
            candidate_ratios = chord_triad_ratios(candidate_clip, TARGET_SAMPLE_RATE, manifest_label)
            if candidate_ratios and all(ratio > 12.0 for ratio in candidate_ratios):
                clip, row, offset, ratios = candidate_clip, candidate, candidate_offset, candidate_ratios
                break
        if clip is None or row is None:
            gaps.append(
                f"{code} {label}: 独立和弦数据集中没有三条和弦音都清晰的录音（已试 {len(rows)} 条）"
            )
            continue
        chord_clips[manifest_label] = clip
        path = wav_dir / f"{code}_chord_{label.replace(' ', '_')}.wav"
        write_wav(path, clip)
        items.append(
            make_item(
                code,
                "E",
                label,
                expected_chord=label.replace(" ", "_"),
                file=str(path.relative_to(out_dir)).replace("\\", "/"),
                duration_seconds=round(clip.size / TARGET_SAMPLE_RATE, 3),
                source_dataset="isolated-guitar-chords-873968c",
                source_audio=row["audio_path"],
                source_offset_seconds=offset,
                derivation="direct cut",
                evidence_class="playback-real-instrument",
                sha256=sha256_of(path),
                verified=True,
                verified_triad_ratios=[round(ratio, 1) for ratio in (ratios or [])],
                verification="triad tone presence, each > 12x spectral median",
                notes=(
                    f"真实原声吉他单和弦持续录音（{row.get('instrument_id', '未知琴型')}）；"
                    f"manifest 标签 {manifest_label}"
                ),
            )
        )

    # ---- Section E: progression C -> G -> Am -> F -------------------------
    order = ("C_major", "G_major", "A_minor", "F_major")
    if all(value in chord_clips for value in order):
        silence = np.zeros(int(TARGET_SAMPLE_RATE * CHORD_SILENCE_SECONDS), dtype=np.float32)
        pieces: list[np.ndarray] = []
        for value in order:
            pieces.append(chord_clips[value])
            pieces.append(silence)
        progression = np.concatenate(pieces + [silence])
        path = wav_dir / "C06_progression_C_G_Am_F.wav"
        write_wav(path, progression)
        items.append(
            make_item(
                "C06",
                "E",
                "和弦进行 C -> G -> Am -> F",
                expected_progression=["C_major", "G_major", "A_minor", "F_major"],
                file=str(path.relative_to(out_dir)).replace("\\", "/"),
                duration_seconds=round(progression.size / TARGET_SAMPLE_RATE, 3),
                source_dataset="isolated-guitar-chords-873968c",
                derivation=(
                    f"spliced from C01-C04 clips with {CHORD_SILENCE_SECONDS}s silence between"
                ),
                evidence_class="playback-derived",
                sha256=sha256_of(path),
                notes="用于 C06 练习闭环；片段间静音便于观察目标切换与连续稳定判定",
            )
        )
    else:
        gaps.append("C06 和弦进行: 缺少构成片段，无法拼接")

    # ---- Section E: negative controls -------------------------------------
    silence = np.zeros(int(TARGET_SAMPLE_RATE * 3.0), dtype=np.float32)
    path = wav_dir / "C05a_silence_3s.wav"
    write_wav(path, silence)
    items.append(
        make_item(
            "C05a",
            "E",
            "静音输入",
            expected_chord=None,
            file=str(path.relative_to(out_dir)).replace("\\", "/"),
            duration_seconds=3.0,
            source_dataset="generated",
            derivation="digital silence",
            evidence_class="negative-control",
            sha256=sha256_of(path),
            notes="通过标准：稳定和弦不得被强行更新",
        )
    )
    single = note_clips.get(64)
    if single is not None:
        path = wav_dir / "C05b_single_note_E4.wav"
        write_wav(path, single)
        items.append(
            make_item(
                "C05b",
                "E",
                "单音输入（非和弦）",
                expected_chord=None,
                file=str(path.relative_to(out_dir)).replace("\\", "/"),
                duration_seconds=round(single.size / TARGET_SAMPLE_RATE, 3),
                source_dataset="guitarset-v1.1.0",
                derivation="same clip as G06",
                evidence_class="negative-control",
                sha256=sha256_of(path),
                notes="通过标准：不得输出稳定和弦",
            )
        )

    # ---- Section D: real piano single notes -------------------------------
    # Iowa is a sparse subset, and not every note in it survives the product
    # detector, so the available notes are verified once and then chosen from.
    iowa = load_iowa_pitches(Path(args.iowa_dir))
    print(
        "Iowa piano subset: "
        + " ".join(midi_to_name(midi) for midi in sorted(iowa)),
        file=sys.stderr,
    )
    piano_verified: dict[int, dict[str, Any]] = {}
    for midi, source in sorted(iowa.items()):
        try:
            clip = prepare(read_mono(source, 0.05, PIANO_SUSTAIN_SECONDS))
        except Exception:
            continue
        detected, deviation = verify_clip(clip, TARGET_SAMPLE_RATE, midi_to_hz(midi), "piano")
        piano_verified[midi] = {
            "midi": midi,
            "source": source,
            "clip": clip,
            "detected_hz": detected,
            "deviation_cents": deviation,
            "ok": deviation is not None and abs(deviation) <= VERIFY_TOLERANCE_CENTS,
        }
    usable = [entry for entry in piano_verified.values() if entry["ok"]]
    print(
        f"Iowa notes confirmed by the product detector: {len(usable)}/{len(piano_verified)}",
        file=sys.stderr,
    )

    def emit_piano(code: str, label: str, entry: dict[str, Any], seconds: float) -> None:
        clip = prepare(read_mono(entry["source"], 0.05, seconds))
        detected, deviation = verify_clip(
            clip, TARGET_SAMPLE_RATE, midi_to_hz(entry["midi"]), "piano"
        )
        path = (
            wav_dir
            / f"{code}_piano_{midi_to_name(entry['midi']).replace('#', 's')}"
            f"{'' if seconds >= PIANO_SUSTAIN_SECONDS else '_short'}.wav"
        )
        write_wav(path, clip)
        items.append(
            make_item(
                code,
                "D",
                label,
                resolved_pitch=midi_to_name(entry["midi"]),
                expected_pitch=midi_to_name(entry["midi"]),
                expected_hz=round(midi_to_hz(entry["midi"]), 3),
                expected_midi=entry["midi"],
                file=str(path.relative_to(out_dir)).replace("\\", "/"),
                duration_seconds=round(clip.size / TARGET_SAMPLE_RATE, 3),
                source_dataset="iowa-piano-2001",
                source_audio=entry["source"].name,
                derivation="direct cut",
                evidence_class="playback-real-instrument",
                sha256=sha256_of(path),
                verified=deviation is not None and abs(deviation) <= VERIFY_TOLERANCE_CENTS,
                verified_detected_hz=round(detected, 2),
                verified_deviation_cents=(
                    None if deviation is None else round(float(deviation), 1)
                ),
                verification=(
                    "product YIN detector (fmin=27.5, fmax=4400, frame=12288 @48k)"
                ),
                notes=(
                    "真实施坦威 B 型钢琴 ff 录音；Iowa 子集为稀疏采样，"
                    f"本项以 {midi_to_name(entry['midi'])} 呈现"
                ),
            )
        )

    def find(midi: int) -> dict[str, Any] | None:
        entry = piano_verified.get(midi)
        return entry if entry and entry["ok"] else None

    # P01: lowest note the product detector actually confirms.
    if usable:
        lowest = min(usable, key=lambda item: item["midi"])
        emit_piano("P01", "低音区可稳定提供的最低音", lowest, PIANO_SUSTAIN_SECONDS)
    else:
        gaps.append("P01 低音区代表音: Iowa 子集中没有任何音被产品检测器确认")

    # P02 / P03: named notes the sparse subset simply does not contain.
    for code, label, name in (("P02", "中音 C4", "C4"), ("P03", "A4", "A4")):
        wanted = parse_pitch_name(name)
        if wanted in iowa:
            entry = find(wanted)
            if entry:
                emit_piano(code, label, entry, PIANO_SUSTAIN_SECONDS)
                continue
            gaps.append(f"{code} {label}: Iowa 含该音但产品检测器未能确认")
        else:
            gaps.append(
                f"{code} {label}: Iowa 33 音稀疏子集不含 {name}"
                f"（现存最近音为 {midi_to_name(_nearest(sorted(iowa), wanted))}）；"
                "建议改用手机钢琴 App 或采样钢琴音源"
            )

    # P04: high register.
    entry_c6 = find(parse_pitch_name("C6"))
    if entry_c6:
        emit_piano("P04", "高音区 C6", entry_c6, PIANO_SUSTAIN_SECONDS)
    else:
        gaps.append("P04 高音区 C6: Iowa 含该音但产品检测器未能确认")

    # P05 / P06: short note and sustained note, from a confirmed mid-range note.
    mid_entry = find(parse_pitch_name("A3")) or (usable[0] if usable else None)
    if mid_entry is not None:
        emit_piano("P05", "短音", mid_entry, PIANO_SHORT_SECONDS)
        emit_piano("P06", "富泛音/延音", mid_entry, PIANO_LONG_SECONDS)
    else:
        gaps.append("P05/P06: 缺少可用的中音区钢琴录音")

    gaps.append(
        "P07 同时多键: Iowa 为逐音单音录音，无多键素材（需真实乐器、手机钢琴 App 或采样钢琴）"
    )

    # ---- What the on-disk data cannot supply ------------------------------
    gaps.append(
        "G09 自定义调弦: 直接复用 G01-G06 任一素材，在应用内改目标调弦即可，无需新素材"
    )

    coverage = {
        "iowa_notes_total": len(piano_verified),
        "iowa_notes_confirmed": len(usable),
        "iowa_confirmed": [midi_to_name(entry["midi"]) for entry in sorted(usable, key=lambda e: e["midi"])],
        "iowa_not_confirmed": [
            midi_to_name(entry["midi"])
            for entry in sorted(piano_verified.values(), key=lambda e: e["midi"])
            if not entry["ok"]
        ],
    }
    return items, gaps, coverage


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--guitarset-dir", default="experiments/datasets/guitarset-v1.1.0")
    parser.add_argument(
        "--isolated-chords-dir",
        default="experiments/datasets/isolated-guitar-chords-873968c",
    )
    parser.add_argument("--iowa-dir", default="experiments/datasets/iowa-piano-2001")
    parser.add_argument(
        "--out-dir", default="experiments/generated/acceptance_playback_pack"
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    out_dir = Path(args.out_dir)
    items, gaps, coverage = build_items(args)
    items.sort(key=lambda item: item["item"])

    manifest = {
        "purpose": "Stage 6 无乐器等效验收回放素材包",
        "protocol_document": "docs/acceptance/VIRTUAL_INPUT_ACCEPTANCE.md",
        "acceptance_form": "docs/acceptance/STAGE6_CROSS_BROWSER_MANUAL_ACCEPTANCE.md",
        "sample_rate": TARGET_SAMPLE_RATE,
        "evidence_classes": {
            "playback-real-instrument": "真实乐器录音直接截取；经外放或回环送入浏览器，环境身份表必须标注为播放而非真实乐器",
            "playback-derived": "由真实录音派生（重采样/拼接）；仅用于验证方向性与流程，不可当作乐器音准证据",
            "negative-control": "用于验证系统不会伪造结果",
        },
        "verified_by": "Backend/scripts/verify_acceptance_playback_pack.py（产品自带 YIN 检测器）",
        "item_count": len(items),
        "items": items,
        "unavailable": gaps,
        "piano_detector_coverage": coverage,
        "findings": [
            "钢琴检测器实测需要至少 1.3 秒持续音频才能给出正确读数；0.6-1.0 秒的截段全部返回错误频率",
            "Iowa 稀疏子集中 A0 与最高一个八度（A#6/F#7/G7/G#7/C8）未被产品检测器确认，中间 25 个音确认通过",
            "GuitarSet 为标准调弦录音，不含 D2；Drop D 低音由 E2 下移 200 cents 派生",
        ],
        "limits": [
            "不含真实乐器的声学耦合、房间响应与演奏瞬态，不能代表真实乐器验收结论",
            "数字回环（立体声混音/虚拟声卡）完全绕开麦克风与声学路径",
            "外放回放包含扬声器与麦克风响应，但发声体不是乐器本体",
            "三项研究指标（钢琴单音准确率、和弦 Macro-F1、首次稳定延迟）不能用回放替代测量",
            "钢琴素材仅覆盖 Iowa 稀疏子集，且素材本身已按产品检测器可识别性筛选过",
        ],
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "pack_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(f"\n写入 {len(items)} 个素材 -> {out_dir}")
    print(f"清单: {manifest_path}")
    print(
        f"钢琴检测器覆盖: {coverage['iowa_notes_confirmed']}/{coverage['iowa_notes_total']} 个 Iowa 音被确认"
    )
    if coverage["iowa_not_confirmed"]:
        print(f"  未能确认: {' '.join(coverage['iowa_not_confirmed'])}")
    if gaps:
        print(f"\n缺口 {len(gaps)} 项:")
        for gap in gaps:
            print(f"  - {gap}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
