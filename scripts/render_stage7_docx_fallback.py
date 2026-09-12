"""Render the generated DOCX through a read-back PDF fallback for visual QA.

The primary documents workflow tries the bundled ``render_docx.py`` first.
On machines without Word or LibreOffice, this fallback reads the saved DOCX
package (not the source Markdown), lays its paragraphs/tables/images out with
ReportLab, and produces a page-faithful content proof for manual inspection.
It is not a substitute for a final school-template render in Microsoft Word.
"""

from __future__ import annotations

import argparse
from html import escape
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.document import Document as DocxDocument
from docx.oxml.ns import qn
from docx.table import Table as DocxTable
from docx.text.paragraph import Paragraph as DocxParagraph
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


BLUE = colors.HexColor("#126E9A")
INK = colors.HexColor("#1F2937")
MUTED = colors.HexColor("#5B6573")
PALE = colors.HexColor("#EAF5FB")
GRID = colors.HexColor("#B8C4CC")


def iter_blocks(document: DocxDocument):
    parent = document.element.body
    for child in parent.iterchildren():
        if child.tag == qn("w:p"):
            yield DocxParagraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield DocxTable(child, document)


def page_break_count(paragraph: DocxParagraph) -> int:
    return len(paragraph._p.xpath(".//w:br[@w:type='page']"))


def paragraph_images(document: DocxDocument, paragraph: DocxParagraph) -> list[bytes]:
    blobs: list[bytes] = []
    for blip in paragraph._p.xpath(".//a:blip"):
        relation_id = blip.get(qn("r:embed"))
        if relation_id and relation_id in document.part.related_parts:
            blobs.append(document.part.related_parts[relation_id].blob)
    return blobs


def make_styles():
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    styles = getSampleStyleSheet()
    return {
        "Normal": ParagraphStyle(
            "CNNormal", parent=styles["BodyText"], fontName="STSong-Light",
            fontSize=9.5, leading=15, textColor=INK, alignment=TA_JUSTIFY,
            firstLineIndent=2 * 9.5, spaceAfter=6,
        ),
        "Title": ParagraphStyle(
            "CNTitle", parent=styles["Title"], fontName="STSong-Light",
            fontSize=24, leading=33, textColor=INK, alignment=TA_LEFT,
            spaceBefore=8, spaceAfter=18,
        ),
        "Heading 1": ParagraphStyle(
            "CNH1", parent=styles["Heading1"], fontName="STSong-Light",
            fontSize=16, leading=23, textColor=BLUE, spaceBefore=14, spaceAfter=8,
        ),
        "Heading 2": ParagraphStyle(
            "CNH2", parent=styles["Heading2"], fontName="STSong-Light",
            fontSize=13, leading=19, textColor=INK, spaceBefore=10, spaceAfter=6,
        ),
        "Heading 3": ParagraphStyle(
            "CNH3", parent=styles["Heading3"], fontName="STSong-Light",
            fontSize=11.5, leading=17, textColor=INK, spaceBefore=8, spaceAfter=4,
        ),
        "Evidence Note": ParagraphStyle(
            "CNEvidence", parent=styles["BodyText"], fontName="STSong-Light",
            fontSize=8.8, leading=13.5, textColor=MUTED, leftIndent=0.5 * cm,
            rightIndent=0.5 * cm, borderColor=BLUE, borderWidth=0.5,
            borderPadding=7, backColor=PALE, spaceBefore=6, spaceAfter=8,
        ),
        "Code Block": ParagraphStyle(
            "CNCode", parent=styles["Code"], fontName="STSong-Light",
            fontSize=7.8, leading=11, textColor=INK, leftIndent=0.35 * cm,
            rightIndent=0.35 * cm, borderColor=GRID, borderWidth=0.5,
            borderPadding=6, backColor=colors.HexColor("#F5F7F9"), spaceAfter=6,
        ),
        "List": ParagraphStyle(
            "CNList", parent=styles["BodyText"], fontName="STSong-Light",
            fontSize=9.5, leading=15, textColor=INK, leftIndent=0.75 * cm,
            firstLineIndent=-0.45 * cm, bulletIndent=0.3 * cm, spaceAfter=3,
        ),
        "Caption": ParagraphStyle(
            "CNCaption", parent=styles["BodyText"], fontName="STSong-Light",
            fontSize=8.5, leading=12, textColor=MUTED, alignment=TA_CENTER,
            spaceBefore=2, spaceAfter=8,
        ),
    }


def text_flow(paragraph: DocxParagraph, styles) -> Paragraph | None:
    text = paragraph.text.strip()
    if not text:
        return None
    style_name = paragraph.style.name if paragraph.style is not None else "Normal"
    safe = escape(text).replace("\n", "<br/>")
    if style_name.startswith("List Bullet"):
        return Paragraph(f"• {safe}", styles["List"])
    if style_name.startswith("List Number"):
        return Paragraph(f"— {safe}", styles["List"])
    style = styles.get(style_name, styles["Normal"])
    return Paragraph(safe, style)


def table_flow(docx_table: DocxTable, styles) -> Table:
    data = []
    for row in docx_table.rows:
        data.append([Paragraph(escape(cell.text).replace("\n", "<br/>"), styles["Normal"]) for cell in row.cells])
    columns = max((len(row) for row in data), default=1)
    available = A4[0] - 4.9 * cm
    table = Table(data, colWidths=[available / columns] * columns, repeatRows=1 if len(data) > 2 else 0)
    commands = [
        ("GRID", (0, 0), (-1, -1), 0.5, GRID),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    if len(data) > 2:
        commands.extend((("BACKGROUND", (0, 0), (-1, 0), BLUE), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)))
    table.setStyle(TableStyle(commands))
    return table


def image_flow(blob: bytes, max_width=15.2 * cm, max_height=17.0 * cm) -> Image:
    image = Image(BytesIO(blob))
    scale = min(max_width / image.imageWidth, max_height / image.imageHeight, 1.0)
    image.drawWidth = image.imageWidth * scale
    image.drawHeight = image.imageHeight * scale
    image.hAlign = "CENTER"
    return image


def draw_header_footer(canvas, doc) -> None:
    if doc.page > 1:
        canvas.saveState()
        canvas.setFont("STSong-Light", 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(2.6 * cm, A4[1] - 1.25 * cm, "SMARTTUNER")
        canvas.drawRightString(A4[0] - 2.3 * cm, A4[1] - 1.25 * cm, "毕业论文内容稿")
        canvas.setStrokeColor(BLUE)
        canvas.setLineWidth(0.7)
        canvas.line(2.6 * cm, A4[1] - 1.38 * cm, A4[0] - 2.3 * cm, A4[1] - 1.38 * cm)
        canvas.drawCentredString(A4[0] / 2, 1.15 * cm, f"SMARTTUNER  ·  {doc.page}")
        canvas.restoreState()


def render(input_path: Path, output_path: Path) -> None:
    document = Document(input_path)
    styles = make_styles()
    story = []
    for block in iter_blocks(document):
        if isinstance(block, DocxParagraph):
            images = paragraph_images(document, block)
            flow = text_flow(block, styles)
            if flow is not None:
                story.append(flow)
            for blob in images:
                story.extend((Spacer(1, 4), image_flow(blob), Spacer(1, 5)))
            for _ in range(page_break_count(block)):
                story.append(PageBreak())
        else:
            story.extend((Spacer(1, 5), table_flow(block, styles), Spacer(1, 8)))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    pdf = SimpleDocTemplate(
        str(output_path), pagesize=A4,
        leftMargin=2.6 * cm, rightMargin=2.3 * cm,
        topMargin=2.0 * cm, bottomMargin=1.8 * cm,
        title="SmartTuner 毕业论文内容稿 QA proof",
        author="[学生姓名]",
    )
    pdf.build(story, onFirstPage=draw_header_footer, onLaterPages=draw_header_footer)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    render(args.input, args.output)
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
