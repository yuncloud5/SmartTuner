"""Check Artifact Tool layout exports for slide overflow and unreadable autofit."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("qa_dir", type=Path)
    parser.add_argument("--min-autofit-scale", type=float, default=0.60)
    args = parser.parse_args()

    failures: list[str] = []
    files = sorted(args.qa_dir.glob("slide-*.layout.json"))
    if not files:
        failures.append("no layout JSON files found")

    for file in files:
        payload = json.loads(file.read_text(encoding="utf-8"))
        frame = payload["slide"]["frame"]
        width = float(frame["width"])
        height = float(frame["height"])
        for element in payload.get("elements", []):
            bbox = element.get("bbox")
            name = element.get("name", element.get("id", "<unnamed>"))
            if bbox and len(bbox) == 4:
                left, top, box_width, box_height = map(float, bbox)
                if left < -0.5 or top < -0.5 or left + box_width > width + 0.5 or top + box_height > height + 0.5:
                    failures.append(f"{file.name}: {name} outside slide: {bbox}")
            style = element.get("resolvedTextStyle") or {}
            scale = style.get("autoFitScale")
            if scale is not None and float(scale) < args.min_autofit_scale:
                failures.append(f"{file.name}: {name} autoFitScale={scale}")

    if failures:
        print("Stage 7 PPT layout: FAIL")
        print("\n".join(f"- {failure}" for failure in failures))
        return 1
    print(f"Stage 7 PPT layout: PASS ({len(files)} slides, no overflow, autofit >= {args.min_autofit_scale:.2f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
