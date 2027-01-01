from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)

from src.pdf_fonts import font_for_pdf_text


def available_export_path(directory: Path, stem: str, suffix: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    if not suffix.startswith("."):
        suffix = f".{suffix}"
    candidate = directory / f"{stem}{suffix}"
    version = 2
    while candidate.exists():
        candidate = directory / f"{stem}-{version}{suffix}"
        version += 1
    return candidate


def markdown_export(markdown: str, destination: Path) -> Path:
    destination.write_text(markdown, encoding="utf-8")
    return destination


def docx_export(title: str, markdown: str, destination: Path) -> Path:
    document = Document()
    document.core_properties.title = title
    document.add_heading(title, level=0)
    for block in markdown.split("\n\n"):
        text = block.strip()
        if not text:
            continue
        if text.startswith("#"):
            level = min(len(text.split()[0]), 3)
            document.add_heading(text.lstrip("#").strip(), level=level)
        elif text.startswith("- "):
            for item in text.splitlines():
                document.add_paragraph(item[2:].strip(), style="List Bullet")
        else:
            document.add_paragraph(text)
    document.save(destination)
    return destination


def pdf_export(title: str, markdown: str, destination: Path) -> Path:
    full_text = f"{title}\n{markdown}"
    font_name = font_for_pdf_text(full_text)
    shaping = int(font_name != "Helvetica")
    destination.parent.mkdir(parents=True, exist_ok=True)
    normal_style = ParagraphStyle(
        "CinemaBody",
        fontName=font_name,
        fontSize=9,
        leading=13,
        wordWrap="CJK",
        shaping=shaping,
        spaceAfter=2,
    )
    title_style = ParagraphStyle(
        "CinemaTitle",
        parent=normal_style,
        fontSize=18,
        leading=22,
        spaceAfter=10,
    )
    heading_styles = [
        ParagraphStyle(
            f"CinemaHeading{level}",
            parent=normal_style,
            fontSize=max(10, 15 - level),
            leading=max(13, 18 - level),
            spaceBefore=8,
            spaceAfter=4,
            keepWithNext=True,
        )
        for level in range(1, 4)
    ]

    content = [Paragraph(escape(title), title_style)]
    for line in markdown.replace("\r", "").splitlines():
        stripped = line.strip()
        if not stripped:
            content.append(Spacer(1, 3 * mm))
            continue
        heading = stripped.lstrip("#")
        heading_level = len(stripped) - len(heading)
        if heading_level and heading_level <= len(heading_styles):
            content.append(
                Paragraph(escape(heading.strip()), heading_styles[heading_level - 1])
            )
        else:
            content.append(Paragraph(escape(line), normal_style))

    document = SimpleDocTemplate(
        str(destination),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=title,
    )
    document.build(content)
    return destination
