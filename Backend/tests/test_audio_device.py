import sounddevice as sd


print("="*50)
print("音频设备列表")
print("="*50)

devices = sd.query_devices()

for i, device in enumerate(devices):
    print(
        f"[{i}] {device['name']}"
    )


print("\n默认输入设备:")
print(
    sd.default.device[0]
)
