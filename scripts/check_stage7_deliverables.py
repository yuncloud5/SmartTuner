"""Validate Stage 7 document presence, packages, links, and key evidence facts."""

from __future__ import annotations

import hashlib
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from docx import Document


ROOT = Path(__file__).resolve().parents[1]
DOCX = ROOT / "deliverables" / "SmartTuner_毕业论文内容稿.docx"
PPTX = ROOT / "deliverables" / "SmartTuner_毕业设计答辩.pptx"
MANIFEST = ROOT / "deliverables" / "README.md"
KEY_FACTS = ("0.4848", "11.30", "0.9650", "0.6102", "656.0", "600.094", "1942/1942")
REQUIRED = (
    "docs/DELIVERABLES_INDEX.md",
    "docs/thesis/SMARTTUNER_THESIS_DRAFT.md",
    "docs/thesis/SYSTEM_REQUIREMENTS.md",
    "docs/thesis/SYSTEM_ARCHITECTURE.md",
    "docs/thesis/ALGORITHM_DESIGN.md",
    "docs/API_REFERENCE.md",
    "docs/TEST_AND_EVALUATION_REPORT.md",
    "docs/KNOWN_ISSUES_AND_FUTURE_WORK.md",
    "docs/defense/DEFENSE_SCRIPT.md",
    "docs/defense/DEMO_SCRIPT.md",
    "docs/defense/DEMO_STORYBOARD.md",
    "docs/defense/FINAL_DEMO_CHECKLIST.md",
    "docs/defense/VIDEO_EVIDENCE_LEDGER.csv",
    "deliverables/SmartTuner_毕业论文内容稿.docx",
    "deliverables/SmartTuner_毕业设计答辩.pptx",
    "deliverables/README.md",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def xml_text(blob: bytes) -> str:
    root = ET.fromstring(blob)
    return " ".join(node.text or "" for node in root.iter() if node.tag.endswith("}t"))


def main() -> int:
    failures: list[str] = []
    for relative in REQUIRED:
        if not (ROOT / relative).is_file():
            failures.append(f"missing required deliverable: {relative}")

    markdown_files = list((ROOT / "docs").rglob("*.md")) + [MANIFEST]
    link_pattern = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
    for file in markdown_files:
        text = file.read_text(encoding="utf-8")
        for target in link_pattern.findall(text):
            if re.match(r"^(https?://|mailto:|#)", target):
                continue
            clean = target.split("#", 1)[0]
            if clean and not (file.parent / clean).resolve().exists():
                failures.append(f"broken link: {file.relative_to(ROOT)} -> {target}")

    fact_files = (
        ROOT / "docs" / "thesis" / "SMARTTUNER_THESIS_DRAFT.md",
        ROOT / "docs" / "TEST_AND_EVALUATION_REPORT.md",
        ROOT / "docs" / "defense" / "DEFENSE_SCRIPT.md",
    )
    for file in fact_files:
        text = file.read_text(encoding="utf-8")
        for fact in KEY_FACTS:
            if fact not in text:
                failures.append(f"{file.relative_to(ROOT)} missing key fact {fact}")

    if DOCX.is_file():
        document = Document(DOCX)
        docx_text = "\n".join(paragraph.text for paragraph in document.paragraphs)
        for table in document.tables:
            docx_text += "\n" + "\n".join(cell.text for row in table.rows for cell in row.cells)
        for fact in KEY_FACTS:
            if fact not in docx_text:
                failures.append(f"DOCX missing key fact {fact}")
        if len(document.paragraphs) < 120 or len(document.inline_shapes) != 6:
            failures.append(
                f"unexpected DOCX structure: {len(document.paragraphs)} paragraphs, "
                f"{len(document.inline_shapes)} inline shapes"
            )

    if PPTX.is_file():
        try:
            with ZipFile(PPTX) as archive:
                if archive.testzip() is not None:
                    failures.append("PPTX CRC validation failed")
                slide_names = sorted(
                    name for name in archive.namelist()
                    if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)
                )
                note_names = sorted(
                    name for name in archive.namelist()
                    if re.fullmatch(r"ppt/notesSlides/notesSlide\d+\.xml", name)
                )
                if len(slide_names) != 13 or len(note_names) != 13:
                    failures.append(f"unexpected PPTX structure: {len(slide_names)} slides, {len(note_names)} notes")
                deck_text = "\n".join(xml_text(archive.read(name)) for name in slide_names)
                notes_text = "\n".join(xml_text(archive.read(name)) for name in note_names)
                for fact in KEY_FACTS:
                    if fact not in deck_text and fact not in notes_text:
                        failures.append(f"PPTX missing key fact {fact}")
                if notes_text.count("[Sources]") != 13 or notes_text.count("[/Sources]") != 13:
                    failures.append("not every PPTX slide has a complete [Sources] block")
        except (BadZipFile, ET.ParseError) as exc:
            failures.append(f"invalid PPTX package: {exc}")

    if MANIFEST.is_file() and DOCX.is_file() and PPTX.is_file():
        manifest_text = MANIFEST.read_text(encoding="utf-8")
        for path in (DOCX, PPTX):
            digest = sha256(path)
            if digest not in manifest_text:
                failures.append(f"manifest SHA mismatch for {path.name}: {digest}")

    tracked_video = list((ROOT / "deliverables").glob("*.mp4"))
    if tracked_video:
        failures.append("unexpected MP4 before final real-device acceptance")

    if failures:
        print("Stage 7 deliverables: FAIL")
        for failure in failures:
            print(f"- {failure}")
        return 1
    print("Stage 7 deliverables: PASS")
    print("- required files: present")
    print("- local Markdown links: valid")
    print("- DOCX: facts and structure valid")
    print("- PPTX: 13 slides, 13 source-note blocks, facts and package valid")
    print("- artifact hashes: match manifest")
    print("- real-device MP4: correctly absent pending final acceptance")
    return 0


if __name__ == "__main__":
    sys.exit(main())
