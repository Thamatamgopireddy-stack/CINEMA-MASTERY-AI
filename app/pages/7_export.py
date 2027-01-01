import sys
from pathlib import Path

import streamlit as st

project_root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(project_root))

from src.config import get_settings  # noqa: E402
from src.db import Database  # noqa: E402
from src.export import (  # noqa: E402
    available_export_path,
    docx_export,
    markdown_export,
    pdf_export,
)

st.set_page_config(page_title="Export Final Package", layout="wide")
st.title("Export")

settings = get_settings()
database = Database(settings.resolved(settings.sqlite_path))

with database.connect() as connection:
    projects = [
        dict(row)
        for row in connection.execute(
            "SELECT id, title FROM projects ORDER BY id DESC"
        )
    ]

if not projects:
    st.info("Create a movie project before exporting.")
else:
    project_id = st.selectbox(
        "Project",
        [project["id"] for project in projects],
        format_func=lambda value: next(
            project["title"] for project in projects if project["id"] == value
        ),
    )
    with database.connect() as connection:
        project = dict(
            connection.execute(
                "SELECT * FROM projects WHERE id=?", (project_id,)
            ).fetchone()
        )
        stages = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM project_stages WHERE project_id=? ORDER BY stage_number",
                (project_id,),
            )
        ]

    package_markdown = f"# {project['title']}\n\n"
    package_markdown += "\n\n".join(stage["content_markdown"] for stage in stages)
    package_markdown += (
        "\n\n## Export note\n\nThis package includes original story text and current "
        "stage drafts. Approval statuses must be reviewed by the user.\n"
    )
    export_format = st.radio("Format", ["Markdown", "DOCX", "PDF"], horizontal=True)
    if st.button("Export complete package"):
        export_dir = settings.resolved(settings.project_root / "exports")
        export_dir.mkdir(parents=True, exist_ok=True)
        safe_title = "".join(
            char if char.isalnum() or char in "._-" else "_"
            for char in project["title"]
        )
        try:
            if export_format == "Markdown":
                destination = available_export_path(export_dir, safe_title, ".md")
                result = markdown_export(package_markdown, destination)
            elif export_format == "DOCX":
                destination = available_export_path(export_dir, safe_title, ".docx")
                result = docx_export(project["title"], package_markdown, destination)
            else:
                destination = available_export_path(export_dir, safe_title, ".pdf")
                result = pdf_export(project["title"], package_markdown, destination)
            st.success(f"Exported: {result}")
            st.download_button(
                "Download exported file",
                result.read_bytes(),
                file_name=result.name,
            )
        except Exception as error:
            st.error(f"Export failed: {error}")
