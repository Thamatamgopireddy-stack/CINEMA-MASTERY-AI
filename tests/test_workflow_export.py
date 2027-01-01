import os
from pathlib import Path

import pymupdf
import pytest

from src.db import Database
from src.export import available_export_path, docx_export, markdown_export, pdf_export
from src.story_workflow import StoryWorkflow


def test_project_preserves_original_story_and_generates_stages(tmp_path):
    original = "రాము villageలో ఒక lie గురించి తెలుసుకుంటాడు."
    database = Database(tmp_path / "cinema.db")
    workflow = StoryWorkflow(database)

    project_id = workflow.create_project("Test Movie", original, "Telugu-English")

    assert workflow.get_original_story(project_id) == original
    stages = workflow.list_stages(project_id)
    assert len(stages) == 13
    assert stages[0]["stage_name"] == "Original Story"
    assert original in stages[0]["content_markdown"]
    assert all(stage["approval_status"] == "DRAFT" for stage in stages)


def test_stage_requires_explicit_status_and_records_revision(tmp_path):
    database = Database(tmp_path / "cinema.db")
    workflow = StoryWorkflow(database)
    project_id = workflow.create_project("Test", "The hero leaves.", "English")

    updated = workflow.update_stage(
        project_id,
        "01",
        "# 01 Story Analysis\n\nSource preserved.",
        "REVISED",
    )

    assert updated["approval_status"] == "REVISED"
    assert updated["revision"] == 1
    unchanged = workflow.update_stage(
        project_id,
        "01",
        "# 01 Story Analysis\n\nSource preserved.",
        "REVISED",
    )
    assert unchanged["revision"] == 1


def test_changed_approved_stage_needs_review_and_revision_increments(tmp_path):
    database = Database(tmp_path / "cinema.db")
    workflow = StoryWorkflow(database)
    project_id = workflow.create_project("Test", "Original source.", "English")
    approved = workflow.update_stage(
        project_id,
        "04",
        "# 04 Screenplay\n\n## Scene 1 - INT. ROOM - DAY\nA character waits.",
        "APPROVED",
    )

    updated = workflow.update_stage(
        project_id,
        "04",
        "# 04 Screenplay\n\n## Scene 1 - INT. ROOM - DAY\nThe character leaves.",
        "APPROVED",
    )

    assert updated["approval_status"] == "NEEDS REVIEW"
    assert updated["revision"] == approved["revision"] + 1
    assert "**Approval status:** NEEDS REVIEW" in updated["content_markdown"]


def test_original_story_stage_is_read_only(tmp_path):
    database = Database(tmp_path / "cinema.db")
    workflow = StoryWorkflow(database)
    project_id = workflow.create_project("Test", "Original source.", "English")
    original_stage = workflow.list_stages(project_id)[0]

    with pytest.raises(ValueError, match="read-only"):
        workflow.update_stage(
            project_id,
            "00",
            original_stage["content_markdown"].replace("Original source.", "Changed."),
            "DRAFT",
        )

    assert workflow.get_original_story(project_id) == "Original source."


def test_markdown_docx_and_pdf_exports(tmp_path):
    markdown = "# Test Film\n\n## Scene 1\n\nThe hero arrives."
    markdown_path = tmp_path / "test.md"
    docx_path = tmp_path / "test.docx"
    pdf_path = tmp_path / "test.pdf"

    markdown_export(markdown, markdown_path)
    docx_export("Test Film", markdown, docx_path)
    pdf_export("Test Film", markdown, pdf_path)

    assert markdown_path.read_text(encoding="utf-8").startswith("# Test Film")
    assert docx_path.exists() and docx_path.stat().st_size > 0
    assert pdf_path.exists() and pdf_path.read_bytes().startswith(b"%PDF")


def test_pdf_export_wraps_long_lines_without_truncating(tmp_path):
    pdf_path = tmp_path / "long-line.pdf"
    marker = "TAIL_MARKER_12345"
    pdf_export("Test Film", "A long line: " + ("story " * 1200) + marker, pdf_path)

    with pymupdf.open(pdf_path) as pdf:
        extracted = "\n".join(page.get_text() for page in pdf)
        page_count = len(pdf)

    assert page_count > 1
    assert marker in extracted


def test_pdf_export_embeds_unicode_font_for_telugu_text(tmp_path, monkeypatch):
    configured = os.getenv("PDF_FONT_PATH", "").strip()
    candidates = [
        Path(configured) if configured else None,
        Path(os.getenv("WINDIR", r"C:\Windows")) / "Fonts" / "Nirmala.ttc",
        Path("/usr/share/fonts/truetype/noto/NotoSansTelugu-Regular.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
    ]
    font_path = next((path for path in candidates if path and path.is_file()), None)
    if font_path is None:
        pytest.skip("No Unicode PDF font is installed for the Telugu export test.")
    monkeypatch.setenv("PDF_FONT_PATH", str(font_path))
    pdf_path = tmp_path / "telugu.pdf"

    pdf_export("Telugu Story", "కథ తెలుగు భాషలో ఉంది.", pdf_path)

    assert b"/FontFile2" in pdf_path.read_bytes()


def test_export_paths_preserve_previous_outputs(tmp_path):
    previous = tmp_path / "Film.pdf"
    previous.write_bytes(b"previous export")

    next_path = available_export_path(tmp_path, "Film", ".pdf")

    assert next_path.name == "Film-2.pdf"
    assert previous.read_bytes() == b"previous export"
