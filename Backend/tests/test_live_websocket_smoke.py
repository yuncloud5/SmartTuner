"""Unit tests for the explicit live-network smoke diagnostic."""

from __future__ import annotations

import asyncio
import sys

import numpy as np
import pytest

from scripts import check_live_websockets
from scripts.check_live_websockets import (
    BROWSER_FRAME_SIZE,
    ChordProbeExpectation,
    DEFAULT_FRAME_COUNT,
    LiveSmokeError,
    ProbeExpectation,
    minimum_analysis_samples,
    synthesize_chord,
    synthesize_tone,
    validate_chord_response,
    validate_health_response,
    validate_stable_response,
)


def _expectation() -> ProbeExpectation:
    return ProbeExpectation(
        name="drop-d",
        path="/ws/tuner",
        frequency=73.41619198,
        note="D2",
        midi_note=38,
        target_frequency=73.42,
        target_note="D2",
        target_notes=("E4", "B3", "G3", "D3", "A2", "D2"),
        string_index=6,
    )


def _valid_tuning_payload() -> dict[str, object]:
    return {
        "silence": False,
        "signal_state": "stable",
        "stability": 1.0,
        "sample_count": 3,
        "frequency": 73.70000826471643,
        "note": "D2",
        "midi_note": 38,
        "analysis_time_ms": 1.5,
        "target_note": "D2",
        "target_frequency": 73.42,
        "cents_error": 6.59,
        "status": "sharp",
        "string_index": 6,
    }


def _chord_expectation() -> ChordProbeExpectation:
    return ChordProbeExpectation(
        name="chord-c-major",
        label="C_major",
        root="C",
        quality="major",
        frequencies=(261.625565, 329.627557, 391.995436),
    )


def _valid_chord_payload() -> dict[str, object]:
    return {
        "recognized": True,
        "silence": False,
        "signal_state": "stable",
        "stability": 1.0,
        "sample_count": 3,
        "clear_display": False,
        "label": "C_major",
        "root": "C",
        "quality": "major",
        "confidence": 0.72,
        "similarity": 0.82,
        "margin": 0.08,
        "chord_tone_ratio": 0.55,
        "candidates": [
            {
                "label": "C_major",
                "root": "C",
                "quality": "major",
                "similarity": 0.82,
                "chord_tone_ratio": 0.55,
            },
            {
                "label": "E_minor",
                "root": "E",
                "quality": "minor",
                "similarity": 0.66,
                "chord_tone_ratio": 0.44,
            },
            {
                "label": "A_minor",
                "root": "A",
                "quality": "minor",
                "similarity": 0.58,
                "chord_tone_ratio": 0.40,
            },
        ],
        "rejection_reason": "",
        "analysis_window_size": 4096,
        "analysis_time_ms": 2.5,
    }


def test_synthesize_tone_matches_browser_frame_shape_and_float32_protocol() -> None:
    audio = synthesize_tone(440.0)

    assert audio.shape == (BROWSER_FRAME_SIZE * DEFAULT_FRAME_COUNT,)
    assert audio.dtype == np.dtype("<f4")
    assert audio.flags.c_contiguous
    assert float(np.max(np.abs(audio))) <= 0.65
    assert float(np.sqrt(np.mean(np.square(audio)))) > 0.1


def test_synthesize_tone_rejects_non_positive_parameters() -> None:
    with pytest.raises(ValueError, match="frequency"):
        synthesize_tone(0)
    with pytest.raises(ValueError, match="sample_rate"):
        synthesize_tone(440.0, sample_rate=0)


def test_synthesize_chord_matches_browser_protocol() -> None:
    audio = synthesize_chord(_chord_expectation().frequencies)

    assert audio.shape == (BROWSER_FRAME_SIZE * DEFAULT_FRAME_COUNT,)
    assert audio.dtype == np.dtype("<f4")
    assert audio.flags.c_contiguous
    assert float(np.max(np.abs(audio))) <= 0.65


def test_validate_chord_response_accepts_ranked_stable_candidate() -> None:
    validate_chord_response(_valid_chord_payload(), _chord_expectation())


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("recognized", False),
        ("silence", True),
        ("label", "C_minor"),
        ("root", "D"),
        ("quality", "minor"),
        ("signal_state", "unstable"),
        ("stability", 1.1),
        ("sample_count", 2),
        ("clear_display", True),
        ("confidence", "0.72"),
        ("candidates", []),
        ("rejection_reason", "ambiguous"),
        ("analysis_window_size", 4096.0),
        ("analysis_time_ms", -1.0),
    ],
)
def test_validate_chord_response_rejects_contract_mismatch(
    field: str,
    value: object,
) -> None:
    payload = _valid_chord_payload()
    payload[field] = value

    with pytest.raises(LiveSmokeError, match="chord-c-major"):
        validate_chord_response(payload, _chord_expectation())


@pytest.mark.parametrize(
    "field",
    ["signal_state", "stability", "sample_count", "clear_display"],
)
def test_validate_chord_response_requires_temporal_fields(field: str) -> None:
    payload = _valid_chord_payload()
    payload.pop(field)

    with pytest.raises(LiveSmokeError, match="chord-c-major"):
        validate_chord_response(payload, _chord_expectation())


@pytest.mark.parametrize(
    ("sample_rate", "expected_samples"),
    [(16000, 4096), (44100, 11290), (48000, 12288), (96000, 24576)],
)
def test_piano_probe_waits_for_sample_rate_aware_window(
    sample_rate: int,
    expected_samples: int,
) -> None:
    expectation = ProbeExpectation(
        name="piano-a0",
        path="/ws/piano",
        frequency=27.5,
        note="A0",
        midi_note=21,
        target_frequency=27.5,
        minimum_analysis_seconds=0.256,
    )

    assert minimum_analysis_samples(expectation, sample_rate) == expected_samples


def test_validate_stable_response_accepts_expected_product_fields() -> None:
    validate_stable_response(_valid_tuning_payload(), _expectation())


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("silence", True),
        ("signal_state", "unstable"),
        ("note", "D#2"),
        ("midi_note", 39),
        ("target_note", "E2"),
        ("string_index", 5),
    ],
)
def test_validate_stable_response_rejects_each_wrong_contract_field(
    field: str,
    value: object,
) -> None:
    payload = _valid_tuning_payload()
    payload[field] = value

    with pytest.raises(LiveSmokeError, match="drop-d"):
        validate_stable_response(payload, _expectation())


@pytest.mark.parametrize(
    "field",
    [
        "silence",
        "signal_state",
        "stability",
        "sample_count",
        "frequency",
        "note",
        "midi_note",
        "analysis_time_ms",
        "target_frequency",
        "cents_error",
        "target_note",
        "status",
        "string_index",
    ],
)
def test_validate_stable_response_rejects_missing_required_fields(field: str) -> None:
    payload = _valid_tuning_payload()
    payload.pop(field)

    with pytest.raises(LiveSmokeError, match="drop-d"):
        validate_stable_response(payload, _expectation())


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("silence", 0),
        ("signal_state", True),
        ("stability", "1.0"),
        ("sample_count", 3.0),
        ("frequency", True),
        ("note", 38),
        ("midi_note", 38.0),
        ("analysis_time_ms", "1.5"),
        ("target_frequency", "73.42"),
        ("cents_error", None),
        ("target_note", 42),
        ("status", False),
        ("string_index", 6.0),
    ],
)
def test_validate_stable_response_rejects_wrong_json_types(
    field: str,
    value: object,
) -> None:
    payload = _valid_tuning_payload()
    payload[field] = value

    with pytest.raises(LiveSmokeError, match="drop-d"):
        validate_stable_response(payload, _expectation())


@pytest.mark.parametrize(
    "field",
    ["stability", "frequency", "target_frequency", "cents_error", "analysis_time_ms"],
)
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_validate_stable_response_rejects_non_finite_numbers(
    field: str,
    value: float,
) -> None:
    payload = _valid_tuning_payload()
    payload[field] = value

    with pytest.raises(LiveSmokeError, match="drop-d"):
        validate_stable_response(payload, _expectation())


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("stability", 1.1),
        ("sample_count", 2),
        ("sample_count", 6),
        ("frequency", 80.0),
        ("target_frequency", 82.41),
        ("cents_error", 0.0),
        ("status", "unknown"),
        ("status", "flat"),
        ("analysis_time_ms", -1.0),
    ],
)
def test_validate_stable_response_rejects_incoherent_values(
    field: str,
    value: object,
) -> None:
    payload = _valid_tuning_payload()
    payload[field] = value

    with pytest.raises(LiveSmokeError, match="drop-d"):
        validate_stable_response(payload, _expectation())


def test_validate_health_response_requires_complete_typed_contract() -> None:
    validate_health_response({"status": "ok", "version": "0.1.0"})

    for payload in (
        {"status": "ok"},
        {"version": "0.1.0"},
        {"status": True, "version": "0.1.0"},
        {"status": "ok", "version": 1},
        {"status": "ok", "version": ""},
    ):
        with pytest.raises(LiveSmokeError, match="health"):
            validate_health_response(payload)


def test_main_returns_one_when_health_validation_fails(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "argv", ["check_live_websockets"])

    def fail_health(host: str, port: int, timeout: float) -> dict[str, object]:
        raise LiveSmokeError("health contract mismatch")

    monkeypatch.setattr(check_live_websockets, "check_health", fail_health)

    assert check_live_websockets.main() == 1
    assert "health contract mismatch" in capsys.readouterr().out


def test_main_returns_one_when_probe_validation_fails(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "argv", ["check_live_websockets"])
    monkeypatch.setattr(
        check_live_websockets,
        "check_health",
        lambda host, port, timeout: {"status": "ok", "version": "0.1.0"},
    )

    async def fail_probe(
        host: str,
        port: int,
        *,
        sample_rate: int,
        timeout: float,
    ) -> list[dict[str, object]]:
        raise LiveSmokeError("probe contract mismatch")

    monkeypatch.setattr(check_live_websockets, "run_live_smoke", fail_probe)

    assert check_live_websockets.main() == 1
    assert "probe contract mismatch" in capsys.readouterr().out


class _NeverStableSocket:
    """Minimal async WebSocket fake that supplies an unstable response forever."""

    def __init__(self, response: str) -> None:
        self.response = response

    async def __aenter__(self) -> "_NeverStableSocket":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def send(self, _: bytes) -> None:
        return None

    async def recv(self) -> str:
        return self.response


@pytest.mark.parametrize(
    ("probe", "expectation", "response"),
    [
        (
            check_live_websockets.probe_websocket,
            _expectation(),
            '{"silence":false,"signal_state":"unstable","analysis_time_ms":0}',
        ),
        (
            check_live_websockets.probe_chord_websocket,
            _chord_expectation(),
            '{"signal_state":"unstable","analysis_time_ms":0}',
        ),
    ],
)
def test_exhausted_audio_without_stable_response_retains_probe_attribution(
    monkeypatch: pytest.MonkeyPatch,
    probe,
    expectation: ProbeExpectation | ChordProbeExpectation,
    response: str,
) -> None:
    monkeypatch.setattr(
        check_live_websockets,
        "connect",
        lambda *_args, **_kwargs: _NeverStableSocket(response),
    )

    with pytest.raises(LiveSmokeError) as raised:
        asyncio.run(
            probe(
                "127.0.0.1",
                18087,
                expectation,
                sample_rate=16000,
                timeout=1.0,
            )
        )

    assert raised.value.probe == expectation.name
