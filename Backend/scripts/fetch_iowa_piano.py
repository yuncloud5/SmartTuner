"""Fetch, verify, and losslessly transcode the pinned Iowa piano subset."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
from urllib.request import urlopen

import soundfile as sf

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from scripts.iowa_piano_samples import (  # noqa: E402
    DATASET_ID,
    LICENSE,
    SAMPLES,
    SOURCE_PAGE_URL,
    IowaPianoSample,
    source_url,
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_source(path: Path, sample: IowaPianoSample) -> None:
    """Reject partial or silently changed upstream files before decoding."""
    if not path.is_file() or path.stat().st_size != sample.size_bytes:
        raise ValueError(f"size mismatch for {sample.filename}")
    actual = _sha256(path)
    if actual != sample.sha256:
        raise ValueError(f"SHA-256 mismatch for {sample.filename}: {actual}")


def _download(sample: IowaPianoSample, target: Path) -> None:
    temporary = target.with_suffix(target.suffix + ".part")
    temporary.unlink(missing_ok=True)
    try:
        with urlopen(source_url(sample), timeout=90) as response, temporary.open(
            "xb"
        ) as handle:
            shutil.copyfileobj(response, handle)
        validate_source(temporary, sample)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def fetch(root: Path, overwrite: bool = False) -> dict[str, object]:
    """Materialize only the pinned files and deterministic PCM-16 FLAC copies."""
    source_directory = root / "source"
    audio_directory = root / "audio"
    source_directory.mkdir(parents=True, exist_ok=True)
    audio_directory.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, object]] = []
    for sample in SAMPLES:
        source_path = source_directory / sample.filename
        try:
            validate_source(source_path, sample)
        except ValueError:
            if source_path.exists() and not overwrite:
                raise
            _download(sample, source_path)
            validate_source(source_path, sample)

        flac_path = audio_directory / f"{source_path.stem}.flac"
        audio, sample_rate = sf.read(source_path, dtype="float32", always_2d=True)
        sf.write(flac_path, audio, sample_rate, format="FLAC", subtype="PCM_16")
        records.append(
            {
                "filename": sample.filename,
                "label": sample.label,
                "dynamic": sample.dynamic,
                "source_size_bytes": sample.size_bytes,
                "source_sha256": sample.sha256,
                "derived_flac": flac_path.relative_to(root).as_posix(),
                "derived_flac_sha256": _sha256(flac_path),
                "sample_rate": sample_rate,
                "channels": int(audio.shape[1]),
                "frames": int(audio.shape[0]),
            }
        )

    metadata = {
        "schema_version": "smarttuner-public-dataset-v1",
        "dataset_id": DATASET_ID,
        "source_page_url": SOURCE_PAGE_URL,
        "license": LICENSE,
        "selection": (
            "Fixed 33-file coverage subset: 11 pp, 11 mf, and 11 ff files "
            "spanning piano low, middle, and high registers."
        ),
        "source_recording": (
            "Steinway & Sons model B, Evan Mazunik, November 2001, stereo "
            "16-bit/44.1 kHz, non-anechoic."
        ),
        "samples": records,
    }
    (root / "dataset_metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return metadata


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="replace only a corrupt pinned source file; valid files are reused",
    )
    return parser


def main() -> int:
    args = _parser().parse_args()
    metadata = fetch(args.output.resolve(), overwrite=args.overwrite)
    print(json.dumps({"dataset_id": metadata["dataset_id"], "samples": len(SAMPLES)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
