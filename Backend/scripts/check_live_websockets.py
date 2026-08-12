"""Probe a running SmartTuner server through its real HTTP and WebSocket ports.

This diagnostic sends deterministic synthetic PCM over TCP.  It proves that the
currently running ASGI process can execute the network protocol and product
recognizers (L3 evidence).  It does not exercise a browser, microphone, audio
device, real guitar, or real piano, so its output is never L4 device evidence.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
from dataclasses import dataclass
from time import perf_counter
from urllib.parse import urlencode
from urllib.request import urlopen

import numpy as np
from websockets.asyncio.client import connect


ANALYSIS_WINDOW_SIZE = 4096
ANALYSIS_HOP_SIZE = 1024
BROWSER_FRAME_SIZE = 2048
DEFAULT_SAMPLE_RATE = 16000
DEFAULT_TIMEOUT_SECONDS = 5.0
DEFAULT_FRAME_COUNT = 10
MAX_INPUT_PITCH_ERROR_CENTS = 15.0
MAX_CENTS_COHERENCE_ERROR = 0.25
MAX_TARGET_FREQUENCY_ERROR_HZ = 0.05
STABILIZER_MIN_SAMPLES = 3
STABILIZER_MAX_SAMPLES = 5
ENTER_IN_TUNE_CENTS = 4.0


class LiveSmokeError(RuntimeError):
    """Raised when the running service violates the expected smoke contract."""

    def __init__(self, message: str, *, probe: str | None = None) -> None:
        super().__init__(message)
        self.probe = probe


@dataclass(frozen=True)
class ProbeExpectation:
    """Expected stable fields for one synthetic network probe."""

    name: str
    path: str
    frequency: float
    note: str
    midi_note: int
    target_frequency: float
    target_note: str | None = None
    target_notes: tuple[str, ...] | None = None
    string_index: int | None = None
    minimum_analysis_seconds: float = 0.0


@dataclass(frozen=True)
class ChordProbeExpectation:
    """Expected stable fields for one synthetic triad probe."""

    name: str
    label: str
    root: str
    quality: str
    frequencies: tuple[float, float, float]
    minimum_analysis_seconds: float = 0.256


def synthesize_tone(
    frequency: float,
    *,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    frame_size: int = BROWSER_FRAME_SIZE,
    frame_count: int = DEFAULT_FRAME_COUNT,
) -> np.ndarray:
    """Create continuous mono float32 PCM split exactly like the browser path."""
    if frequency <= 0:
        raise ValueError("frequency must be positive")
    if sample_rate <= 0 or frame_size <= 0 or frame_count <= 0:
        raise ValueError("sample_rate, frame_size, and frame_count must be positive")

    sample_count = frame_size * frame_count
    time = np.arange(sample_count, dtype=np.float64) / sample_rate
    audio = 0.65 * np.sin(2 * np.pi * frequency * time)

    # A short fade avoids a synthetic discontinuity at connection start while
    # preserving enough steady signal for the 4096-sample analysis window.
    fade_count = min(int(sample_rate * 0.01), sample_count // 2)
    if fade_count:
        audio[:fade_count] *= np.linspace(0.0, 1.0, fade_count, dtype=np.float64)
    return np.ascontiguousarray(audio, dtype="<f4")


def synthesize_chord(
    frequencies: tuple[float, float, float],
    *,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    frame_size: int = BROWSER_FRAME_SIZE,
    frame_count: int = DEFAULT_FRAME_COUNT,
) -> np.ndarray:
    """Create an equal-amplitude triad in the browser's binary PCM format."""
    if len(frequencies) != 3 or any(frequency <= 0 for frequency in frequencies):
        raise ValueError("frequencies must contain three positive values")
    if sample_rate <= 0 or frame_size <= 0 or frame_count <= 0:
        raise ValueError("sample_rate, frame_size, and frame_count must be positive")
    sample_count = frame_size * frame_count
    time = np.arange(sample_count, dtype=np.float64) / sample_rate
    audio = sum(
        np.sin(2 * np.pi * frequency * time) for frequency in frequencies
    )
    peak = float(np.max(np.abs(audio)))
    audio *= 0.65 / peak
    fade_count = min(int(sample_rate * 0.01), sample_count // 2)
    if fade_count:
        audio[:fade_count] *= np.linspace(0.0, 1.0, fade_count, dtype=np.float64)
    return np.ascontiguousarray(audio, dtype="<f4")


def validate_stable_response(
    payload: dict[str, object],
    expectation: ProbeExpectation,
) -> None:
    """Validate the product-level fields required by a successful live probe."""
    if payload.get("silence") is not False:
        raise LiveSmokeError(f"{expectation.name}: expected silence=false, got {payload!r}")
    signal_state = _require_string(payload, "signal_state", expectation.name)
    if signal_state != "stable":
        raise LiveSmokeError(f"{expectation.name}: expected a stable result, got {payload!r}")
    note = _require_string(payload, "note", expectation.name)
    if note != expectation.note:
        raise LiveSmokeError(
            f"{expectation.name}: expected note {expectation.note}, got {note!r}"
        )
    midi_note = _require_int(payload, "midi_note", expectation.name)
    if midi_note != expectation.midi_note:
        raise LiveSmokeError(
            f"{expectation.name}: expected MIDI {expectation.midi_note}, "
            f"got {midi_note!r}"
        )
    sample_count = _require_int(payload, "sample_count", expectation.name)
    if not STABILIZER_MIN_SAMPLES <= sample_count <= STABILIZER_MAX_SAMPLES:
        raise LiveSmokeError(
            f"{expectation.name}: expected sample_count in "
            f"[{STABILIZER_MIN_SAMPLES}, {STABILIZER_MAX_SAMPLES}], got {sample_count}"
        )

    stability = _require_finite_number(payload, "stability", expectation.name)
    if not 0.0 <= stability <= 1.0:
        raise LiveSmokeError(
            f"{expectation.name}: expected stability in [0, 1], got {stability}"
        )
    analysis_time_ms = _require_non_negative_number(
        payload,
        "analysis_time_ms",
        expectation.name,
    )

    frequency = _require_positive_number(payload, "frequency", expectation.name)
    input_pitch_error = 1200.0 * math.log2(frequency / expectation.frequency)
    if abs(input_pitch_error) > MAX_INPUT_PITCH_ERROR_CENTS:
        raise LiveSmokeError(
            f"{expectation.name}: detected frequency {frequency:.6f} Hz is "
            f"{input_pitch_error:.2f} cents from input {expectation.frequency:.6f} Hz"
        )

    target_frequency = _require_positive_number(
        payload,
        "target_frequency",
        expectation.name,
    )
    if (
        abs(target_frequency - expectation.target_frequency)
        > MAX_TARGET_FREQUENCY_ERROR_HZ
    ):
        raise LiveSmokeError(
            f"{expectation.name}: expected target frequency "
            f"{expectation.target_frequency:.6f} Hz, got {target_frequency:.6f} Hz"
        )

    cents_error = _require_finite_number(payload, "cents_error", expectation.name)
    calculated_cents = 1200.0 * math.log2(frequency / target_frequency)
    if abs(cents_error - calculated_cents) > MAX_CENTS_COHERENCE_ERROR:
        raise LiveSmokeError(
            f"{expectation.name}: cents_error {cents_error:.4f} is inconsistent "
            f"with frequency/target_frequency ({calculated_cents:.4f})"
        )

    if expectation.target_note is None:
        return

    target_note = _require_string(payload, "target_note", expectation.name)
    if target_note != expectation.target_note:
        raise LiveSmokeError(
            f"{expectation.name}: expected target {expectation.target_note}, "
            f"got {target_note!r}"
        )
    status = _require_string(payload, "status", expectation.name)
    if status not in {"in_tune", "sharp", "flat"}:
        raise LiveSmokeError(f"{expectation.name}: invalid tuning status {status!r}")
    # Every probe opens a fresh WebSocket, so its first stable result uses the
    # stabilizer's entry threshold rather than the later hysteresis exit threshold.
    if abs(cents_error) <= ENTER_IN_TUNE_CENTS:
        expected_status = "in_tune"
    else:
        expected_status = "sharp" if cents_error > 0 else "flat"
    if status != expected_status:
        raise LiveSmokeError(
            f"{expectation.name}: cents_error {cents_error:.4f} requires status "
            f"{expected_status!r}, got {status!r}"
        )
    string_index = _require_int(payload, "string_index", expectation.name)
    if expectation.string_index is not None and string_index != expectation.string_index:
        raise LiveSmokeError(
            f"{expectation.name}: expected string_index {expectation.string_index}, "
            f"got {string_index}"
        )


def validate_chord_response(
    payload: dict[str, object],
    expectation: ChordProbeExpectation,
) -> None:
    """Validate one Stage 3 stable chord and its ranked explanation."""
    if payload.get("recognized") is not True or payload.get("silence") is not False:
        raise LiveSmokeError(
            f"{expectation.name}: expected recognized=true and silence=false"
        )
    for field, expected in (
        ("label", expectation.label),
        ("root", expectation.root),
        ("quality", expectation.quality),
    ):
        actual = _require_string(payload, field, expectation.name)
        if actual != expected:
            raise LiveSmokeError(
                f"{expectation.name}: expected {field}={expected!r}, got {actual!r}"
            )
    if payload.get("rejection_reason") != "":
        raise LiveSmokeError(
            f"{expectation.name}: recognized result must have empty rejection_reason"
        )
    signal_state = _require_string(payload, "signal_state", expectation.name)
    if signal_state != "stable":
        raise LiveSmokeError(
            f"{expectation.name}: expected signal_state='stable', got {signal_state!r}"
        )
    stability = _require_finite_number(payload, "stability", expectation.name)
    if not 0.0 <= stability <= 1.0:
        raise LiveSmokeError(
            f"{expectation.name}: stability must be in [0, 1], got {stability}"
        )
    sample_count = _require_int(payload, "sample_count", expectation.name)
    if not STABILIZER_MIN_SAMPLES <= sample_count <= STABILIZER_MAX_SAMPLES:
        raise LiveSmokeError(
            f"{expectation.name}: sample_count must be in "
            f"[{STABILIZER_MIN_SAMPLES}, {STABILIZER_MAX_SAMPLES}], got {sample_count}"
        )
    if payload.get("clear_display") is not False:
        raise LiveSmokeError(
            f"{expectation.name}: stable result must set clear_display=false"
        )

    thresholds = {
        "confidence": 0.55,
        "similarity": 0.65,
        "margin": 0.02,
        "chord_tone_ratio": 0.39,
    }
    for field, minimum in thresholds.items():
        number = _require_finite_number(payload, field, expectation.name)
        if not minimum <= number <= 1.0:
            raise LiveSmokeError(
                f"{expectation.name}: {field} must be in [{minimum}, 1], got {number}"
            )

    candidates = payload.get("candidates")
    if type(candidates) is not list or len(candidates) != 3:
        raise LiveSmokeError(
            f"{expectation.name}: candidates must be a three-item JSON array"
        )
    previous_similarity = math.inf
    for position, candidate in enumerate(candidates):
        if not isinstance(candidate, dict):
            raise LiveSmokeError(
                f"{expectation.name}: candidate {position} must be a JSON object"
            )
        similarity = _require_finite_number(
            candidate,
            "similarity",
            expectation.name,
        )
        _require_finite_number(
            candidate,
            "chord_tone_ratio",
            expectation.name,
        )
        _require_string(candidate, "label", expectation.name)
        _require_string(candidate, "root", expectation.name)
        _require_string(candidate, "quality", expectation.name)
        if similarity > previous_similarity:
            raise LiveSmokeError(
                f"{expectation.name}: candidates are not sorted by similarity"
            )
        previous_similarity = similarity
    if candidates[0].get("label") != expectation.label:
        raise LiveSmokeError(
            f"{expectation.name}: first candidate must be {expectation.label}"
        )

    window_size = _require_int(payload, "analysis_window_size", expectation.name)
    if window_size <= 0:
        raise LiveSmokeError(
            f"{expectation.name}: analysis_window_size must be positive"
        )
    analysis_time = _require_finite_number(
        payload,
        "analysis_time_ms",
        expectation.name,
    )
    if analysis_time < 0:
        raise LiveSmokeError(
            f"{expectation.name}: analysis_time_ms must be non-negative"
        )


def _require_string(payload: dict[str, object], field: str, context: str) -> str:
    value = payload.get(field)
    if type(value) is not str or not value:
        raise LiveSmokeError(f"{context}: {field} must be a non-empty JSON string")
    return value


def _require_int(payload: dict[str, object], field: str, context: str) -> int:
    value = payload.get(field)
    if type(value) is not int:
        raise LiveSmokeError(f"{context}: {field} must be a JSON integer")
    return value


def _require_finite_number(
    payload: dict[str, object],
    field: str,
    context: str,
) -> float:
    value = payload.get(field)
    if type(value) not in {int, float}:
        raise LiveSmokeError(f"{context}: {field} must be a JSON number")
    number = float(value)
    if not math.isfinite(number):
        raise LiveSmokeError(f"{context}: {field} must be finite")
    return number


def _require_positive_number(
    payload: dict[str, object],
    field: str,
    context: str,
) -> float:
    number = _require_finite_number(payload, field, context)
    if number <= 0:
        raise LiveSmokeError(f"{context}: {field} must be positive")
    return number


def _require_non_negative_number(
    payload: dict[str, object],
    field: str,
    context: str,
) -> float:
    number = _require_finite_number(payload, field, context)
    if number < 0:
        raise LiveSmokeError(f"{context}: {field} must be non-negative")
    return number


def validate_health_response(payload: object) -> dict[str, object]:
    """Require the complete typed health contract without pinning its version value."""
    if not isinstance(payload, dict):
        raise LiveSmokeError(f"health: expected a JSON object, got {payload!r}")
    status = payload.get("status")
    version = payload.get("version")
    if type(status) is not str or status != "ok":
        raise LiveSmokeError(f"health: expected string status='ok', got {status!r}")
    if type(version) is not str or not version.strip():
        raise LiveSmokeError(f"health: expected a non-empty string version, got {version!r}")
    return payload


def check_health(host: str, port: int, timeout: float) -> dict[str, object]:
    """Read the health endpoint from the same running process used by WS probes."""
    url = f"http://{host}:{port}/api/tuning/health"
    with urlopen(url, timeout=timeout) as response:  # noqa: S310 - explicit local diagnostic URL
        payload = json.load(response)
    return validate_health_response(payload)


def _probe_url(host: str, port: int, expectation: ProbeExpectation, sample_rate: int) -> str:
    query: dict[str, str] = {"sample_rate": str(sample_rate)}
    if expectation.target_notes is not None:
        query["target_notes"] = json.dumps(
            expectation.target_notes,
            ensure_ascii=False,
            separators=(",", ":"),
        )
    return f"ws://{host}:{port}{expectation.path}?{urlencode(query)}"


def minimum_analysis_samples(
    expectation: ProbeExpectation,
    sample_rate: int,
) -> int:
    """Return how much PCM must arrive before this endpoint can answer.

    Each probe declares a time-domain warm-up because product analysis windows
    can scale with the browser's actual sample rate.
    Waiting before ``recv`` is essential: otherwise the client deadlocks after
    4096 samples while a 48 kHz piano server is still collecting 12288 samples.
    """
    return max(
        ANALYSIS_WINDOW_SIZE,
        math.ceil(expectation.minimum_analysis_seconds * sample_rate),
    )


async def probe_websocket(
    host: str,
    port: int,
    expectation: ProbeExpectation,
    *,
    sample_rate: int,
    timeout: float,
) -> tuple[dict[str, object], dict[str, object]]:
    """Send browser-sized PCM frames until the running endpoint reports stable."""
    warmup_samples = minimum_analysis_samples(expectation, sample_rate)
    required_frames = math.ceil(
        (
            warmup_samples
            + BROWSER_FRAME_SIZE * (STABILIZER_MIN_SAMPLES - 1)
        )
        / BROWSER_FRAME_SIZE
    )
    audio = synthesize_tone(
        expectation.frequency,
        sample_rate=sample_rate,
        frame_count=max(DEFAULT_FRAME_COUNT, required_frames),
    )
    url = _probe_url(host, port, expectation, sample_rate)
    responses: list[dict[str, object]] = []
    backend_analysis_times_ms: list[float] = []
    send_start_to_response_times_ms: list[float] = []
    pcm_frames_sent = 0
    pcm_samples_sent = 0
    pcm_bytes_sent = 0
    connection_started = perf_counter()

    try:
        async with connect(url, open_timeout=timeout, close_timeout=timeout) as socket:
            connected_at = perf_counter()
            for start in range(0, audio.size, BROWSER_FRAME_SIZE):
                frame = audio[start : start + BROWSER_FRAME_SIZE]
                frame_bytes = frame.tobytes(order="C")
                send_started = perf_counter()
                await socket.send(frame_bytes)
                pcm_frames_sent += 1
                pcm_samples_sent += frame.size
                pcm_bytes_sent += len(frame_bytes)
                if pcm_samples_sent < warmup_samples:
                    continue

                raw = await asyncio.wait_for(socket.recv(), timeout=timeout)
                received_at = perf_counter()
                if not isinstance(raw, str):
                    raise LiveSmokeError(
                        f"{expectation.name}: expected JSON text response, got binary data"
                    )
                payload = json.loads(raw)
                if not isinstance(payload, dict):
                    raise LiveSmokeError(
                        f"{expectation.name}: expected a JSON object, got {payload!r}"
                    )
                if "error" in payload:
                    raise LiveSmokeError(
                        f"{expectation.name}: server error: {payload['error']}"
                    )
                responses.append(payload)
                backend_analysis_times_ms.append(
                    _require_non_negative_number(
                        payload,
                        "analysis_time_ms",
                        expectation.name,
                    )
                )
                send_start_to_response_times_ms.append(
                    (received_at - send_started) * 1000.0
                )
                if (
                    payload.get("silence") is False
                    and payload.get("signal_state") == "stable"
                ):
                    validate_stable_response(payload, expectation)
                    telemetry = {
                        "connection_count": 1,
                        "connection_open_ms": (connected_at - connection_started)
                        * 1000.0,
                        "connected_to_stable_ms": (received_at - connected_at)
                        * 1000.0,
                        "connection_to_stable_ms": (
                            received_at - connection_started
                        )
                        * 1000.0,
                        "pcm_frame_count_sent": pcm_frames_sent,
                        "pcm_sample_count_sent": pcm_samples_sent,
                        "pcm_byte_count_sent": pcm_bytes_sent,
                        "pcm_duration_sent_ms": pcm_samples_sent
                        / sample_rate
                        * 1000.0,
                        "analysis_response_count_received": len(responses),
                        "analysis_window_count_scheduled": len(responses),
                        "backend_analysis_time_ms": backend_analysis_times_ms,
                        "client_send_start_to_response_ms": (
                            send_start_to_response_times_ms
                        ),
                    }
                    return payload, telemetry
    except LiveSmokeError as error:
        error.probe = expectation.name
        raise
    except Exception as error:
        raise LiveSmokeError(
            f"{expectation.name}: {type(error).__name__}: {error}",
            probe=expectation.name,
        ) from error

    raise LiveSmokeError(
        f"{expectation.name}: no stable response after {len(responses)} analyses; "
        f"last={responses[-1] if responses else None!r}",
        probe=expectation.name,
    )


async def probe_chord_websocket(
    host: str,
    port: int,
    expectation: ChordProbeExpectation,
    *,
    sample_rate: int,
    timeout: float,
) -> tuple[dict[str, object], dict[str, object]]:
    """Send one triad until the running endpoint reports a stable chord."""
    warmup_samples = max(
        ANALYSIS_WINDOW_SIZE,
        math.ceil(expectation.minimum_analysis_seconds * sample_rate),
    )
    required_frames = math.ceil(
        (
            warmup_samples
            + BROWSER_FRAME_SIZE * (STABILIZER_MIN_SAMPLES - 1)
        )
        / BROWSER_FRAME_SIZE
    )
    audio = synthesize_chord(
        expectation.frequencies,
        sample_rate=sample_rate,
        frame_count=max(DEFAULT_FRAME_COUNT, required_frames),
    )
    url = f"ws://{host}:{port}/ws/chord?{urlencode({'sample_rate': sample_rate})}"
    responses: list[dict[str, object]] = []
    backend_analysis_times_ms: list[float] = []
    send_start_to_response_times_ms: list[float] = []
    pcm_frames_sent = 0
    pcm_samples_sent = 0
    pcm_bytes_sent = 0
    connection_started = perf_counter()
    try:
        async with connect(url, open_timeout=timeout, close_timeout=timeout) as socket:
            connected_at = perf_counter()
            for start in range(0, audio.size, BROWSER_FRAME_SIZE):
                frame = audio[start : start + BROWSER_FRAME_SIZE]
                frame_bytes = frame.tobytes(order="C")
                send_started = perf_counter()
                await socket.send(frame_bytes)
                pcm_frames_sent += 1
                pcm_samples_sent += frame.size
                pcm_bytes_sent += len(frame_bytes)
                if pcm_samples_sent < warmup_samples:
                    continue

                # The chord endpoint processes every crossed 1024-sample hop,
                # so a browser-sized 2048-sample message can schedule two
                # response windows. Drain all scheduled responses before the
                # next send so response/window counts stay auditable.
                expected_total_responses = (
                    1
                    + (pcm_samples_sent - warmup_samples) // ANALYSIS_HOP_SIZE
                )
                expected_new_responses = expected_total_responses - len(responses)
                stable_payload: dict[str, object] | None = None
                stable_received_at: float | None = None
                for _ in range(expected_new_responses):
                    raw = await asyncio.wait_for(socket.recv(), timeout=timeout)
                    received_at = perf_counter()
                    if not isinstance(raw, str):
                        raise LiveSmokeError(
                            f"{expectation.name}: expected JSON text response"
                        )
                    payload = json.loads(raw)
                    if not isinstance(payload, dict):
                        raise LiveSmokeError(
                            f"{expectation.name}: expected a JSON object, got {payload!r}"
                        )
                    if "error" in payload:
                        raise LiveSmokeError(
                            f"{expectation.name}: server error: {payload['error']}"
                        )
                    responses.append(payload)
                    backend_analysis_times_ms.append(
                        _require_non_negative_number(
                            payload,
                            "analysis_time_ms",
                            expectation.name,
                        )
                    )
                    send_start_to_response_times_ms.append(
                        (received_at - send_started) * 1000.0
                    )
                    if stable_payload is None and payload.get("signal_state") == "stable":
                        validate_chord_response(payload, expectation)
                        stable_payload = payload
                        stable_received_at = received_at
                if stable_payload is not None and stable_received_at is not None:
                    telemetry = {
                        "connection_count": 1,
                        "connection_open_ms": (connected_at - connection_started)
                        * 1000.0,
                        "connected_to_stable_ms": (
                            stable_received_at - connected_at
                        )
                        * 1000.0,
                        "connection_to_stable_ms": (
                            stable_received_at - connection_started
                        )
                        * 1000.0,
                        "pcm_frame_count_sent": pcm_frames_sent,
                        "pcm_sample_count_sent": pcm_samples_sent,
                        "pcm_byte_count_sent": pcm_bytes_sent,
                        "pcm_duration_sent_ms": pcm_samples_sent
                        / sample_rate
                        * 1000.0,
                        "analysis_response_count_received": len(responses),
                        "analysis_window_count_scheduled": expected_total_responses,
                        "backend_analysis_time_ms": backend_analysis_times_ms,
                        "client_send_start_to_response_ms": (
                            send_start_to_response_times_ms
                        ),
                    }
                    return stable_payload, telemetry
    except LiveSmokeError as error:
        error.probe = expectation.name
        raise
    except Exception as error:
        raise LiveSmokeError(
            f"{expectation.name}: {type(error).__name__}: {error}",
            probe=expectation.name,
        ) from error
    raise LiveSmokeError(
        f"{expectation.name}: no stable response after {len(responses)} analyses; "
        f"last={responses[-1] if responses else None!r}",
        probe=expectation.name,
    )


async def run_live_smoke(
    host: str,
    port: int,
    *,
    sample_rate: int,
    timeout: float,
) -> list[dict[str, object]]:
    """Run deterministic guitar, piano, and chord probes in a fixed order."""
    drop_d = ("E4", "B3", "G3", "D3", "A2", "D2")
    probes = (
        ProbeExpectation(
            name="guitar-standard-d2",
            path="/ws/tuner",
            frequency=73.41619198,
            note="D2",
            midi_note=38,
            target_frequency=82.41,
            target_note="E2",
            string_index=6,
            minimum_analysis_seconds=0.08,
        ),
        ProbeExpectation(
            name="guitar-drop-d-d2",
            path="/ws/tuner",
            frequency=73.41619198,
            note="D2",
            midi_note=38,
            target_frequency=73.42,
            target_note="D2",
            target_notes=drop_d,
            string_index=6,
            minimum_analysis_seconds=0.08,
        ),
        ProbeExpectation(
            name="piano-a0",
            path="/ws/piano",
            frequency=27.5,
            note="A0",
            midi_note=21,
            target_frequency=27.5,
            minimum_analysis_seconds=0.256,
        ),
        ProbeExpectation(
            name="piano-a4",
            path="/ws/piano",
            frequency=440.0,
            note="A4",
            midi_note=69,
            target_frequency=440.0,
            minimum_analysis_seconds=0.256,
        ),
    )

    results: list[dict[str, object]] = []
    for expectation in probes:
        payload, telemetry = await probe_websocket(
            host,
            port,
            expectation,
            sample_rate=sample_rate,
            timeout=timeout,
        )
        results.append(
            {
                "probe": expectation.name,
                "response": payload,
                "telemetry": telemetry,
            }
        )
    chord_expectation = ChordProbeExpectation(
        name="chord-c-major",
        label="C_major",
        root="C",
        quality="major",
        frequencies=(261.625565, 329.627557, 391.995436),
    )
    chord_payload, chord_telemetry = await probe_chord_websocket(
        host,
        port,
        chord_expectation,
        sample_rate=sample_rate,
        timeout=timeout,
    )
    results.append(
        {
            "probe": chord_expectation.name,
            "response": chord_payload,
            "telemetry": chord_telemetry,
        }
    )
    return results


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--sample-rate", type=int, default=DEFAULT_SAMPLE_RATE)
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS)
    return parser


def main() -> int:
    args = _parser().parse_args()
    if not 1 <= args.port <= 65535:
        print("[FAIL] port must be between 1 and 65535")
        return 2
    if args.sample_rate <= 0 or args.timeout <= 0:
        print("[FAIL] sample-rate and timeout must be positive")
        return 2

    print(
        "[INFO] Evidence level: L3 synthetic network smoke only; "
        "not browser, microphone, or real-instrument acceptance."
    )
    try:
        health = check_health(args.host, args.port, args.timeout)
        results = asyncio.run(
            run_live_smoke(
                args.host,
                args.port,
                sample_rate=args.sample_rate,
                timeout=args.timeout,
            )
        )
    except Exception as error:
        print(f"[FAIL] {type(error).__name__}: {error}")
        return 1

    print(json.dumps({"health": health, "probes": results}, ensure_ascii=False, indent=2))
    print("[PASS] Running HTTP and WebSocket product paths accepted all synthetic probes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
