"""Windows process-lifecycle regression for the Stage 6 PowerShell gate."""

from __future__ import annotations

import json
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path

import psutil
import pytest


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
GATE_SCRIPT = REPOSITORY_ROOT / "scripts" / "run_stage6_gate.ps1"
PROCESS_GUARD_MODULE = (
    REPOSITORY_ROOT / "scripts" / "Stage6Gate.ProcessGuard.psm1"
)
AVAILABLE_SHELLS = [
    shell
    for name in ("pwsh.exe", "powershell.exe")
    if (shell := shutil.which(name)) is not None
]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _run_gate(
    shell: str,
    *,
    port: int,
    server_module: str = "app.main:app",
    health_timeout_seconds: float = 8.0,
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [
            shell,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(GATE_SCRIPT),
            "-LifecycleOnly",
            "-Port",
            str(port),
            "-SoakDurationSeconds",
            "0.3",
            "-HealthTimeoutSeconds",
            str(health_timeout_seconds),
            "-ServerModule",
            server_module,
        ],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        timeout=120,
        check=False,
    )


def _assert_port_is_free(port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", port))


@pytest.mark.skipif(not AVAILABLE_SHELLS, reason="PowerShell is unavailable")
@pytest.mark.parametrize("shell", AVAILABLE_SHELLS, ids=lambda shell: Path(shell).stem)
def test_lifecycle_only_gate_starts_smokes_and_cleans_up(shell: str) -> None:
    port = _free_port()

    completed = _run_gate(shell, port=port)

    assert completed.returncode == 0, (completed.stdout + completed.stderr).decode(
        "utf-8", errors="replace"
    )
    _assert_port_is_free(port)
    log = (
        REPOSITORY_ROOT
        / "Backend"
        / "results"
        / "stage6-gate-server.err.log"
    ).read_text(encoding="utf-8")
    assert "WebSocket 调音连接已建立" in log


@pytest.mark.skipif(not AVAILABLE_SHELLS, reason="PowerShell is unavailable")
def test_gate_refuses_occupied_port_without_stopping_owner() -> None:
    shell = AVAILABLE_SHELLS[0]
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = int(listener.getsockname()[1])

        completed = _run_gate(shell, port=port)

        assert completed.returncode != 0
        assert listener.getsockname()[1] == port


@pytest.mark.skipif(not AVAILABLE_SHELLS, reason="PowerShell is unavailable")
def test_gate_preserves_startup_failure_and_restores_environment_path() -> None:
    shell = AVAILABLE_SHELLS[0]
    port = _free_port()

    completed = _run_gate(
        shell,
        port=port,
        server_module="stage6_module_that_does_not_exist:app",
    )

    assert completed.returncode != 0
    output = (completed.stdout + completed.stderr).decode("utf-8", errors="replace")
    assert "restored inherited Python environment variables" in output
    assert "exited during startup" in output
    _assert_port_is_free(port)


@pytest.mark.skipif(not AVAILABLE_SHELLS, reason="PowerShell is unavailable")
@pytest.mark.parametrize("shell", AVAILABLE_SHELLS, ids=lambda shell: Path(shell).stem)
def test_gate_cleans_up_live_process_that_never_binds_a_port(shell: str) -> None:
    port = _free_port()

    completed = _run_gate(
        shell,
        port=port,
        server_module="stage6_hanging_asgi:app",
        health_timeout_seconds=1.5,
    )

    output = (completed.stdout + completed.stderr).decode("utf-8", errors="replace")
    assert completed.returncode != 0
    started = re.search(r"started Uvicorn PID=(\d+) creation_ticks=(\d+)", output)
    assert started, output
    process_id = int(started.group(1))
    assert "Primary gate failure:" in output
    assert "health check did not become ready" in output
    assert "restored inherited Python environment variables" in output
    time.sleep(0.1)
    assert not psutil.pid_exists(process_id)
    _assert_port_is_free(port)


@pytest.mark.skipif(not AVAILABLE_SHELLS, reason="PowerShell is unavailable")
def test_process_guard_rejects_each_identity_mismatch() -> None:
    shell = AVAILABLE_SHELLS[0]
    module_path = str(PROCESS_GUARD_MODULE).replace("'", "''")
    command = f"""
Import-Module '{module_path}' -Force
$live = [pscustomobject]@{{
  ProcessId = 42
  CreationTimeUtcTicks = 638000000000000000
  ExecutablePath = 'C:\\project\\.venv\\python.exe'
  CommandLine = 'python.exe -m uvicorn app.main:app --port 18087'
}}
@(
  (Test-Stage6ServerIdentity -LiveProcess $live -ExpectedExecutable 'C:\\project\\.venv\\python.exe' -ExpectedProcessId 42 -ExpectedCreationTimeUtcTicks 638000000000000000 -ExpectedPort 18087 -ListeningOwnerProcessIds @(42)),
  (Test-Stage6ServerIdentity -LiveProcess ([pscustomobject]@{{ ProcessId = 42; CreationTimeUtcTicks = 638000000000000000; ExecutablePath = 'C:\\project\\.venv\\python.exe'; CommandLine = 'python.exe -m uvicorn app.main:app --port 180870' }}) -ExpectedExecutable 'C:\\project\\.venv\\python.exe' -ExpectedProcessId 42 -ExpectedCreationTimeUtcTicks 638000000000000000 -ExpectedPort 18087 -ListeningOwnerProcessIds @(42)),
  (Test-Stage6ServerIdentity -LiveProcess ([pscustomobject]@{{ ProcessId = 42; CreationTimeUtcTicks = 638000000000000000; ExecutablePath = 'C:\\project\\.venv\\python.exe'; CommandLine = 'python.exe -m notuvicorn app.main:app --port 18087' }}) -ExpectedExecutable 'C:\\project\\.venv\\python.exe' -ExpectedProcessId 42 -ExpectedCreationTimeUtcTicks 638000000000000000 -ExpectedPort 18087 -ListeningOwnerProcessIds @(42)),
  (Test-Stage6ServerIdentity -LiveProcess ([pscustomobject]@{{ ProcessId = 42; CreationTimeUtcTicks = 638000000000000000; ExecutablePath = 'C:\\project\\.venv\\python.exe'; CommandLine = 'python.exe -m uvicorn app.main:app --port=18087' }}) -ExpectedExecutable 'C:\\project\\.venv\\python.exe' -ExpectedProcessId 42 -ExpectedCreationTimeUtcTicks 638000000000000000 -ExpectedPort 18087 -ListeningOwnerProcessIds @(42)),
  (Test-Stage6ServerIdentity -LiveProcess $live -ExpectedExecutable 'C:\\project\\.venv\\python.exe' -ExpectedProcessId 42 -ExpectedCreationTimeUtcTicks 638000000000000000 -ExpectedPort 18087 -ListeningOwnerProcessIds @()),
  (Test-Stage6ServerIdentity -LiveProcess $live -ExpectedExecutable 'C:\\project\\.venv\\python.exe' -ExpectedProcessId 42 -ExpectedCreationTimeUtcTicks 638000000000000001 -ExpectedPort 18087 -ListeningOwnerProcessIds @(42)),
  (Test-Stage6ServerIdentity -LiveProcess $live -ExpectedExecutable 'C:\\other\\python.exe' -ExpectedProcessId 42 -ExpectedCreationTimeUtcTicks 638000000000000000 -ExpectedPort 18087 -ListeningOwnerProcessIds @(42)),
  (Test-Stage6ServerIdentity -LiveProcess $live -ExpectedExecutable 'C:\\project\\.venv\\python.exe' -ExpectedProcessId 43 -ExpectedCreationTimeUtcTicks 638000000000000000 -ExpectedPort 18087 -ListeningOwnerProcessIds @(42)),
  (Test-Stage6ServerIdentity -LiveProcess $live -ExpectedExecutable 'C:\\project\\.venv\\python.exe' -ExpectedProcessId 42 -ExpectedCreationTimeUtcTicks 638000000000000000 -ExpectedPort 18087 -ListeningOwnerProcessIds @(99)),
  (Test-Stage6ServerIdentity -LiveProcess $live -ExpectedExecutable 'C:\\project\\.venv\\python.exe' -ExpectedProcessId 42 -ExpectedCreationTimeUtcTicks 638000000000000000 -ExpectedPort 18087 -ListeningOwnerProcessIds $null),
  (Test-Stage6ServerIdentity -LiveProcess $null -ExpectedExecutable 'C:\\project\\.venv\\python.exe' -ExpectedProcessId 42 -ExpectedCreationTimeUtcTicks 638000000000000000 -ExpectedPort 18087 -ListeningOwnerProcessIds @(42))
) | ConvertTo-Json -Compress
"""

    completed = subprocess.run(
        [
            shell,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            command,
        ],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        timeout=30,
        check=False,
    )

    assert completed.returncode == 0
    output = completed.stdout.decode("utf-8", errors="replace").replace("\x00", "")
    assert json.loads(output.strip()) == [True, False, False, True, True, False, False, False, False, False, False]
