import sys
from pathlib import Path

import streamlit as st

project_root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(project_root))

from src.config import get_settings  # noqa: E402
from src.db import Database  # noqa: E402
from src.models import SourceStatus, StoryItem  # noqa: E402
from src.repository import ProjectRepository  # noqa: E402
from src.story_analysis import analyse_story, detect_language  # noqa: E402
from src.story_workflow import StoryWorkflow  # noqa: E402

st.set_page_config(page_title="Story Workspace", layout="wide")
st.title("Story Workspace")

settings = get_settings()
database = Database(settings.resolved(settings.sqlite_path))
repository = ProjectRepository(database)

title = st.text_input("Project title")
story = st.text_area("Paste or upload the original story", height=280)

if st.button("Create project", type="primary"):
    if not title.strip() or not story.strip():
        st.error("Title and original story are required.")
    else:
        project_id = StoryWorkflow(database).create_project(
            title.strip(),
            story,
            detect_language(story),
        )
        st.session_state["active_project_id"] = project_id
        st.success(f"Created project {project_id}")

project_id = st.session_state.get("active_project_id")
projects = repository.list_all()
if projects:
    project_id = st.selectbox(
        "Active project",
        options=[project["id"] for project in projects],
        format_func=lambda value: next(
            project["title"] for project in projects if project["id"] == value
        ),
        index=0,
        key="selected_project",
    )

if project_id:
    project = repository.get(project_id)
    st.subheader(project["title"])
    st.caption(f"Language: {project['source_language']}")

    if st.button("Analyse preserved story"):
        findings = analyse_story(project["original_story"])
        for finding in findings:
            repository.add_story_item(
                StoryItem(
                    project_id=project_id,
                    fact_type=finding.fact_type,
                    content=finding.content,
                    status=SourceStatus(finding.status),
                )
            )
        st.success("Analysis saved. Review every item before development.")

    st.subheader("Analysis record")
    items = repository.list_story_items(project_id)
    if not items:
        st.info("No analysis items yet.")
    for item in items:
        st.markdown(
            f"**{item['status']} — {item['fact_type']}**  \n"
            f"{item['content']}"
        )
