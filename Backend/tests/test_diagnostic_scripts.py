"""Regression tests for manual diagnostics kept outside pytest collection."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]


def _run_fresh_import(module_name: str, dependency_name: str) -> subprocess.CompletedProcess[str]:
    """Import a module in a separate interpreter and report accidental imports."""
    code = (
        "import importlib, sys; "
        f"importlib.import_module({module_name!r}); "
        f"raise SystemExit(int({dependency_name!r} in sys.modules))"
    )
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND_DIR,
        text=True,
        capture_output=True,
        check=False,
    )


def test_environment_diagnostic_import_is_silent_and_does_not_load_torch() -> None:
    result = _run_fresh_import("scripts.check_environment", "torch")

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""


def test_audio_device_diagnostic_import_is_silent_and_does_not_load_sounddevice() -> None:
    result = _run_fresh_import("scripts.list_audio_devices", "sounddevice")

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""


def test_core_audio_package_import_does_not_load_optional_sounddevice() -> None:
    """The browser/server product path must not require PortAudio at import time."""
    result = _run_fresh_import("app.audio", "sounddevice")

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""


def test_environment_diagnostic_reports_broken_torch_without_traceback(capsys) -> None:
    from scripts import check_environment

    def broken_torch_loader():
        raise OSError("WinError 126: nvfuser_codegen.dll")

    assert check_environment.main(torch_loader=broken_torch_loader) == 1
    captured = capsys.readouterr()
    assert "PyTorch" in captured.out
    assert "WinError 126" in captured.out
    assert "浏览器产品链不依赖 PyTorch" in captured.out
    assert "pytorch.org/get-started/locally" in captured.out
    assert "traceback" not in captured.out.lower()
    assert captured.err == ""


def test_audio_device_diagnostic_reports_query_failure_without_traceback(capsys) -> None:
    from scripts import list_audio_devices

    class FailingSoundDevice:
        class PortAudioError(Exception):
            """Match sounddevice.PortAudioError's direct Exception ancestry."""

        @staticmethod
        def query_devices():
            raise FailingSoundDevice.PortAudioError("PortAudio device query failed")

    assert list_audio_devices.main(sounddevice_loader=lambda: FailingSoundDevice) == 1
    captured = capsys.readouterr()
    assert "PortAudio" in captured.out
    assert "traceback" not in captured.out.lower()
    assert captured.err == ""
