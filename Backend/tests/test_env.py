import os
import torch
import numpy as np
import crepe
import time
import sys

# 抑制 TensorFlow 冗余日志
os.environ.setdefault('TF_CPP_MIN_LOG_LEVEL', '2')

print("=" * 50)
print("SmartTuner 环境验证开始")
print("=" * 50)

# 1. 验证 PyTorch GPU (用于后续自研模型推理)
device = "cuda" if torch.cuda.is_available() else "cpu"
print(f"计算设备 (PyTorch): {device.upper()}")
if device == "cuda":
    print(f"  GPU型号: {torch.cuda.get_device_name(0)}")
    print(f"  CUDA版本: {torch.version.cuda}")
else:
    print("  [WARNING] PyTorch 未检测到 GPU，将使用 CPU 推理")

# 2. 验证关键库版本
print(f"\n--- 依赖库版本 ---")
print(f"  torch:        {torch.__version__}")
print(f"  numpy:        {np.__version__}")

try:
    import tensorflow as tf
    tf_gpu = len(tf.config.list_physical_devices('GPU')) > 0
    print(f"  tensorflow:   {tf.__version__}  (GPU: {'YES' if tf_gpu else 'NO'})")
    if not tf_gpu:
        import platform
        if platform.system() == 'Windows':
            print("    [INFO] TensorFlow >= 2.11 在 Windows 原生环境不支持 GPU")
            print("           Crepe 将使用 CPU 推理，如需 GPU 请使用 WSL2 或 tensorflow-directml")
except ImportError:
    print("  tensorflow:   [MISSING] (crepe 需要 tensorflow 作为后端)")

for mod_name, pkg_name in [
    ('librosa', 'librosa'), ('soundfile', 'soundfile'),
    ('fastapi', 'fastapi'), ('pandas', 'pandas'), ('sklearn', 'scikit-learn')
]:
    try:
        mod = __import__(mod_name)
        print(f"  {pkg_name + ':':14s}{mod.__version__}")
    except ImportError:
        print(f"  {pkg_name + ':':14s}[MISSING]")

# 3. 生成模拟吉他A4弦音频 (440Hz, 1秒)
sr = 16000  # Crepe 推荐采样率
duration = 1.0
t = np.linspace(0, duration, int(sr * duration), endpoint=False)
# 基频 + 泛音模拟真实吉他音色
audio = (np.sin(2 * np.pi * 440 * t) +
         0.5 * np.sin(2 * np.pi * 880 * t) +
         0.3 * np.sin(2 * np.pi * 1320 * t)).astype(np.float32)

print(f"\n--- Crepe 音高检测测试 ---")
print(f"  测试音频: {len(audio)} samples @ {sr}Hz")

# 4. 使用 Crepe 检测音高
try:
    start_time = time.time()
    # crepe.predict 返回 4 个值: (time, frequency, confidence, activation)
    # 参数: (audio, sr, model_capacity, viterbi, center, step_size, verbose)
    _, pitch, confidence, _ = crepe.predict(
        audio,
        sr,
        model_capacity='full',  # 使用完整模型以获得最高精度
        viterbi=True,           # 使用 Viterbi 解码提高稳定性
        verbose=0               # 静默模式
    )
    elapsed = time.time() - start_time
except Exception as e:
    print(f"  [FAIL] Crepe 推理失败: {e}")
    sys.exit(1)

# 5. 输出结果
high_conf = confidence > 0.5
if np.any(high_conf):
    detected_freq = np.median(pitch[high_conf])
else:
    detected_freq = np.median(pitch)

print(f"  目标频率: 440.00 Hz (A4)")
print(f"  检测频率: {detected_freq:.2f} Hz")
print(f"  偏差:     {detected_freq - 440:+.2f} Hz ({(detected_freq/440-1)*1200:+.1f} cents)")
print(f"  平均置信度: {np.mean(confidence):.3f}")
print(f"  推理耗时: {elapsed*1000:.1f} ms")

# 6. 最终判定
print("\n" + "=" * 50)
freq_ok = abs(detected_freq - 440) < 2
# Crepe 底层依赖 TensorFlow；Windows 原生 TF>=2.11 无 GPU 支持，CPU 推理较慢
# 因此速度阈值放宽至 20 秒，仅验证功能正确性
speed_ok = elapsed < 20

checks = [
    ("频率精度 (偏差 < 2 Hz)", freq_ok, f"偏差 {abs(detected_freq - 440):.2f} Hz"),
    ("推理功能正常 (耗时 < 20s)", speed_ok, f"耗时 {elapsed*1000:.0f} ms"),
]

all_pass = all(ok for _, ok, _ in checks)
for label, ok, detail in checks:
    status = "PASS" if ok else "FAIL"
    print(f"  [{status}] {label}  ({detail})")

print("=" * 50)
if all_pass:
    print("[PASS] 环境验证通过！可以开始开发")
else:
    print("[FAIL] 存在异常，请检查上述输出")