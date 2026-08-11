"""Run the optional ML-stack and synthetic A4 environment diagnostic manually.

This module deliberately performs no diagnostic work at import time.  Pytest
collects Python modules by importing them, while this diagnostic may load large
native libraries such as PyTorch and TensorFlow.
"""

from __future__ import annotations

import importlib
import os
import platform
import time
from collections.abc import Callable
from types import ModuleType


ModuleLoader = Callable[[str], ModuleType]
TorchLoader = Callable[[], ModuleType]


def _load_module(name: str) -> ModuleType:
    """Load an optional dependency only when the manual diagnostic runs."""
    return importlib.import_module(name)


def _describe_load_failure(label: str, error: ImportError | OSError) -> None:
    print(f"  [FAIL] 无法加载 {label}: {error}")
    print("         请检查该依赖及其本机 DLL/运行时是否与当前 Python 环境兼容。")
    if label == "PyTorch":
        # PyTorch is an optional research comparison, not a transitive server
        # dependency.  Keeping the repair hint here prevents users from trying
        # to fix a stale global Conda install by changing the product lock.
        print("         浏览器产品链不依赖 PyTorch；请在独立环境中修复或安装它。")
        print("         安装命令应由 https://pytorch.org/get-started/locally/ 按 CPU/CUDA 选择。")
        print("         Windows DLL 排障见 https://docs.pytorch.org/docs/main/notes/windows.html")


def _print_optional_version(name: str, package_name: str, loader: ModuleLoader) -> bool:
    try:
        module = loader(name)
    except (ImportError, OSError, AttributeError, RuntimeError) as error:
        detail = "[MISSING]" if isinstance(error, ImportError) else f"[BROKEN] {error}"
        print(f"  {package_name + ':':14s}{detail}")
        return False
    print(f"  {package_name + ':':14s}{getattr(module, '__version__', '[UNKNOWN]')}")
    return True


def _check_tensorflow(loader: ModuleLoader) -> bool:
    """Report TensorFlow's version and visible GPU support for the Crepe check."""
    try:
        tensorflow = loader("tensorflow")
    except (ImportError, OSError, AttributeError, RuntimeError) as error:
        detail = "[MISSING]" if isinstance(error, ImportError) else f"[BROKEN] {error}"
        print(f"  {'tensorflow:':14s}{detail}")
        print("    [INFO] Crepe 需要 TensorFlow 作为后端。")
        return False

    try:
        has_gpu = bool(tensorflow.config.list_physical_devices("GPU"))
    except (AttributeError, OSError, RuntimeError) as error:
        print(f"  [BROKEN] TensorFlow GPU 查询失败: {error}")
        return False
    print(
        f"  {'tensorflow:':14s}{getattr(tensorflow, '__version__', '[UNKNOWN]')}"
        f"  (GPU: {'YES' if has_gpu else 'NO'})"
    )
    if not has_gpu and platform.system() == "Windows":
        print("    [INFO] TensorFlow >= 2.11 在 Windows 原生环境不支持 GPU")
        print("           Crepe 将使用 CPU 推理，如需 GPU 请使用 WSL2 或 tensorflow-directml")
    return True


def main(
    *,
    torch_loader: TorchLoader | None = None,
    module_loader: ModuleLoader | None = None,
) -> int:
    """Print environment evidence and return zero only when all checks pass.

    Injectable loaders keep the error paths testable without modifying global
    interpreter state or importing native dependencies during test collection.
    """
    loader = module_loader or _load_module
    torch_loader = torch_loader or (lambda: loader("torch"))
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

    print("=" * 50)
    print("SmartTuner 环境验证开始")
    print("=" * 50)

    # PyTorch is loaded lazily because a broken native DLL must not block pytest.
    try:
        torch = torch_loader()
    except (ImportError, OSError) as error:
        _describe_load_failure("PyTorch", error)
        return 1

    try:
        numpy = loader("numpy")
        crepe = loader("crepe")
    except (ImportError, OSError) as error:
        _describe_load_failure("NumPy 或 Crepe", error)
        return 1

    try:
        device = "cuda" if torch.cuda.is_available() else "cpu"
        print(f"计算设备 (PyTorch): {device.upper()}")
        if device == "cuda":
            print(f"  GPU型号: {torch.cuda.get_device_name(0)}")
            print(f"  CUDA版本: {torch.version.cuda}")
        else:
            print("  [WARNING] PyTorch 未检测到 GPU，将使用 CPU 推理")
    except (AttributeError, OSError, RuntimeError) as error:
        print(f"  [FAIL] 无法查询 PyTorch 计算设备: {error}")
        return 1

    print("\n--- 依赖库版本 ---")
    print(f"  torch:        {getattr(torch, '__version__', '[UNKNOWN]')}")
    print(f"  numpy:        {getattr(numpy, '__version__', '[UNKNOWN]')}")

    tensorflow_ok = _check_tensorflow(loader)
    for module_name, package_name in (
        ("librosa", "librosa"),
        ("soundfile", "soundfile"),
        ("fastapi", "fastapi"),
        ("pandas", "pandas"),
        ("sklearn", "scikit-learn"),
    ):
        _print_optional_version(module_name, package_name, loader)

    sample_rate = 16000
    duration = 1.0
    samples = numpy.linspace(0, duration, int(sample_rate * duration), endpoint=False)
    audio = (
        numpy.sin(2 * numpy.pi * 440 * samples)
        + 0.5 * numpy.sin(2 * numpy.pi * 880 * samples)
        + 0.3 * numpy.sin(2 * numpy.pi * 1320 * samples)
    ).astype(numpy.float32)

    print("\n--- Crepe 音高检测测试 ---")
    print(f"  测试音频: {len(audio)} samples @ {sample_rate}Hz")
    try:
        start_time = time.time()
        _, pitch, confidence, _ = crepe.predict(
            audio,
            sample_rate,
            model_capacity="full",
            viterbi=True,
            verbose=0,
        )
        elapsed = time.time() - start_time
    except (AttributeError, ImportError, OSError, RuntimeError, ValueError) as error:
        print(f"  [FAIL] Crepe 推理失败: {error}")
        return 1

    high_confidence = confidence > 0.5
    detected_freq = numpy.median(pitch[high_confidence]) if numpy.any(high_confidence) else numpy.median(pitch)
    frequency_error = float(detected_freq - 440)
    frequency_ok = abs(frequency_error) < 2
    speed_ok = elapsed < 20

    print("  目标频率: 440.00 Hz (A4)")
    print(f"  检测频率: {detected_freq:.2f} Hz")
    print(f"  偏差:     {frequency_error:+.2f} Hz ({(detected_freq / 440 - 1) * 1200:+.1f} cents)")
    print(f"  平均置信度: {numpy.mean(confidence):.3f}")
    print(f"  推理耗时: {elapsed * 1000:.1f} ms")
    print("\n" + "=" * 50)
    for label, passed, detail in (
        ("频率精度 (偏差 < 2 Hz)", frequency_ok, f"偏差 {abs(frequency_error):.2f} Hz"),
        ("推理功能正常 (耗时 < 20s)", speed_ok, f"耗时 {elapsed * 1000:.0f} ms"),
    ):
        print(f"  [{'PASS' if passed else 'FAIL'}] {label}  ({detail})")
    print("=" * 50)
    if frequency_ok and speed_ok and tensorflow_ok:
        print("[PASS] 环境验证通过！可以开始开发")
        return 0
    print("[FAIL] 存在异常，请检查上述输出")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
