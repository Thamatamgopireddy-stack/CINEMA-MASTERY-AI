import json
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

from src.pdf_fonts import font_for_pdf_text


def storyboard_index_markdown(
    project_title: str,
    entries: list[dict],
) -> str:
    lines = [
        f"# Storyboard Index — {project_title}",
        "",
        "Panels are mapped only to explicitly numbered shots in the approved screenplay.",
        "",
        "| Scene | Shot | Status | Panel | Notes |",
        "|---|---|---|---:|---|",
    ]
    for entry in entries:
        note = str(entry.get("decision_reason") or "").replace("|", "\\|")
        lines.append(
            f"| {entry['scene_number']} | {entry['shot_number']} | "
            f"{entry['status']} | {entry.get('panel_number') or ''} | {note} |"
        )
    seen_scenes: set[int] = set()
    for entry in entries:
        scene_number = entry["scene_number"]
        if scene_number in seen_scenes:
            continue
        seen_scenes.add(scene_number)
        if entry.get("scene_emotional_purpose") or entry.get(
            "scene_visual_information"
        ):
            lines.extend(
                [
                    "",
                    f"## Scene {scene_number}: {entry['scene_heading']}",
                    "",
                    f"**Emotional purpose:** {entry['scene_emotional_purpose']}",
                    "",
                    f"**Essential visual information:** "
                    f"{entry['scene_visual_information']}",
                ]
            )
    for entry in entries:
        panel = entry.get("panel")
        if panel and entry["status"] == "PANEL CREATED":
            lines.extend(
                [
                    "",
                    f"## Panel {panel['panel_number']:03d} — Scene "
                    f"{panel['scene_number']} / Shot {panel['shot_number']}",
                    "",
                    f"- Shot size: {panel['camera_framing']}",
                    f"- Camera angle/position: {panel['camera_angle']} / "
                    f"{panel['camera_position']}",
                    f"- Lens suggestion: {panel['lens_suggestion']}",
                    f"- Character positions: {panel['character_positions']}",
                    f"- Body language: {panel['body_language']}",
                    f"- Background: {panel['background_details']}",
                    f"- Lighting: {panel['lighting']}",
                    f"- Composition: {panel['composition']}",
                    f"- Screen direction: {panel['screen_direction']}",
                    f"- Camera movement: {panel['camera_movement']}",
                    f"- Emotional purpose: {panel['emotional_purpose']}",
                    f"- Continuity: {panel['continuity_notes']}",
                    f"- Image status: {panel['image_status']}",
                    "",
                    "### Exact screenplay shot",
                    "",
                    panel["source_shot_text"],
                    "",
                    "### Full image-generation prompt",
                    "",
                    "```text",
                    panel["image_prompt"],
                    "```",
                ]
            )
    return "\n".join(lines) + "\n"


def storyboard_index_json(
    project_title: str,
    entries: list[dict],
) -> str:
    export_entries = []
    for entry in entries:
        export_entries.append(
            {
                key: value
                for key, value in entry.items()
                if key != "complete_scene_text"
            }
        )
    return json.dumps(
        {"project_title": project_title, "shots": export_entries},
        ensure_ascii=False,
        indent=2,
    )


def storyboard_pdf_export(
    project_title: str,
    entries: list[dict],
    destination: Path,
) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    font_name = font_for_pdf_text(
        project_title + json.dumps(entries, ensure_ascii=False, default=str)
    )
    shaping = font_name != "Helvetica"
    pdf = canvas.Canvas(str(destination), pagesize=A4)
    width, height = A4

    pdf.setTitle(f"{project_title} — Storyboard")
    pdf.setFont(font_name, 20)
    pdf.drawString(20 * mm, height - 24 * mm, project_title[:80], shaping=shaping)
    pdf.setFont(font_name, 14)
    pdf.drawString(20 * mm, height - 34 * mm, "Storyboard Index", shaping=shaping)
    pdf.setFont(font_name, 9)
    pdf.drawString(
        20 * mm,
        height - 41 * mm,
        "Source: approved screenplay shots only. Missing panels are listed, not invented.",
        shaping=shaping,
    )

    y = height - 54 * mm
    for entry in entries:
        line = (
            f"Scene {entry['scene_number']} / Shot {entry['shot_number']} — "
            f"{entry['status']}"
        )
        if entry.get("panel_number"):
            line += f" — Panel {entry['panel_number']}"
        for wrapped in _wrap_line(line, 95, font_name):
            if y < 20 * mm:
                pdf.showPage()
                y = height - 20 * mm
                pdf.setFont(font_name, 9)
            pdf.drawString(20 * mm, y, wrapped, shaping=shaping)
            y -= 5 * mm
    pdf.showPage()

    for entry in entries:
        panel = entry.get("panel")
        if not panel or entry["status"] != "PANEL CREATED":
            continue
        _draw_panel_page(pdf, width, height, panel, font_name)
        pdf.showPage()
        _draw_panel_prompt_page(pdf, width, height, panel, font_name)
        pdf.showPage()

    pdf.save()
    return destination


def _draw_panel_page(
    pdf: canvas.Canvas,
    width: float,
    height: float,
    panel: dict,
    font_name: str,
) -> None:
    left = 18 * mm
    right = width - 18 * mm
    top = height - 16 * mm
    shaping = font_name != "Helvetica"
    pdf.setFont(font_name, 15)
    pdf.drawString(
        left,
        top,
        f"PANEL {panel['panel_number']:03d}  |  SCENE {panel['scene_number']}  "
        f"|  SHOT {panel['shot_number']}",
        shaping=shaping,
    )
    pdf.setFont(font_name, 9)
    pdf.drawString(
        left,
        top - 7 * mm,
        panel.get("scene_heading", "")[:115],
        shaping=shaping,
    )

    image_box_top = top - 13 * mm
    image_box_bottom = height * 0.39
    pdf.setStrokeColor(colors.black)
    pdf.setLineWidth(0.8)
    pdf.rect(
        left,
        image_box_bottom,
        right - left,
        image_box_top - image_box_bottom,
    )
    image_path = panel.get("image_file_path")
    if panel.get("image_status") == "GENERATED" and image_path and Path(image_path).is_file():
        try:
            pdf.drawImage(
                image_path,
                left + 2 * mm,
                image_box_bottom + 2 * mm,
                width=right - left - 4 * mm,
                height=image_box_top - image_box_bottom - 4 * mm,
                preserveAspectRatio=True,
                anchor="c",
                mask="auto",
            )
        except (OSError, ValueError):
            _draw_placeholder(pdf, left, right, image_box_bottom, image_box_top, font_name)
    else:
        _draw_placeholder(pdf, left, right, image_box_bottom, image_box_top, font_name)

    labels = [
        ("Scene emotional purpose", panel.get("scene_emotional_purpose")),
        ("Scene visual information", panel.get("scene_visual_information")),
        ("Shot size", panel.get("camera_framing")),
        ("Camera angle", panel.get("camera_angle")),
        ("Camera position", panel.get("camera_position")),
        ("Lens suggestion", panel.get("lens_suggestion")),
        ("Characters", panel.get("character_positions")),
        ("Body language", panel.get("body_language")),
        ("Background", panel.get("background_details")),
        ("Lighting", panel.get("lighting")),
        ("Composition", panel.get("composition")),
        ("Screen direction", panel.get("screen_direction")),
        ("Camera movement", panel.get("camera_movement")),
        ("Emotional purpose", panel.get("emotional_purpose")),
        ("Continuity", panel.get("continuity_notes")),
    ]
    text_top = image_box_bottom - 7 * mm
    available_width = right - left
    style = ParagraphStyle(
        "panel",
        fontName=font_name,
        fontSize=8,
        leading=10,
        spaceAfter=2,
        shaping=int(shaping),
    )
    column_width = (available_width - 8 * mm) / 2
    left_x = left
    right_x = left + column_width + 8 * mm
    col_y = [text_top, text_top]
    for index, (label, value) in enumerate(labels):
        x = left_x if index % 2 == 0 else right_x
        col_index = index % 2
        y = col_y[col_index]
        paragraph = Paragraph(
            f"<b>{escape(label)}:</b> {escape(str(value or 'Not specified'))}",
            style,
        )
        _, paragraph_height = paragraph.wrap(column_width, 100 * mm)
        paragraph.drawOn(pdf, x, y - paragraph_height)
        col_y[col_index] -= paragraph_height + 2 * mm

    prompt_y = min(col_y) - 3 * mm
    if prompt_y > 20 * mm:
        pdf.setFont(font_name, 8)
        pdf.drawString(left, prompt_y, "Image prompt saved with panel", shaping=shaping)


def _draw_placeholder(
    pdf: canvas.Canvas,
    left: float,
    right: float,
    bottom: float,
    top: float,
    font_name: str,
) -> None:
    center_x = (left + right) / 2
    center_y = (bottom + top) / 2
    shaping = font_name != "Helvetica"
    pdf.setFont(font_name, 16)
    pdf.drawCentredString(
        center_x,
        center_y + 4 * mm,
        "PENDING IMAGE",
        shaping=shaping,
    )
    pdf.setFont(font_name, 10)
    pdf.drawCentredString(
        center_x,
        center_y - 3 * mm,
        "Prompt saved; no generated image is attached.",
        shaping=shaping,
    )


def _draw_panel_prompt_page(
    pdf: canvas.Canvas,
    width: float,
    height: float,
    panel: dict,
    font_name: str,
) -> None:
    left = 18 * mm
    content_width = width - 36 * mm
    pdf.setTitle("Storyboard panel prompt and screenplay source")
    shaping = font_name != "Helvetica"
    pdf.setFont(font_name, 14)
    pdf.drawString(
        left,
        height - 20 * mm,
        f"Panel {panel['panel_number']:03d} — Source and Image Prompt",
        shaping=shaping,
    )
    style = ParagraphStyle(
        "prompt",
        fontName=font_name,
        fontSize=8,
        leading=11,
        wordWrap="CJK",
        shaping=int(shaping),
    )
    y = height - 30 * mm
    sections = [
        ("Exact screenplay shot text", panel.get("source_shot_text", "")),
        ("Full image-generation prompt", panel.get("image_prompt", "")),
    ]
    for label, content in sections:
        pdf.setFont(font_name, 9)
        pdf.drawString(left, y, label, shaping=shaping)
        y -= 4 * mm
        paragraph = Paragraph(escape(str(content)).replace("\n", "<br/>"), style)
        _, paragraph_height = paragraph.wrap(content_width, y)
        if paragraph_height > y - 16 * mm:
            pdf.showPage()
            y = height - 20 * mm
        paragraph.drawOn(pdf, left, y - paragraph_height)
        y -= paragraph_height + 8 * mm


def _wrap_line(text: str, max_width: float, font_name: str) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if stringWidth(candidate, font_name, 9) > max_width * 2.4 and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines
