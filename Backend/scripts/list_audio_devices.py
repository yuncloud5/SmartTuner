"""List local audio devices as an explicit manual diagnostic.

The sounddevice import and PortAudio query are intentionally delayed until
``main`` runs so pytest collection never touches hardware.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import Any


SoundDeviceLoader = Callable[[], Any]


def _load_sounddevice() -> Any:
    """Load sounddevice only when a user explicitly runs this script."""
    return importlib.import_module("sounddevice")


def _report_query_failure(error: BaseException) -> int:
    """Keep expected PortAudio failures actionable rather than traceback-only."""
    print(f"[FAIL] 无法查询音频设备/PortAudio: {error}")
    print("       请安装 sounddevice/PortAudio，并确认系统音频设备和驱动可用。")
    return 1


def main(*, sounddevice_loader: SoundDeviceLoader | None = None) -> int:
    """Print audio devices or a concise actionable error, then return a status."""
    loader = sounddevice_loader or _load_sounddevice
    print("=" * 50)
    print("音频设备列表")
    print("=" * 50)

    # Import is lazy; only after it succeeds can we obtain its declared error type.
    try:
        sounddevice = loader()
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        return _report_query_failure(error)

    portaudio_error = getattr(sounddevice, "PortAudioError", ())
    # PortAudio initialization and hardware enumeration are manual-only work.
    try:
        devices = sounddevice.query_devices()
        default_input = sounddevice.default.device[0]
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        return _report_query_failure(error)
    except portaudio_error as error:
        return _report_query_failure(error)

    for index, device in enumerate(devices):
        print(f"[{index}] {device['name']}")
    print("\n默认输入设备:")
    print(default_input)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
