import sys
from pathlib import Path

import streamlit as st

project_root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(project_root))

from src.config import get_settings  # noqa: E402
from src.db import Database  # noqa: E402
from src.story_workflow import StoryWorkflow  # noqa: E402

st.set_page_config(page_title="Film Project Stages", layout="wide")
st.title("Create and Review Movie Projects")

settings = get_settings()
workflow = StoryWorkflow(Database(settings.resolved(settings.sqlite_path)))

with st.expander("Create movie project", expanded=True):
    title = st.text_input("Movie project title")
    language = st.selectbox("Source language", ["Telugu", "English", "Telugu-English"])
    story = st.text_area("Upload-ready original story", height=220)
    if st.button("Create project stages"):
        if not title.strip() or not story.strip():
            st.error("Project title and original story are required.")
        else:
            project_id = workflow.create_project(title.strip(), story, language)
            st.session_state["film_project_id"] = project_id
            st.success(f"Created project {project_id} with 13 structured stages.")

with workflow.database.connect() as connection:
    projects = [
        dict(row)
        for row in connection.execute(
            "SELECT id, title, source_language, status FROM projects ORDER BY id DESC"
        )
    ]

if projects:
    project_id = st.selectbox(
        "Active project",
        [project["id"] for project in projects],
        format_func=lambda value: next(
            project["title"] for project in projects if project["id"] == value
        ),
    )
    stages = workflow.list_stages(project_id)
    if not stages:
        st.warning(
            "This project has no film stages yet. Its original story is still preserved. "
            "Create a new project from this page to initialize the 13-stage workflow."
        )
        st.stop()
    stage_numbers = [stage["stage_number"] for stage in stages]
    selected_number = st.selectbox(
        "Stage",
        stage_numbers,
        format_func=lambda value: next(
            f"{stage['stage_number']} {stage['stage_name']}"
            for stage in stages
            if stage["stage_number"] == value
        ),
    )
    stage = next(stage for stage in stages if stage["stage_number"] == selected_number)
    content = st.text_area(
        "Structured Markdown",
        stage["content_markdown"],
        height=350,
        key=f"stage_{project_id}_{selected_number}",
        disabled=selected_number == "00",
    )
    if selected_number == "00":
        st.caption("The original story source is read-only.")
    status = st.selectbox(
        "Approval status",
        ["DRAFT", "NEEDS REVIEW", "APPROVED", "REVISED"],
        index=["DRAFT", "NEEDS REVIEW", "APPROVED", "REVISED"].index(
            stage["approval_status"]
        ),
    )
    if st.button("Save stage"):
        try:
            updated = workflow.update_stage(
                project_id,
                selected_number,
                content,
                status,
            )
            st.success(
                f"Saved {updated['stage_name']} with status {updated['approval_status']} "
                f"(revision {updated['revision']})."
            )
        except Exception as error:
            st.error(str(error))
