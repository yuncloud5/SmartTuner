"""Tests for the Stage 6 duration, statistics, memory, and evidence gate."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import run_system_soak as system_soak
from scripts.check_live_websockets import LiveSmokeError
from scripts.run_system_soak import (
    EXPECTED_PROBES,
    SoakConfig,
    percentile_nearest_rank,
    render_markdown,
    run_soak,
    validate_config,
    write_reports,
)


class FakeClock:
    def __init__(self) -> None:
        self.value = 0.0

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


def _valid_results(sample_count: int = 3) -> list[dict[str, object]]:
    return [
        {
            "probe": probe,
            "response": {"sample_count": sample_count},
            "telemetry": {
                "connection_count": 1,
                "connection_open_ms": 1.0,
                "connected_to_stable_ms": 20.0,
                "connection_to_stable_ms": 21.0,
                "pcm_frame_count_sent": 4,
                "pcm_sample_count_sent": 8192,
                "pcm_byte_count_sent": 32768,
                "pcm_duration_sent_ms": 512.0,
                "analysis_response_count_received": 3,
                "analysis_window_count_scheduled": 3,
                "backend_analysis_time_ms": [1.0, 2.0, 3.0],
                "client_send_start_to_response_ms": [4.0, 5.0, 6.0],
            },
        }
        for probe in EXPECTED_PROBES
    ]


def _run(
    *,
    clock: FakeClock,
    smoke_runner,
    memory_reader=lambda: 100 * 1024 * 1024,
    **config_overrides,
) -> dict[str, object]:
    config = SoakConfig(
        duration_seconds=1.0,
        memory_interval_seconds=0.25,
        cycle_delay_seconds=0.05,
        **config_overrides,
    )
    return run_soak(
        config,
        health_checker=lambda: {"status": "ok", "version": "0.1.0"},
        smoke_runner=smoke_runner,
        memory_reader=memory_reader,
        process_identity={"pid": 1234},
        monotonic=clock,
        sleeper=clock.advance,
        utcnow=lambda: datetime(2026, 8, 11, tzinfo=timezone.utc),
        run_id_factory=lambda: "a" * 32,
        repository_identity={"revision": "abc123", "dirty": False},
    )


def test_soak_excludes_warmup_and_reaches_requested_duration() -> None:
    clock = FakeClock()

    def smoke_runner() -> list[dict[str, object]]:
        clock.advance(0.2)
        return _valid_results()

    report = _run(clock=clock, smoke_runner=smoke_runner)
    measurement = report["measurement"]

    assert report["status"] == "PASS"
    assert report["warmup"]["excluded_from_steady_state_metrics"] is True
    assert measurement["duration_achieved"] is True
    assert measurement["actual_duration_seconds"] >= 1.0
    assert measurement["cycles_attempted"] == measurement["cycles_passed"] == 5
    assert measurement["stable_response_count"] == 25
    for stats in measurement["probe_statistics"].values():
        assert stats["success_count"] == 5
        assert stats["reported_stabilizer_sample_count_total"] == 15
    assert measurement["successful_cycle_timing"]["p95_ms"] == 200.0
    assert measurement["traffic_totals"] == {
        "connection_count": 25,
        "pcm_frame_count_sent": 100,
        "pcm_sample_count_sent": 204800,
        "pcm_byte_count_sent": 819200,
        "analysis_response_count_received": 75,
        "analysis_window_count_scheduled": 75,
    }
    assert measurement["probe_statistics"]["piano-a0"][
        "backend_analysis_time_ms"
    ]["p95_ms"] == 3.0


def test_measured_failure_returns_partial_machine_readable_evidence() -> None:
    clock = FakeClock()
    calls = 0

    def smoke_runner() -> list[dict[str, object]]:
        nonlocal calls
        calls += 1
        clock.advance(0.2)
        if calls == 3:
            raise LiveSmokeError("piano-a0: socket closed", probe="piano-a0")
        return _valid_results()

    report = _run(clock=clock, smoke_runner=smoke_runner)
    measurement = report["measurement"]

    assert report["status"] == "FAIL"
    assert measurement["cycles_attempted"] == 2
    assert measurement["cycles_passed"] == 1
    assert measurement["stable_response_count"] == 5
    assert report["errors"][0]["phase"] == "measured_cycle"
    assert report["errors"][0]["cycle"] == 2
    assert report["errors"][0]["failed_probe"] == "piano-a0"
    assert measurement["successful_cycle_timing"]["count"] == 1
    assert measurement["failed_cycle_attempts"][0]["elapsed_ms"] == 200.0
    assert measurement["failed_cycle_attempts"][0]["failed_probe"] == "piano-a0"
    assert json.loads(json.dumps(report))["errors"][0]["failed_probe"] == "piano-a0"


def test_memory_growth_threshold_fails_after_successful_cycles() -> None:
    clock = FakeClock()
    rss = iter(
        [
            100 * 1024 * 1024,
            102 * 1024 * 1024,
            104 * 1024 * 1024,
            120 * 1024 * 1024,
            120 * 1024 * 1024,
            120 * 1024 * 1024,
        ]
    )

    def smoke_runner() -> list[dict[str, object]]:
        clock.advance(0.4)
        return _valid_results()

    report = _run(
        clock=clock,
        smoke_runner=smoke_runner,
        memory_reader=lambda: next(rss),
        end_growth_limit_bytes=10 * 1024 * 1024,
        maximum_sampled_growth_limit_bytes=15 * 1024 * 1024,
    )

    assert report["status"] == "FAIL"
    assert report["measurement"]["memory"]["within_limits"] is False
    assert (
        report["measurement"]["memory"]["maximum_sampled_growth_bytes"]
        == 20 * 1024 * 1024
    )
    assert report["errors"][-1]["phase"] == "memory_threshold"


def test_probe_inventory_must_be_complete_and_ordered() -> None:
    clock = FakeClock()

    def smoke_runner() -> list[dict[str, object]]:
        clock.advance(0.2)
        return _valid_results()[:-1]

    report = _run(clock=clock, smoke_runner=smoke_runner)

    assert report["status"] == "FAIL"
    assert report["errors"][0]["phase"] == "warmup"
    assert "expected probes" in report["errors"][0]["message"]


@pytest.mark.parametrize("probe", ["piano-a0", "chord-c-major"])
def test_warmup_probe_failure_retains_machine_readable_attribution(probe: str) -> None:
    clock = FakeClock()

    def smoke_runner() -> list[dict[str, object]]:
        clock.advance(0.2)
        raise LiveSmokeError(f"{probe}: no stable response", probe=probe)

    report = _run(clock=clock, smoke_runner=smoke_runner)
    serialized = json.loads(json.dumps(report))

    assert report["status"] == "FAIL"
    assert report["errors"][0]["phase"] == "warmup"
    assert report["errors"][0]["failed_probe"] == probe
    assert serialized["errors"][0]["failed_probe"] == probe


def test_probe_telemetry_requires_drained_windows_and_consistent_pcm() -> None:
    clock = FakeClock()

    def smoke_runner() -> list[dict[str, object]]:
        clock.advance(0.2)
        results = _valid_results()
        results[0]["telemetry"]["analysis_window_count_scheduled"] = 4
        return results

    report = _run(clock=clock, smoke_runner=smoke_runner)

    assert report["status"] == "FAIL"
    assert report["errors"][0]["phase"] == "warmup"
    assert "scheduled windows were not fully drained" in report["errors"][0]["message"]


def test_percentile_uses_deterministic_nearest_rank() -> None:
    assert percentile_nearest_rank([4.0, 1.0, 3.0, 2.0], 50) == 2.0
    assert percentile_nearest_rank([4.0, 1.0, 3.0, 2.0], 95) == 4.0
    with pytest.raises(ValueError, match="must not be empty"):
        percentile_nearest_rank([], 95)


@pytest.mark.parametrize(
    "config",
    [
        SoakConfig(host=" "),
        SoakConfig(port=0),
        SoakConfig(sample_rate=0),
        SoakConfig(duration_seconds=0),
        SoakConfig(duration_seconds=float("nan")),
        SoakConfig(timeout_seconds=float("inf")),
        SoakConfig(memory_interval_seconds=0),
        SoakConfig(cycle_delay_seconds=-1),
        SoakConfig(cycle_delay_seconds=float("nan")),
        SoakConfig(end_growth_limit_bytes=0),
    ],
)
def test_validate_config_rejects_invalid_boundaries(config: SoakConfig) -> None:
    with pytest.raises(ValueError):
        validate_config(config)


def test_reports_preserve_full_json_and_explicit_scope(tmp_path: Path) -> None:
    clock = FakeClock()

    def smoke_runner() -> list[dict[str, object]]:
        clock.advance(0.5)
        return _valid_results(4)

    report = _run(clock=clock, smoke_runner=smoke_runner)
    json_path = tmp_path / "nested" / "soak.json"
    markdown_path = tmp_path / "nested" / "soak.md"

    write_reports(report, json_path, markdown_path)

    persisted = json.loads(json_path.read_text(encoding="utf-8"))
    markdown = markdown_path.read_text(encoding="utf-8")
    assert persisted["status"] == "PASS"
    assert persisted["run_id"] == "a" * 32
    assert persisted["evidence_level"] == "L3_SYNTHETIC_NETWORK"
    assert "不覆盖浏览器" in markdown
    assert "不能称作纯 RTT" in markdown
    assert render_markdown(report) == markdown


def test_report_staging_failure_cleans_partial_files_without_replacing_old_evidence(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    clock = FakeClock()

    def smoke_runner() -> list[dict[str, object]]:
        clock.advance(0.5)
        return _valid_results()

    report = _run(clock=clock, smoke_runner=smoke_runner)
    json_path = tmp_path / "soak.json"
    markdown_path = tmp_path / "soak.md"
    json_path.write_text("old-json", encoding="utf-8")
    markdown_path.write_text("old-markdown", encoding="utf-8")
    original_write_text = Path.write_text

    def fail_second_stage(path: Path, content: str, *args: object, **kwargs: object) -> int:
        written = original_write_text(path, content, *args, **kwargs)
        if path.name.startswith(".soak.md."):
            raise OSError("injected markdown staging failure")
        return written

    monkeypatch.setattr(Path, "write_text", fail_second_stage)

    with pytest.raises(OSError, match="injected markdown staging failure"):
        write_reports(report, json_path, markdown_path)

    assert json_path.read_text(encoding="utf-8") == "old-json"
    assert markdown_path.read_text(encoding="utf-8") == "old-markdown"
    assert not list(tmp_path.glob(".*.tmp"))


def test_process_reader_rejects_exit_or_pid_reuse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeProcess:
        running = True
        creation = 100.0

        def create_time(self) -> float:
            return self.creation

        def is_running(self) -> bool:
            return self.running

        def name(self) -> str:
            return "python.exe"

        def exe(self) -> str:
            return "C:/project/.venv/python.exe"

        def memory_info(self) -> SimpleNamespace:
            return SimpleNamespace(rss=123456)

    process = FakeProcess()
    monkeypatch.setattr(system_soak.psutil, "Process", lambda pid: process)

    identity, read_rss = system_soak._process_accessors(42)

    assert identity["pid"] == 42
    assert read_rss() == 123456
    process.creation = 101.0
    with pytest.raises(RuntimeError, match="exited or was reused"):
        read_rss()
    process.creation = 100.0
    process.running = False
    with pytest.raises(RuntimeError, match="exited or was reused"):
        read_rss()


def test_cli_writes_json_and_markdown_before_returning_one_on_health_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    json_path = tmp_path / "partial.json"
    markdown_path = tmp_path / "partial.md"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_system_soak",
            "--server-pid",
            "42",
            "--duration",
            "0.1",
            "--json-output",
            str(json_path),
            "--markdown-output",
            str(markdown_path),
        ],
    )
    monkeypatch.setattr(
        system_soak,
        "_process_accessors",
        lambda pid: ({"pid": pid}, lambda: 100 * 1024 * 1024),
    )
    monkeypatch.setattr(
        system_soak,
        "_repository_identity",
        lambda: {"revision": "abc123", "dirty": False},
    )

    def fail_health(host: str, port: int, timeout: float) -> dict[str, object]:
        raise TimeoutError("health timed out")

    monkeypatch.setattr(system_soak, "check_health", fail_health)

    assert system_soak.main() == 1
    persisted = json.loads(json_path.read_text(encoding="utf-8"))
    markdown = markdown_path.read_text(encoding="utf-8")
    assert persisted["status"] == "FAIL"
    assert persisted["errors"][0]["phase"] == "health"
    assert persisted["run_id"] in markdown
