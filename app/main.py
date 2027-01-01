import sys
from pathlib import Path

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.config import get_settings  # noqa: E402
from src.db import Database  # noqa: E402
from src.repository import ProjectRepository  # noqa: E402

st.set_page_config(
    page_title="CINEMA MASTERY AI",
    page_icon="🎬",
    layout="wide",
)

settings = get_settings()
database = Database(settings.resolved(settings.sqlite_path))

st.title("🎬 CINEMA MASTERY AI")
st.caption("Local story development and filmmaking research")

st.sidebar.header("Workspace")
st.sidebar.write("Use the pages in the sidebar to work on:")
st.sidebar.page_link(
    "pages/8_safe_project_cleanup.py",
    label="Safe Project Cleanup",
    icon=":material/delete_sweep:",
)
st.sidebar.markdown(
    "- Cinema Academy\n"
    "- Book Library\n"
    "- Research Workspace\n"
    "- Movie and department projects\n"
    "- Storyboards and exports"
)

project_repository = ProjectRepository(database)
projects = [project for project in project_repository.list_all() if project["status"] != "archived"]

col1, col2 = st.columns([2, 1])
with col1:
    st.subheader("Projects")
    if projects:
        for project in projects:
            st.write(f"**{project['title']}** — {project['status']}")
    else:
        st.info("No projects yet. Open Story Workspace to create one.")

with col2:
    st.subheader("Integrity reminders")
    st.markdown(
        "- Preserve original story facts\n"
        "- Mark interpretations and suggestions\n"
        "- Request approval for plot or ending changes\n"
        "- Use only legally supplied documents"
    )
