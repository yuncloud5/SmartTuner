"""生成合成单音的 Python 对照结果，不保存录音或 PCM。

在 Backend 目录运行
    python scripts/export_piano_browser_reference.py
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Backend"))
from app.piano.recognizer import PianoRecognizer  # noqa: E402

CASES = [
    (16000, 21, 0, [1.0]),
    (44100, 40, -8, [1.0, 0.4, 0.2]),
    (44100, 60, 0, [1.0]),
    (48000, 69, 0, [1.0]),
    (48000, 72, 12, [1.0, 0.5, 0.2]),
    (48000, 84, 0, [1.0]),
    (48000, 96, 0, [1.0]),
    (96000, 108, 0, [1.0]),
]


def main() -> None:
    rows = []
    for rate, midi, cents, harmonics in CASES:
        recognizer = PianoRecognizer(rate)
        length = recognizer.analysis_window_size
        frequency = 440 * 2 ** ((midi - 69) / 12 + cents / 1200)
        time = np.arange(length, dtype=np.float64) / rate
        signal = sum(
            amplitude * np.sin(2 * math.pi * frequency * index * time)
            for index, amplitude in enumerate(harmonics, 1)
        )
        result = recognizer.process((0.2 * signal).astype(np.float32))
        rows.append({
            "sampleRate": rate, "midi": midi, "cents": cents,
            "harmonics": harmonics, "length": length,
            "python": None if result is None else {
                "midi": result.midi_note,
                "frequency": result.frequency,
                "cents": result.cents_error,
            },
        })
    output = ROOT / "Frontend/src/audio/piano/pythonReference.json"
    output.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"已写入 {output}")


if __name__ == "__main__":
    main()
