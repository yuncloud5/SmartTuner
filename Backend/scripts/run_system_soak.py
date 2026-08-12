"""Run SmartTuner's synthetic HTTP/WebSocket product paths for a fixed duration.

The runner deliberately separates one warm-up cycle from the measured interval.
Numba and FFT setup can make the first request much slower and can permanently
allocate caches; measuring memory only after warm-up avoids mislabelling that
expected one-time cost as a steady-state leak.

Evidence boundary
-----------------
This script opens real TCP/WebSocket connections to a running ASGI process and
sends deterministic synthetic PCM.  It does not use a browser, microphone,
speaker, real instrument, UI paint, or human listening.  Its output is L3
synthetic-network evidence, never device or cross-browser acceptance.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import platform
import statistics
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

from scripts.check_live_websockets import check_health, run_live_smoke


EVIDENCE_LEVEL = "L3_SYNTHETIC_NETWORK"
EXPECTED_PROBES = (
    "guitar-standard-d2",
    "guitar-drop-d-d2",
    "piano-a0",
    "piano-a4",
    "chord-c-major",
)
DEFAULT_DURATION_SECONDS = 600.0
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MEMORY_INTERVAL_SECONDS = 10.0
DEFAULT_CYCLE_DELAY_SECONDS = 0.25
DEFAULT_END_GROWTH_LIMIT_BYTES = 64 * 1024 * 1024
DEFAULT_MAXIMUM_SAMPLED_GROWTH_LIMIT_BYTES = 128 * 1024 * 1024


@dataclass(frozen=True)
class SoakConfig:
    """Validated inputs that define one measured soak run."""

    host: str = "127.0.0.1"
    port: int = 8000
    sample_rate: int = 16000
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    duration_seconds: float = DEFAULT_DURATION_SECONDS
    memory_interval_seconds: float = DEFAULT_MEMORY_INTERVAL_SECONDS
    cycle_delay_seconds: float = DEFAULT_CYCLE_DELAY_SECONDS
    end_growth_limit_bytes: int = DEFAULT_END_GROWTH_LIMIT_BYTES
    maximum_sampled_growth_limit_bytes: int = (
        DEFAULT_MAXIMUM_SAMPLED_GROWTH_LIMIT_BYTES
    )


def validate_config(config: SoakConfig) -> None:
    """Reject invalid settings before any network or output side effect."""
    if not config.host.strip():
        raise ValueError("host must not be empty")
    if not 1 <= config.port <= 65535:
        raise ValueError("port must be between 1 and 65535")
    positive_fields = {
        "sample_rate": config.sample_rate,
        "timeout_seconds": config.timeout_seconds,
        "duration_seconds": config.duration_seconds,
        "memory_interval_seconds": config.memory_interval_seconds,
        "end_growth_limit_bytes": config.end_growth_limit_bytes,
        "maximum_sampled_growth_limit_bytes": (
            config.maximum_sampled_growth_limit_bytes
        ),
    }
    for name, value in positive_fields.items():
        if not math.isfinite(float(value)) or value <= 0:
            raise ValueError(f"{name} must be finite and positive")
    if (
        not math.isfinite(config.cycle_delay_seconds)
        or config.cycle_delay_seconds < 0
    ):
        raise ValueError("cycle_delay_seconds must be finite and non-negative")


def percentile_nearest_rank(values: Sequence[float], percentile: float) -> float:
    """Return a deterministic nearest-rank percentile without NumPy."""
    if not values:
        raise ValueError("values must not be empty")
    if not 0 < percentile <= 100:
        raise ValueError("percentile must be in (0, 100]")
    ordered = sorted(float(value) for value in values)
    rank = max(1, math.ceil(percentile / 100.0 * len(ordered)))
    return ordered[rank - 1]


TELEMETRY_COUNT_FIELDS = (
    "connection_count",
    "pcm_frame_count_sent",
    "pcm_sample_count_sent",
    "pcm_byte_count_sent",
    "analysis_response_count_received",
    "analysis_window_count_scheduled",
)
TELEMETRY_SCALAR_TIMING_FIELDS = (
    "connection_open_ms",
    "connected_to_stable_ms",
    "connection_to_stable_ms",
    "pcm_duration_sent_ms",
)
TELEMETRY_SERIES_FIELDS = (
    "backend_analysis_time_ms",
    "client_send_start_to_response_ms",
)


def _non_negative_finite(value: object, *, field: str, probe: str) -> float:
    if type(value) not in {int, float}:
        raise TypeError(f"{probe}: {field} must be numeric")
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{probe}: {field} must be finite and non-negative")
    return number


def _extract_probe_measurements(results: object) -> dict[str, dict[str, Any]]:
    """Recheck result, frame/window inventory, and timing telemetry per probe."""
    if not isinstance(results, list):
        raise TypeError("smoke runner must return a list")
    measurements: dict[str, dict[str, Any]] = {}
    for item in results:
        if not isinstance(item, dict):
            raise TypeError("each smoke result must be an object")
        probe = item.get("probe")
        response = item.get("response")
        telemetry = item.get("telemetry")
        if (
            not isinstance(probe, str)
            or not isinstance(response, dict)
            or not isinstance(telemetry, dict)
        ):
            raise TypeError(
                "each smoke result requires probe, response, and telemetry fields"
            )
        sample_count = response.get("sample_count")
        if type(sample_count) is not int or sample_count <= 0:
            raise TypeError(f"{probe}: sample_count must be a positive integer")
        if probe in measurements:
            raise ValueError(f"duplicate probe result: {probe}")

        normalized: dict[str, Any] = {
            "reported_stabilizer_sample_count": sample_count,
        }
        for field in TELEMETRY_COUNT_FIELDS:
            value = telemetry.get(field)
            if type(value) is not int or value <= 0:
                raise TypeError(f"{probe}: {field} must be a positive integer")
            normalized[field] = value
        if normalized["connection_count"] != 1:
            raise ValueError(f"{probe}: every probe must use exactly one connection")
        if normalized["pcm_byte_count_sent"] != 4 * normalized["pcm_sample_count_sent"]:
            raise ValueError(f"{probe}: PCM byte/sample counts are inconsistent")
        if (
            normalized["analysis_response_count_received"]
            != normalized["analysis_window_count_scheduled"]
        ):
            raise ValueError(f"{probe}: scheduled windows were not fully drained")

        for field in TELEMETRY_SCALAR_TIMING_FIELDS:
            normalized[field] = _non_negative_finite(
                telemetry.get(field),
                field=field,
                probe=probe,
            )
        for field in TELEMETRY_SERIES_FIELDS:
            values = telemetry.get(field)
            if not isinstance(values, list) or not values:
                raise TypeError(f"{probe}: {field} must be a non-empty list")
            normalized[field] = [
                _non_negative_finite(value, field=field, probe=probe)
                for value in values
            ]
            if len(normalized[field]) != normalized["analysis_response_count_received"]:
                raise ValueError(
                    f"{probe}: {field} count must match received responses"
                )
        measurements[probe] = normalized
    if tuple(measurements) != EXPECTED_PROBES:
        raise ValueError(
            f"expected probes {EXPECTED_PROBES!r}, got {tuple(measurements)!r}"
        )
    return measurements


def _new_probe_statistics() -> dict[str, dict[str, Any]]:
    return {
        probe: {
            "success_count": 0,
            # This is the sum of the payload's stabilizer vote count.  It is
            # intentionally not called a server-window or frame count.
            "reported_stabilizer_sample_count_total": 0,
            "reported_stabilizer_sample_count_min": None,
            "reported_stabilizer_sample_count_max": None,
            "connection_count_total": 0,
            "pcm_frame_count_sent_total": 0,
            "pcm_sample_count_sent_total": 0,
            "pcm_byte_count_sent_total": 0,
            "analysis_response_count_received_total": 0,
            "analysis_window_count_scheduled_total": 0,
        }
        for probe in EXPECTED_PROBES
    }


def _record_probe_cycle(
    statistics_by_probe: dict[str, dict[str, Any]],
    timing_values_by_probe: dict[str, dict[str, list[float]]],
    measurements_by_probe: dict[str, dict[str, Any]],
) -> None:
    for probe, measurement in measurements_by_probe.items():
        sample_count = int(measurement["reported_stabilizer_sample_count"])
        stats = statistics_by_probe[probe]
        stats["success_count"] += 1
        stats["reported_stabilizer_sample_count_total"] += sample_count
        current_min = stats["reported_stabilizer_sample_count_min"]
        current_max = stats["reported_stabilizer_sample_count_max"]
        stats["reported_stabilizer_sample_count_min"] = (
            sample_count if current_min is None else min(current_min, sample_count)
        )
        stats["reported_stabilizer_sample_count_max"] = (
            sample_count if current_max is None else max(current_max, sample_count)
        )
        for field in TELEMETRY_COUNT_FIELDS:
            stats[f"{field}_total"] += int(measurement[field])
        for field in TELEMETRY_SCALAR_TIMING_FIELDS:
            timing_values_by_probe[probe][field].append(float(measurement[field]))
        for field in TELEMETRY_SERIES_FIELDS:
            timing_values_by_probe[probe][field].extend(measurement[field])


def _timing_summary_ms(values: Sequence[float]) -> dict[str, float | int | None]:
    return {
        "count": len(values),
        "p50_ms": round(statistics.median(values), 3) if values else None,
        "p95_ms": round(percentile_nearest_rank(values, 95), 3) if values else None,
        "max_ms": round(max(values), 3) if values else None,
    }


def _finalize_probe_statistics(
    statistics_by_probe: dict[str, dict[str, Any]],
    timing_values_by_probe: dict[str, dict[str, list[float]]],
) -> None:
    for probe, timing_fields in timing_values_by_probe.items():
        stats = statistics_by_probe[probe]
        for field, values in timing_fields.items():
            stats[field] = _timing_summary_ms(values)


def _error_record(phase: str, error: BaseException, **extra: object) -> dict[str, object]:
    record: dict[str, object] = {
        "phase": phase,
        "type": type(error).__name__,
        "message": str(error),
        **extra,
    }
    failed_probe = getattr(error, "probe", None)
    if isinstance(failed_probe, str):
        record["failed_probe"] = failed_probe
    return record


def run_soak(
    config: SoakConfig,
    *,
    health_checker: Callable[[], dict[str, object]],
    smoke_runner: Callable[[], object],
    memory_reader: Callable[[], int],
    process_identity: dict[str, object],
    repository_identity: dict[str, object] | None = None,
    monotonic: Callable[[], float] = time.monotonic,
    sleeper: Callable[[float], None] = time.sleep,
    utcnow: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    run_id_factory: Callable[[], str] = lambda: uuid.uuid4().hex,
    progress: Callable[[int, float], None] | None = None,
) -> dict[str, object]:
    """Execute warm-up and measured cycles, returning evidence even on failure."""
    validate_config(config)
    run_id = run_id_factory()
    if not run_id or any(character not in "0123456789abcdef-" for character in run_id.lower()):
        raise ValueError("run_id must contain only hexadecimal digits and hyphens")
    started_at = utcnow()
    errors: list[dict[str, object]] = []
    probe_statistics = _new_probe_statistics()
    probe_timing_values: dict[str, dict[str, list[float]]] = {
        probe: {
            field: []
            for field in (*TELEMETRY_SCALAR_TIMING_FIELDS, *TELEMETRY_SERIES_FIELDS)
        }
        for probe in EXPECTED_PROBES
    }
    successful_cycle_seconds: list[float] = []
    failed_cycle_attempts: list[dict[str, object]] = []
    memory_samples: list[dict[str, object]] = []
    missed_memory_sample_schedules = 0
    health: dict[str, object] | None = None
    warmup: dict[str, object] = {
        "passed": False,
        "duration_seconds": None,
        "probe_names": [],
        "excluded_from_steady_state_metrics": True,
    }
    measured_start: float | None = None
    last_elapsed = 0.0
    cycles_attempted = 0
    cycles_passed = 0
    baseline_rss: int | None = None
    end_rss: int | None = None

    try:
        health = health_checker()
    except Exception as error:  # evidence must survive operational failures
        errors.append(_error_record("health", error))

    if not errors:
        warmup_start = monotonic()
        try:
            warmup_measurements = _extract_probe_measurements(smoke_runner())
            warmup["passed"] = True
            warmup["probe_names"] = list(warmup_measurements)
            warmup["probe_measurements"] = warmup_measurements
        except Exception as error:
            errors.append(_error_record("warmup", error))
        finally:
            warmup["duration_seconds"] = max(0.0, monotonic() - warmup_start)

    if not errors:
        try:
            baseline_rss = int(memory_reader())
            if baseline_rss <= 0:
                raise ValueError("RSS must be a positive integer")
            memory_samples.append({"elapsed_seconds": 0.0, "rss_bytes": baseline_rss})
        except Exception as error:
            errors.append(_error_record("memory_baseline", error))

    if not errors:
        measured_start = monotonic()
        next_memory_sample = config.memory_interval_seconds
        while True:
            cycles_attempted += 1
            cycle_start = monotonic()
            cycle_failed = False
            cycle_error: Exception | None = None
            try:
                measurements_by_probe = _extract_probe_measurements(smoke_runner())
                _record_probe_cycle(
                    probe_statistics,
                    probe_timing_values,
                    measurements_by_probe,
                )
                cycles_passed += 1
            except Exception as error:
                cycle_error = error
                cycle_failed = True

            cycle_end = monotonic()
            cycle_duration_seconds = max(0.0, cycle_end - cycle_start)
            last_elapsed = max(0.0, cycle_end - measured_start)
            if cycle_error is None:
                successful_cycle_seconds.append(cycle_duration_seconds)
            else:
                error_record = _error_record(
                    "measured_cycle",
                    cycle_error,
                    cycle=cycles_attempted,
                    elapsed_ms=round(cycle_duration_seconds * 1000.0, 3),
                )
                errors.append(error_record)
                failed_cycle_attempts.append(error_record.copy())

            if last_elapsed >= next_memory_sample or cycle_failed:
                try:
                    rss = int(memory_reader())
                    if rss <= 0:
                        raise ValueError("RSS must be a positive integer")
                    memory_samples.append(
                        {"elapsed_seconds": last_elapsed, "rss_bytes": rss}
                    )
                    crossed_schedules = 0
                    while next_memory_sample <= last_elapsed:
                        crossed_schedules += 1
                        next_memory_sample += config.memory_interval_seconds
                    missed_memory_sample_schedules += max(0, crossed_schedules - 1)
                except Exception as error:
                    errors.append(
                        _error_record("memory_sample", error, cycle=cycles_attempted)
                    )
                    cycle_failed = True

            if progress is not None:
                progress(cycles_passed, last_elapsed)
            if cycle_failed or last_elapsed >= config.duration_seconds:
                break

            # A tiny minimum sleep also prevents a faulty zero-time test double
            # from producing an infinite busy loop.
            sleeper(max(config.cycle_delay_seconds, 0.001))

    if baseline_rss is not None:
        try:
            end_rss = int(memory_reader())
            if end_rss <= 0:
                raise ValueError("RSS must be a positive integer")
            if not memory_samples or memory_samples[-1]["rss_bytes"] != end_rss:
                memory_samples.append(
                    {"elapsed_seconds": last_elapsed, "rss_bytes": end_rss}
                )
        except Exception as error:
            errors.append(_error_record("memory_end", error))

    rss_values = [int(item["rss_bytes"]) for item in memory_samples]
    memory_sample_intervals_ms = [
        (
            float(memory_samples[index]["elapsed_seconds"])
            - float(memory_samples[index - 1]["elapsed_seconds"])
        )
        * 1000.0
        for index in range(1, len(memory_samples))
        if float(memory_samples[index]["elapsed_seconds"])
        > float(memory_samples[index - 1]["elapsed_seconds"])
    ]
    maximum_sampled_rss = max(rss_values) if rss_values else None
    end_growth = (
        end_rss - baseline_rss
        if baseline_rss is not None and end_rss is not None
        else None
    )
    maximum_sampled_growth = (
        maximum_sampled_rss - baseline_rss
        if baseline_rss is not None and maximum_sampled_rss is not None
        else None
    )
    memory_within_limits = (
        end_growth is not None
        and maximum_sampled_growth is not None
        and end_growth <= config.end_growth_limit_bytes
        and maximum_sampled_growth
        <= config.maximum_sampled_growth_limit_bytes
    )
    if baseline_rss is not None and end_rss is not None and not memory_within_limits:
        errors.append(
            {
                "phase": "memory_threshold",
                "type": "MemoryGrowthLimitExceeded",
                "message": (
                    f"end growth={end_growth} bytes, maximum sampled growth="
                    f"{maximum_sampled_growth} bytes"
                ),
            }
        )

    duration_achieved = last_elapsed >= config.duration_seconds
    if measured_start is not None and not errors and not duration_achieved:
        errors.append(
            {
                "phase": "duration",
                "type": "DurationNotReached",
                "message": (
                    f"requested {config.duration_seconds:.3f}s, measured "
                    f"{last_elapsed:.3f}s"
                ),
            }
        )

    successful_cycle_timing = {
        "count": len(successful_cycle_seconds),
        "p50_ms": round(statistics.median(successful_cycle_seconds) * 1000.0, 3)
        if successful_cycle_seconds
        else None,
        "p95_ms": round(
            percentile_nearest_rank(successful_cycle_seconds, 95) * 1000.0,
            3,
        )
        if successful_cycle_seconds
        else None,
        "max_ms": round(max(successful_cycle_seconds) * 1000.0, 3)
        if successful_cycle_seconds
        else None,
        "meaning": "one complete five-probe network cycle; not UI stable-result latency",
    }
    _finalize_probe_statistics(probe_statistics, probe_timing_values)
    traffic_totals = {
        field: sum(
            int(stats[f"{field}_total"])
            for stats in probe_statistics.values()
        )
        for field in TELEMETRY_COUNT_FIELDS
    }
    total_stable_responses = sum(
        int(stats["success_count"]) for stats in probe_statistics.values()
    )
    finished_at = utcnow()
    passed = (
        not errors
        and warmup["passed"] is True
        and duration_achieved
        and cycles_attempted == cycles_passed
        and cycles_passed > 0
        and memory_within_limits
    )
    return {
        "schema_version": 2,
        "run_id": run_id,
        "status": "PASS" if passed else "FAIL",
        "evidence_level": EVIDENCE_LEVEL,
        "scope": {
            "includes": [
                "running FastAPI health endpoint",
                "real TCP/WebSocket connections",
                "synthetic PCM guitar, piano, and chord product paths",
                "warm-up-separated process RSS sampling",
            ],
            "excludes": [
                "browser and UI paint",
                "microphone, speaker, and audio device lifecycle",
                "real instruments and human listening",
                "Chrome/Edge manual acceptance",
            ],
        },
        "config": asdict(config),
        "environment": {
            "python": sys.version.split()[0],
            "python_executable": sys.executable,
            "platform": platform.platform(),
            "server_process": process_identity,
            "repository": repository_identity,
        },
        "started_at_utc": started_at.isoformat(),
        "finished_at_utc": finished_at.isoformat(),
        "health": health,
        "warmup": warmup,
        "measurement": {
            "requested_duration_seconds": config.duration_seconds,
            "actual_duration_seconds": round(last_elapsed, 6),
            "duration_achieved": duration_achieved,
            "cycles_attempted": cycles_attempted,
            "cycles_passed": cycles_passed,
            "stable_response_count": total_stable_responses,
            "traffic_totals": traffic_totals,
            "probe_statistics": probe_statistics,
            "successful_cycle_timing": successful_cycle_timing,
            "failed_cycle_attempts": failed_cycle_attempts,
            "memory": {
                "baseline_rss_bytes_after_warmup": baseline_rss,
                "end_rss_bytes": end_rss,
                "maximum_sampled_rss_bytes": maximum_sampled_rss,
                "end_growth_bytes": end_growth,
                "maximum_sampled_growth_bytes": maximum_sampled_growth,
                "sample_count": len(memory_samples),
                "samples": memory_samples,
                "requested_sample_interval_seconds": (
                    config.memory_interval_seconds
                ),
                "observed_sample_interval": _timing_summary_ms(
                    memory_sample_intervals_ms
                ),
                "missed_scheduled_sample_count": missed_memory_sample_schedules,
                "end_growth_limit_bytes": config.end_growth_limit_bytes,
                "maximum_sampled_growth_limit_bytes": (
                    config.maximum_sampled_growth_limit_bytes
                ),
                "within_limits": memory_within_limits,
            },
        },
        "errors": errors,
    }


def render_markdown(report: dict[str, object]) -> str:
    """Render the compact human-readable companion to the full JSON evidence."""
    measurement = report["measurement"]
    assert isinstance(measurement, dict)
    memory = measurement["memory"]
    timing = measurement["successful_cycle_timing"]
    assert isinstance(memory, dict) and isinstance(timing, dict)
    traffic = measurement["traffic_totals"]
    probe_statistics = measurement["probe_statistics"]
    assert isinstance(traffic, dict) and isinstance(probe_statistics, dict)
    errors = report["errors"]
    assert isinstance(errors, list)
    error_lines = (
        [
            f"- `{item['phase']}` / `{item['type']}`：{item['message']}"
            for item in errors
            if isinstance(item, dict)
        ]
        or ["- 无"]
    )
    timing_lines = [
        (
            f"- `{probe}`：算法 P95 "
            f"`{stats['backend_analysis_time_ms']['p95_ms']} ms`；"
            f"send-start→response P95 "
            f"`{stats['client_send_start_to_response_ms']['p95_ms']} ms`；"
            f"connected→stable P95 "
            f"`{stats['connected_to_stable_ms']['p95_ms']} ms`"
        )
        for probe, stats in probe_statistics.items()
        if isinstance(stats, dict)
    ]
    repository = report["environment"].get("repository")
    revision = repository.get("revision") if isinstance(repository, dict) else None
    dirty = repository.get("dirty") if isinstance(repository, dict) else None
    return "\n".join(
        [
            "# Stage 6 系统持续运行证据",
            "",
            f"- 状态：**{report['status']}**",
            f"- Run ID：`{report['run_id']}`",
            f"- 证据等级：`{report['evidence_level']}`",
            f"- 源码版本：`{revision}`；dirty=`{dirty}`",
            f"- 请求时长：`{measurement['requested_duration_seconds']:.3f} s`",
            f"- 实际计时时长：`{measurement['actual_duration_seconds']:.3f} s`",
            f"- 成功轮次：`{measurement['cycles_passed']} / {measurement['cycles_attempted']}`",
            f"- 稳定响应数：`{measurement['stable_response_count']}`",
            f"- 完整五探针轮次 P95：`{timing['p95_ms']} ms`",
            f"- 连接/PCM 帧/分析窗口：`{traffic['connection_count']}` / `{traffic['pcm_frame_count_sent']}` / `{traffic['analysis_window_count_scheduled']}`",
            f"- PCM 样本/字节：`{traffic['pcm_sample_count_sent']}` / `{traffic['pcm_byte_count_sent']}`",
            f"- 后端 RSS 起点/终点/最大采样值：`{memory['baseline_rss_bytes_after_warmup']}` / `{memory['end_rss_bytes']}` / `{memory['maximum_sampled_rss_bytes']}` bytes",
            f"- RSS 终点/最大采样增长：`{memory['end_growth_bytes']}` / `{memory['maximum_sampled_growth_bytes']}` bytes",
            "",
            "## 分层耗时",
            "",
            *timing_lines,
            "",
            "## 错误",
            "",
            *error_lines,
            "",
            "## 证据边界",
            "",
            "该结果只覆盖运行中的 HTTP/WebSocket 与合成 PCM。算法耗时来自服务端识别器；client send-start→response 仍混合了发送、服务端排队/计算和网络，不能称作纯 RTT；connected→stable 还包含 PCM 累积和稳定投票。它不覆盖浏览器 UI paint、麦克风/扬声器、真实乐器、人工听感或 Chrome/Edge 人工验收。",
            "",
        ]
    )


def write_reports(report: dict[str, object], json_path: Path, markdown_path: Path) -> None:
    """Stage both reports, then replace; the shared run ID detects any mismatch."""
    run_id = str(report["run_id"])
    staged: list[tuple[Path, Path]] = []
    try:
        for path, content in (
            (json_path, json.dumps(report, ensure_ascii=False, indent=2) + "\n"),
            (markdown_path, render_markdown(report)),
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(f".{path.name}.{run_id}.tmp")
            # Register before writing: a failing write may still leave a partial
            # temporary file, which must not survive beside old published evidence.
            staged.append((temporary, path))
            temporary.write_text(content, encoding="utf-8")
        for temporary, path in staged:
            temporary.replace(path)
    finally:
        for temporary, _ in staged:
            temporary.unlink(missing_ok=True)


def _repository_identity() -> dict[str, object]:
    """Capture the source revision without making Git availability a soak blocker."""
    repository_root = Path(__file__).resolve().parents[2]

    def git(*arguments: str) -> str | None:
        try:
            result = subprocess.run(
                ["git", *arguments],
                cwd=repository_root,
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return result.stdout.strip() if result.returncode == 0 else None

    revision = git("rev-parse", "HEAD")
    branch = git("branch", "--show-current")
    status = git("status", "--porcelain=v1")
    return {
        "root": str(repository_root),
        "revision": revision,
        "branch": branch,
        "dirty": bool(status) if status is not None else None,
        "changed_path_count": len(status.splitlines()) if status else 0,
    }


def _process_accessors(pid: int) -> tuple[dict[str, object], Callable[[], int]]:
    process = psutil.Process(pid)
    create_time = process.create_time()
    identity = {
        "pid": pid,
        "name": process.name(),
        "executable": process.exe(),
        "create_time_utc": datetime.fromtimestamp(
            create_time, tz=timezone.utc
        ).isoformat(),
    }

    def read_rss() -> int:
        if not process.is_running() or process.create_time() != create_time:
            raise RuntimeError("server PID exited or was reused during the soak")
        return int(process.memory_info().rss)

    return identity, read_rss


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--sample-rate", type=int, default=16000)
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--duration", type=float, default=DEFAULT_DURATION_SECONDS)
    parser.add_argument(
        "--memory-interval", type=float, default=DEFAULT_MEMORY_INTERVAL_SECONDS
    )
    parser.add_argument(
        "--cycle-delay", type=float, default=DEFAULT_CYCLE_DELAY_SECONDS
    )
    parser.add_argument(
        "--end-growth-limit-mib",
        type=float,
        default=DEFAULT_END_GROWTH_LIMIT_BYTES / 1024 / 1024,
    )
    parser.add_argument(
        "--maximum-sampled-growth-limit-mib",
        type=float,
        default=DEFAULT_MAXIMUM_SAMPLED_GROWTH_LIMIT_BYTES / 1024 / 1024,
    )
    parser.add_argument("--server-pid", type=int, required=True)
    parser.add_argument(
        "--json-output", type=Path, default=Path("results/stage6-system-soak.json")
    )
    parser.add_argument(
        "--markdown-output",
        type=Path,
        default=Path("results/stage6-system-soak.md"),
    )
    parser.add_argument("--progress-interval", type=float, default=30.0)
    return parser


def main() -> int:
    args = _parser().parse_args()
    try:
        config = SoakConfig(
            host=args.host,
            port=args.port,
            sample_rate=args.sample_rate,
            timeout_seconds=args.timeout,
            duration_seconds=args.duration,
            memory_interval_seconds=args.memory_interval,
            cycle_delay_seconds=args.cycle_delay,
            end_growth_limit_bytes=int(args.end_growth_limit_mib * 1024 * 1024),
            maximum_sampled_growth_limit_bytes=int(
                args.maximum_sampled_growth_limit_mib * 1024 * 1024
            ),
        )
        validate_config(config)
        if args.server_pid <= 0:
            raise ValueError("server_pid must be positive")
        if args.progress_interval <= 0:
            raise ValueError("progress_interval must be positive")
        process_identity, memory_reader = _process_accessors(args.server_pid)
    except (ValueError, psutil.Error, OSError) as error:
        print(f"[FAIL] invalid setup: {type(error).__name__}: {error}")
        return 2

    def health_checker() -> dict[str, object]:
        return check_health(config.host, config.port, config.timeout_seconds)

    def smoke_runner() -> object:
        return asyncio.run(
            run_live_smoke(
                config.host,
                config.port,
                sample_rate=config.sample_rate,
                timeout=config.timeout_seconds,
            )
        )

    last_progress = -math.inf

    def show_progress(cycles_passed: int, elapsed: float) -> None:
        nonlocal last_progress
        if elapsed == 0 or elapsed - last_progress >= args.progress_interval:
            print(
                f"[PROGRESS] elapsed={elapsed:.1f}s cycles={cycles_passed}",
                flush=True,
            )
            last_progress = elapsed

    print(
        "[INFO] L3 synthetic-network soak only; warm-up is excluded from "
        "steady-state timing and RSS growth.",
        flush=True,
    )
    report = run_soak(
        config,
        health_checker=health_checker,
        smoke_runner=smoke_runner,
        memory_reader=memory_reader,
        process_identity=process_identity,
        repository_identity=_repository_identity(),
        progress=show_progress,
    )
    try:
        write_reports(report, args.json_output, args.markdown_output)
    except OSError as error:
        print(f"[FAIL] could not write evidence: {error}")
        return 1
    measurement = report["measurement"]
    assert isinstance(measurement, dict)
    print(
        f"[{report['status']}] duration={measurement['actual_duration_seconds']:.3f}s "
        f"cycles={measurement['cycles_passed']}/{measurement['cycles_attempted']} "
        f"errors={len(report['errors'])}",
        flush=True,
    )
    print(f"[INFO] JSON: {args.json_output.resolve()}")
    print(f"[INFO] Markdown: {args.markdown_output.resolve()}")
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
