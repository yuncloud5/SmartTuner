"""Play the acceptance playback pack item by item.

Companion to prepare_acceptance_playback_pack.py. It walks the generated pack in
acceptance-form order, announces each item, waits a short countdown, plays the
excerpt, then leaves a gap so the operator can write the observed value into
docs/acceptance/STAGE6_CROSS_BROWSER_MANUAL_ACCEPTANCE.md.

The pack is meant to be routed into the browser either acoustically (speakers ->
built-in microphone) or digitally (Stereo Mix / virtual audio cable). See
docs/acceptance/VIRTUAL_INPUT_ACCEPTANCE.md for the protocol and for what each
route can and cannot prove.

Usage:
    # list what is in the pack
    python Backend/scripts/play_acceptance_pack.py --list

    # play everything in order through the default output
    python Backend/scripts/play_acceptance_pack.py

    # play only the chord section through a specific device
    python Backend/scripts/play_acceptance_pack.py --section E --device "扬声器"

    # play one item repeatedly
    python Backend/scripts/play_acceptance_pack.py --only C01 --repeat 3

Requires: sounddevice, soundfile.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import soundfile as sf


def resolve_device(spec: str | None, devices: list[dict]) -> int | None:
    outputs = [
        (index, device)
        for index, device in enumerate(devices)
        if device["max_output_channels"] > 0
    ]
    if not outputs:
        raise SystemExit("no output device available")

    if spec is None:
        import sounddevice as sd

        default = sd.default.device
        index = default[1] if isinstance(default, (list, tuple)) else default
        if isinstance(index, int) and index >= 0:
            return index
        return outputs[0][0]

    if spec.isdigit():
        return int(spec)

    lowered = spec.lower()
    matches = [
        (index, device) for index, device in outputs if lowered in device["name"].lower()
    ]
    if not matches:
        print(f"没有匹配 '{spec}' 的输出设备。可用输出设备：", file=sys.stderr)
        for index, device in outputs:
            print(f"  [{index}] {device['name']}", file=sys.stderr)
        raise SystemExit(2)
    return matches[0][0]


def load_pack(pack_dir: Path) -> dict:
    manifest_path = pack_dir / "pack_manifest.json"
    if not manifest_path.exists():
        raise SystemExit(
            f"未找到 {manifest_path}\n请先运行 Backend/scripts/prepare_acceptance_playback_pack.py"
        )
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def select_items(manifest: dict, only: list[str], section: str | None) -> list[dict]:
    items = manifest["items"]
    if only:
        wanted = {code.strip().upper() for code in only}
        items = [item for item in items if item["item"].upper() in wanted]
    if section:
        wanted_sections = {value.strip().upper() for value in section.split(",")}
        items = [item for item in items if item["section"].upper() in wanted_sections]
    return items


def describe(item: dict) -> str:
    expectation = (
        item.get("expected_pitch")
        or item.get("expected_chord")
        or (" -> ".join(item["expected_progression"]) if item.get("expected_progression") else "—")
    )
    extra = ""
    if item.get("expected_hz") is not None:
        extra = f" ({item['expected_hz']} Hz)"
    if item.get("expected_cents_offset") is not None:
        extra += f" {item['expected_cents_offset']:+d} cents"
    return f"{item['item']:6s} [{item['section']}] {item['label']}  → 期望 {expectation}{extra}"


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--pack-dir", default="experiments/generated/acceptance_playback_pack")
    parser.add_argument("--device", default=None, help="输出设备索引或名称片段")
    parser.add_argument("--only", nargs="*", default=None, help="只播放这些条目编号，如 G01 C01")
    parser.add_argument("--section", default=None, help="只播放这些分区，如 C,E,D")
    parser.add_argument("--countdown", type=float, default=2.0, help="每条播放前的提示秒数")
    parser.add_argument("--gap", type=float, default=2.5, help="每条播放后的观察间隔秒数")
    parser.add_argument("--repeat", type=int, default=1, help="每条重复次数")
    parser.add_argument("--list", action="store_true", help="只列出素材，不播放")
    args = parser.parse_args()

    pack_dir = Path(args.pack_dir)
    manifest = load_pack(pack_dir)
    items = select_items(manifest, args.only or [], args.section)

    if not items:
        raise SystemExit("没有选中任何条目，请检查 --only / --section")

    if args.list:
        print(f"素材包: {pack_dir}  (采样率 {manifest['sample_rate']} Hz)")
        for item in items:
            print("  " + describe(item))
            print(f"        file: {item['file']}")
            print(f"        证据等级: {item['evidence_class']} | {item['notes']}")
        if manifest.get("unavailable"):
            print("\n素材缺口:")
            for gap in manifest["unavailable"]:
                print(f"  - {gap}")
        return 0

    import sounddevice as sd
    import numpy as np

    devices = [dict(device) for device in sd.query_devices()]
    device_index = resolve_device(args.device, devices)
    device_name = devices[device_index]["name"] if device_index is not None else "default"
    channels = min(2, max(1, devices[device_index]["max_output_channels"]))

    print(f"输出设备: [{device_index}] {device_name}")
    print(f"共 {len(items)} 条，每条重复 {args.repeat} 次。按 Ctrl+C 中止。\n")

    try:
        for position, item in enumerate(items, start=1):
            audio_path = pack_dir / item["file"]
            data, sample_rate = sf.read(str(audio_path), dtype="float32", always_2d=True)
            mono = data.mean(axis=1)
            if channels > 1:
                mono = np.repeat(mono[:, None], channels, axis=1)

            for attempt in range(1, args.repeat + 1):
                print(f"[{position}/{len(items)}] {describe(item)}")
                if args.repeat > 1:
                    print(f"        第 {attempt}/{args.repeat} 次")
                print(f"        {item['notes']}")
                for remaining in range(int(args.countdown), 0, -1):
                    print(f"        {remaining} ...", end="\r", flush=True)
                    time.sleep(1.0)
                print("        ▶ 播放中" + " " * 20)
                sd.play(mono, sample_rate, device=device_index)
                sd.wait()
                print("        ■ 结束，请记录观察值" + " " * 10)
                if args.gap > 0:
                    time.sleep(args.gap)
            print()
    except KeyboardInterrupt:
        print("\n已中止。")
        return 130

    print("素材包播放完毕。")
    if manifest.get("unavailable"):
        print("\n提醒：以下条目没有素材，请在验收表中如实写 BLOCKED 或用替代音源并标注:")
        for gap in manifest["unavailable"]:
            print(f"  - {gap}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
