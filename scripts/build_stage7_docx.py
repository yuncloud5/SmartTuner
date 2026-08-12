"""Build the editable Stage 7 thesis content draft as a polished DOCX.

The generated file deliberately keeps identity fields as placeholders and
copies only evidence-backed text/figures from the repository.  The script is a
reproducible artifact builder; the school-specific template remains a later
formatting step once the user provides it.
"""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "thesis" / "SMARTTUNER_THESIS_DRAFT.md"
OUTPUT = ROOT / "deliverables" / "SmartTuner_毕业论文内容稿.docx"
BLUE = "126E9A"
LIGHT_BLUE = "EAF5FB"
INK = "1F2937"
MUTED = "5B6573"
GRID = "B8C4CC"


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, *, top=90, start=100, bottom=90, end=100) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for edge, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        tag = "w:" + edge
        node = tc_mar.find(qn(tag))
        if node is None:
            node = OxmlElement(tag)
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_borders(table, color=GRID, size="6") -> None:
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.first_child_found_in("w:tblBorders")
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = "w:" + edge
        node = borders.find(qn(tag))
        if node is None:
            node = OxmlElement(tag)
            borders.append(node)
        node.set(qn("w:val"), "single")
        node.set(qn("w:sz"), size)
        node.set(qn("w:color"), color)


def add_field(paragraph, instruction: str, placeholder: str = "") -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = instruction
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = placeholder
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend((begin, instr, separate, text, end))


def set_run_font(run, *, latin="Calibri", east_asia="宋体", size=None, color=None, bold=None) -> None:
    run.font.name = latin
    run._element.rPr.rFonts.set(qn("w:eastAsia"), east_asia)
    if size is not None:
        run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(color)
    if bold is not None:
        run.bold = bold


def configure_styles(document: Document) -> None:
    styles = document.styles
    normal = styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor.from_string(INK)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    normal.paragraph_format.space_after = Pt(7)
    normal.paragraph_format.first_line_indent = Cm(0.74)

    for name, size, before, after, color in (
        ("Title", 26, 0, 14, INK),
        ("Heading 1", 16, 18, 10, BLUE),
        ("Heading 2", 13, 12, 6, INK),
        ("Heading 3", 11.5, 9, 4, INK),
    ):
        style = styles[name]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.first_line_indent = Cm(0)

    caption = styles["Caption"]
    caption.font.name = "Calibri"
    caption._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    caption.font.size = Pt(9)
    caption.font.color.rgb = RGBColor.from_string(MUTED)
    caption.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.space_before = Pt(4)
    caption.paragraph_format.space_after = Pt(9)

    if "Evidence Note" not in styles:
        style = styles.add_style("Evidence Note", WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = styles["Normal"]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
        style.font.size = Pt(9.5)
        style.font.color.rgb = RGBColor.from_string(MUTED)
        style.paragraph_format.first_line_indent = Cm(0)
        style.paragraph_format.left_indent = Cm(0.5)
        style.paragraph_format.right_indent = Cm(0.5)
        style.paragraph_format.space_before = Pt(5)
        style.paragraph_format.space_after = Pt(7)

    if "Code Block" not in styles:
        style = styles.add_style("Code Block", WD_STYLE_TYPE.PARAGRAPH)
        style.font.name = "Consolas"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "等线")
        style.font.size = Pt(8.5)
        style.font.color.rgb = RGBColor.from_string(INK)
        style.paragraph_format.first_line_indent = Cm(0)
        style.paragraph_format.left_indent = Cm(0.45)
        style.paragraph_format.right_indent = Cm(0.45)
        style.paragraph_format.space_after = Pt(0)


def configure_document(document: Document) -> None:
    section = document.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.5)
    section.bottom_margin = Cm(2.3)
    section.left_margin = Cm(2.6)
    section.right_margin = Cm(2.3)
    section.header_distance = Cm(1.1)
    section.footer_distance = Cm(1.0)
    section.different_first_page_header_footer = True

    header = section.header
    table = header.add_table(rows=1, cols=2, width=Cm(16.1))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.columns[0].width = Cm(10.5)
    table.columns[1].width = Cm(5.6)
    left, right = table.rows[0].cells
    left.text = "SMARTTUNER"
    right.text = "毕业论文内容稿"
    for cell in (left, right):
        set_cell_margins(cell, top=0, bottom=35, start=0, end=0)
        for run in cell.paragraphs[0].runs:
            set_run_font(run, east_asia="等线", size=8.5, color=MUTED, bold=True)
    right.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_table_borders(table, color=BLUE, size="8")

    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run("SMARTTUNER  ·  ")
    set_run_font(run, east_asia="等线", size=8.5, color=MUTED)
    add_field(p, "PAGE", "1")

    settings = document.settings._element
    update = OxmlElement("w:updateFields")
    update.set(qn("w:val"), "true")
    settings.append(update)
    do_not_compress = OxmlElement("w:doNotAutoCompressPictures")
    settings.append(do_not_compress)


def add_cover(document: Document) -> None:
    p = document.add_paragraph()
    p.paragraph_format.space_after = Pt(24)
    run = p.add_run("SMARTTUNER  /  毕业设计")
    set_run_font(run, east_asia="等线", size=10, color=BLUE, bold=True)

    title = document.add_paragraph()
    title.paragraph_format.space_before = Pt(52)
    title.paragraph_format.space_after = Pt(18)
    title.paragraph_format.keep_with_next = True
    run = title.add_run("SmartTuner\n智能乐器辅助系统的设计、实现与实验评估")
    set_run_font(run, east_asia="黑体", size=25, color=INK, bold=True)

    subtitle = document.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(38)
    run = subtitle.add_run("毕业论文内容稿  ·  可编辑版本")
    set_run_font(run, east_asia="等线", size=12, color=BLUE, bold=True)

    info = document.add_table(rows=6, cols=2)
    info.alignment = WD_TABLE_ALIGNMENT.LEFT
    info.autofit = False
    info.columns[0].width = Cm(3.6)
    info.columns[1].width = Cm(11.8)
    fields = (
        ("学校 / 学院", "[学校名称]  /  [学院名称]"),
        ("专业 / 班级", "[专业名称]  /  [班级]"),
        ("学生 / 学号", "[学生姓名]  /  [学号]"),
        ("指导教师", "[指导教师]  /  [职称]"),
        ("提交日期", "[YYYY 年 MM 月]"),
        ("文档状态", "内容与证据已整理；学校格式和最终实机验收待补"),
    )
    for row, (label, value) in zip(info.rows, fields):
        row.height = Cm(0.9)
        row.cells[0].text = label
        row.cells[1].text = value
        set_cell_shading(row.cells[0], LIGHT_BLUE)
        for index, cell in enumerate(row.cells):
            set_cell_margins(cell, top=85, bottom=85, start=100, end=100)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            for run in cell.paragraphs[0].runs:
                set_run_font(
                    run,
                    east_asia="等线" if index == 0 else "宋体",
                    size=9.5,
                    color=INK,
                    bold=index == 0,
                )
    set_table_borders(info, color=GRID, size="6")

    note = document.add_paragraph(style="Evidence Note")
    note.paragraph_format.space_before = Pt(34)
    run = note.add_run(
        "证据边界：本文保留公开样本与实时延迟的未达标结果；"
        "Chrome、Edge、麦克风、真实乐器与最终视频仍以人工验收表为准。"
    )
    set_run_font(run, east_asia="宋体", size=9.5, color=MUTED)

    document.add_page_break()


def add_toc(document: Document) -> None:
    heading = document.add_paragraph("目录", style="Title")
    heading.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p = document.add_paragraph()
    add_field(p, 'TOC \\o "1-3" \\h \\z \\u', "打开 Word 后右键更新域以生成目录")
    p.paragraph_format.space_after = Pt(12)
    note = document.add_paragraph(style="Evidence Note")
    note.add_run("若目录未自动显示，请在 Word 中按 Ctrl+A，再按 F9 更新全部域。")
    document.add_page_break()


LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


def clean_inline(text: str) -> str:
    text = LINK_RE.sub(lambda match: match.group(1), text)
    text = text.replace("**", "").replace("`", "")
    return text.strip()


def add_body_paragraph(document: Document, text: str, style: str | None = None) -> None:
    p = document.add_paragraph(style=style)
    p.add_run(clean_inline(text))


def add_markdown_table(document: Document, lines: list[str]) -> None:
    rows = []
    for line in lines:
        values = [clean_inline(value.strip()) for value in line.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{3,}:?", value.replace(" ", "")) for value in values):
            continue
        rows.append(values)
    if not rows:
        return
    columns = max(len(row) for row in rows)
    table = document.add_table(rows=len(rows), cols=columns)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    table.style = "Table Grid"
    for row_index, values in enumerate(rows):
        for column_index in range(columns):
            cell = table.cell(row_index, column_index)
            cell.text = values[column_index] if column_index < len(values) else ""
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell)
            if row_index == 0:
                set_cell_shading(cell, BLUE)
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.first_line_indent = Cm(0)
                paragraph.paragraph_format.space_after = Pt(0)
                for run in paragraph.runs:
                    set_run_font(
                        run,
                        east_asia="等线" if row_index == 0 else "宋体",
                        size=8.5 if columns >= 4 else 9,
                        color="FFFFFF" if row_index == 0 else INK,
                        bold=row_index == 0,
                    )
    set_table_borders(table)
    document.add_paragraph().paragraph_format.space_after = Pt(2)


def add_figure(document: Document, relative_path: str, caption: str, width_cm: float = 14.8) -> None:
    path = ROOT / relative_path
    if not path.is_file():
        raise FileNotFoundError(path)
    p = document.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(5)
    run = p.add_run()
    run.add_picture(str(path), width=Cm(width_cm))
    cap = document.add_paragraph(caption, style="Caption")
    cap.paragraph_format.keep_with_next = False


def parse_markdown(document: Document) -> None:
    lines = SOURCE.read_text(encoding="utf-8").splitlines()
    index = 0
    in_code = False
    code_lines: list[str] = []
    skipped_title = False
    figure_triggers = {
        "Iowa 33 条样本 accuracy": [
            ("docs/experiments/stage4/piano-evaluation/piano_accuracy_by_register.png", "图 7-1  Iowa 钢琴各音区识别准确率", 14.2),
            ("docs/experiments/stage4/piano-evaluation/piano_cents_error.png", "图 7-2  Iowa 钢琴音分误差分布", 14.2),
        ],
        "GuitarSet development Macro-F1": [
            ("docs/experiments/stage4/evaluation/dataset_comparison.png", "图 7-3  三个和弦数据集合的指标对比", 14.2),
            ("docs/experiments/stage4/evaluation/confusion_guitarset-test.png", "图 7-4  GuitarSet 跨演奏者测试混淆矩阵", 14.8),
        ],
        "Isolated 片段加确定性白噪声": [
            ("docs/experiments/stage4/isolated-holdout-ablations/noise_robustness.png", "图 7-5  确定性白噪声消融", 14.2),
            ("docs/experiments/stage4/isolated-holdout-ablations/stability_latency.png", "图 7-6  hop、抖动与首次稳定延迟", 14.2),
        ],
    }

    while index < len(lines):
        raw = lines[index]
        stripped = raw.strip()
        if stripped.startswith("```"):
            if in_code:
                p = document.add_paragraph(style="Code Block")
                p.add_run("\n".join(code_lines))
                code_lines = []
                in_code = False
            else:
                in_code = True
            index += 1
            continue
        if in_code:
            code_lines.append(raw)
            index += 1
            continue
        if not stripped:
            index += 1
            continue
        if stripped.startswith("# ") and not skipped_title:
            skipped_title = True
            index += 1
            continue
        if stripped.startswith("> "):
            add_body_paragraph(document, stripped[2:], "Evidence Note")
            index += 1
            continue
        heading_match = re.match(r"^(#{1,3})\s+(.+)$", stripped)
        if heading_match:
            level = len(heading_match.group(1))
            text = clean_inline(heading_match.group(2))
            if level == 2 and re.match(r"第\s*\d+\s*章", text):
                if len(document.paragraphs) > 5:
                    document.add_page_break()
            document.add_paragraph(text, style=f"Heading {min(level - 1 if level > 1 else 1, 3)}")
            index += 1
            continue
        if stripped.startswith("|") and index + 1 < len(lines) and lines[index + 1].lstrip().startswith("|"):
            table_lines = [stripped]
            index += 1
            while index < len(lines) and lines[index].strip().startswith("|"):
                table_lines.append(lines[index].strip())
                index += 1
            add_markdown_table(document, table_lines)
            continue
        if re.match(r"^\d+\.\s+", stripped):
            text = re.sub(r"^\d+\.\s+", "", stripped)
            p = document.add_paragraph(style="List Number")
            p.paragraph_format.first_line_indent = Cm(0)
            p.add_run(clean_inline(text))
            index += 1
            continue
        if stripped.startswith("- "):
            p = document.add_paragraph(style="List Bullet")
            p.paragraph_format.first_line_indent = Cm(0)
            p.add_run(clean_inline(stripped[2:]))
            index += 1
            continue

        paragraph_lines = [stripped]
        index += 1
        while index < len(lines):
            nxt = lines[index].strip()
            if not nxt or nxt.startswith(("#", ">", "```", "|", "- ")) or re.match(r"^\d+\.\s+", nxt):
                break
            paragraph_lines.append(nxt)
            index += 1
        text = " ".join(paragraph_lines)
        add_body_paragraph(document, text)
        for prefix, figures in figure_triggers.items():
            if clean_inline(text).startswith(prefix):
                for relative_path, caption, width_cm in figures:
                    add_figure(document, relative_path, caption, width_cm)


def add_back_matter(document: Document) -> None:
    document.add_page_break()
    document.add_paragraph("附录 A：证据状态说明", style="Heading 1")
    table = document.add_table(rows=1, cols=3)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    headers = ("状态", "含义", "当前例子")
    for index, header in enumerate(headers):
        table.cell(0, index).text = header
        set_cell_shading(table.cell(0, index), BLUE)
    rows = (
        ("PASS", "在标明的证据范围内达到门槛", "Stage 6 L3 持续运行；Isolated 固定测试"),
        ("FAIL", "已有固定数据证明未达到目标", "Iowa 钢琴、GuitarSet 跨演奏者、首次 stable P95"),
        ("PENDING", "必须由真实浏览器或设备补齐", "Chrome/Edge、20 次启停、真实设备视频"),
    )
    for values in rows:
        cells = table.add_row().cells
        for index, value in enumerate(values):
            cells[index].text = value
    for row_index, row in enumerate(table.rows):
        for cell in row.cells:
            set_cell_margins(cell)
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.first_line_indent = Cm(0)
                for run in paragraph.runs:
                    set_run_font(
                        run,
                        east_asia="等线" if row_index == 0 else "宋体",
                        size=9,
                        color="FFFFFF" if row_index == 0 else INK,
                        bold=row_index == 0,
                    )
    set_table_borders(table)

    document.add_paragraph("附录 B：定稿前占位字段", style="Heading 1")
    for item in (
        "[学校名称]、[学院名称]、[专业名称]、[班级]",
        "[学生姓名]、[学号]、[指导教师]、[职称]",
        "学校论文模板、声明、页眉页脚和参考文献格式",
        "最终 Chrome/Edge、麦克风、乐器、视频与验收表",
    ):
        p = document.add_paragraph(style="List Bullet")
        p.paragraph_format.first_line_indent = Cm(0)
        p.add_run(item)


def build() -> Path:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    document = Document()
    document.core_properties.title = "SmartTuner 智能乐器辅助系统的设计、实现与实验评估"
    document.core_properties.subject = "毕业论文内容稿"
    document.core_properties.author = "[学生姓名]"
    document.core_properties.keywords = "SmartTuner, YIN, 色度特征, 和弦识别, WebSocket"
    configure_styles(document)
    configure_document(document)
    add_cover(document)
    add_toc(document)
    parse_markdown(document)
    add_back_matter(document)
    document.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build())
