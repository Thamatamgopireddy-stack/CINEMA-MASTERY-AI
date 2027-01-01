import sys
from pathlib import Path

import streamlit as st

project_root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(project_root))

from src.config import get_settings  # noqa: E402
from src.db import Database  # noqa: E402
from src.project_cleanup import ProjectCleanup  # noqa: E402

st.set_page_config(page_title="Safe Project Cleanup", layout="wide")
st.title("Safe Project Cleanup")
st.warning(
    "Nothing is deleted automatically. Project records may contain original stories "
    "and user work; classify and review each selected project yourself."
)
st.caption(
    "Archive is reversible. Permanent deletion requires a project backup, a separate "
    "acknowledgement, and typing the exact project confirmation code."
)

settings = get_settings()
database = Database(settings.resolved(settings.sqlite_path))
cleanup = ProjectCleanup(database, settings.project_root)
inventory = cleanup.project_inventory()
cleanup_notice = st.session_state.pop("cleanup_notice", None)
if cleanup_notice:
    st.success(cleanup_notice)

st.subheader("Cleanup report")
if inventory:
    st.write(
        f"Found {len(inventory)} movie-project record(s) in the SQLite database. "
        "They are not assumed to be test projects."
    )
    for item in inventory:
        st.markdown(
            f"- **#{item['id']} {item['title']}** — {item['source_language']} source, "
            f"{item['story_chars']} story characters, {item['project_stages']} stage(s), "
            f"{item['story_items']} analysis item(s), status: {item['status']}"
        )
else:
    st.info("No movie projects are currently recorded in the database.")

st.markdown(
    "**Protected:** application source, tests, `.env`, `.agents/`, `.claude/`, the "
    "Cinema Knowledge Library (`data/documents/`), the database (`data/sqlite/`), "
    "the knowledge index (`data/chroma/`), unknown folders, and any file not explicitly "
    "linked to a selected project as a generated storyboard image."
)
st.info(
    "Projects in this app are database records, not automatically separated folders. "
    "Exports and other unlinked files are therefore not cleanup candidates. No knowledge "
    "documents are currently indexed, but their storage directories remain protected."
)

if not inventory:
    st.stop()

project_ids = [int(item["id"]) for item in inventory]
project_id = st.selectbox(
    "Select a project to inspect",
    project_ids,
    format_func=lambda value: next(
        f"#{item['id']} {item['title']} — {item['status']}"
        for item in inventory
        if item["id"] == value
    ),
)
preview = cleanup.project_preview(project_id)
st.subheader(f"Preview: {preview['title']} (#{project_id})")
st.write(
    f"**Source language:** {preview['source_language']} · "
    f"**Output language:** {preview.get('output_language', 'Telugu')} · "
    f"**Project status:** {preview['status']} · "
    f"**Original story:** {len(preview['original_story'])} characters"
)
st.write("**Related records:**")
st.json(preview["counts"])
if preview["source_file"]:
    source = preview["source_file"]
    st.write(
        f"**Preserved original file:** {source['file_name']} "
        f"({source['byte_count']} bytes; SHA-256 {source['sha256']})"
    )
else:
    st.caption(
        "This older project has no separately stored upload; the original story remains "
        "in the project database and is included in a cleanup backup."
    )

with st.expander("Preview original story contents"):
    st.text(preview["original_story"])
with st.expander("Preview project stages"):
    if preview["stages"]:
        for stage in preview["stages"]:
            st.markdown(
                f"**{stage['stage_number']} {stage['stage_name']}** — "
                f"{stage['approval_status']}, revision {stage['revision']}"
            )
            st.code(stage["content_markdown"], language="markdown")
    else:
        st.info("No project stages are attached.")

with st.expander("Preview analysis, screenplay directions and revision history"):
    st.markdown(f"**Saved analysis items:** {len(preview['story_items'])}")
    for item in preview["story_items"]:
        st.markdown(f"**{item['status']} — {item['fact_type']}**")
        st.write(item["content"])
    st.markdown(f"**Saved screenplay-direction revisions:** {len(preview['directions'])}")
    for direction in preview["directions"]:
        st.markdown(f"**Revision {direction['revision']} — {direction['approval_status']}**")
        st.code(direction["content_json"], language="json")
    st.markdown(f"**Earlier stage revisions:** {len(preview['stage_revisions'])}")
    for revision in preview["stage_revisions"]:
        st.markdown(
            f"**{revision['stage_name']} revision {revision['revision']} — "
            f"{revision['approval_status']}**"
        )
        st.code(revision["content_markdown"], language="markdown")
    st.markdown(f"**Storyboard panels:** {len(preview['storyboard_frames'])}")
    for frame in preview["storyboard_frames"]:
        st.markdown(
            f"Scene {frame['scene_number']}, shot {frame['shot_number']} — {frame['image_status']}"
        )
        st.write(frame["visual_description"])
        st.caption(frame["image_prompt"])
    st.markdown(f"**User-uploaded visual references:** {len(preview['reference_images'])}")
    for reference in preview["reference_images"]:
        st.write(
            f"{reference['file_name']} — {reference['category'] or 'uncategorized'}; "
            f"{reference['notes'] or 'No notes'}"
        )

generated_files = preview["generated_files"]
selected_files: list[str] = []
st.subheader("Project-linked generated files")
if not generated_files:
    st.info(
        "No removable generated files are safely linked to this project. Unknown or "
        "unlinked files are never offered here."
    )
else:
    for generated in generated_files:
        if st.checkbox(
            f"{generated['name']} — {generated['size_bytes']} bytes ({generated['path']})",
            key=f"cleanup_file_{project_id}_{generated['path']}",
        ):
            selected_files.append(generated["path"])
for protected_file in preview["protected_generated_files"]:
    st.warning(
        f"Linked output is protected from cleanup: {protected_file['path']} — "
        f"{protected_file['reason']}"
    )

if preview["status"] == "archived":
    if st.button("Restore archived project"):
        cleanup.restore_project(project_id)
        st.session_state["cleanup_notice"] = (
            "Project restored with its previous status. No project data was deleted."
        )
        st.rerun()
else:
    if st.button("Archive selected project"):
        cleanup.archive_project(project_id)
        st.session_state["cleanup_notice"] = (
            "Project archived. All project data and files were preserved."
        )
        st.rerun()

st.subheader("Permanent deletion")
st.write(
    "Create a ZIP backup first. It contains the original story, project records, saved "
    "direction and stage revisions, plus only the generated files you selected above."
)
st.warning(
    "Backups contain the original story and project data in an unencrypted local ZIP. "
    "Store downloaded backups somewhere private."
)
backup_key = f"cleanup_backup_{project_id}"
if st.button("Create or refresh project backup", type="secondary"):
    try:
        backup_path = cleanup.create_backup(project_id, selected_files)
        st.session_state[backup_key] = {
            "path": str(backup_path),
            "selected_files": list(selected_files),
        }
        st.success(f"Backup created: {backup_path}")
    except (OSError, KeyError, ValueError, RuntimeError) as error:
        st.error(f"Could not create the backup: {error}")

backup_state = st.session_state.get(backup_key)
backup_path = Path(backup_state["path"]) if backup_state else None
if backup_path and backup_path.is_file():
    st.download_button(
        "Download project backup ZIP",
        data=backup_path.read_bytes(),
        file_name=backup_path.name,
        mime="application/zip",
        key=f"download_backup_{project_id}",
    )
    selected_acknowledgement = st.checkbox(
        "I reviewed the preview and backup, and explicitly authorize permanent deletion "
        "of this project's database records and original story.",
        key=f"cleanup_ack_{project_id}",
    )
    confirmation = st.text_input(
        f"Type DELETE PROJECT {project_id} to confirm",
        key=f"cleanup_code_{project_id}",
    )
    file_selection_unchanged = backup_state["selected_files"] == selected_files
    if not file_selection_unchanged:
        st.warning("Selected generated files changed. Create a fresh backup before deletion.")
    if st.button(
        "Permanently delete selected project",
        disabled=(
            not selected_acknowledgement
            or confirmation != f"DELETE PROJECT {project_id}"
            or not file_selection_unchanged
        ),
        type="primary",
        key=f"delete_project_{project_id}",
    ):
        try:
            result = cleanup.delete_project(
                project_id,
                backup_path,
                selected_files,
                confirmation,
            )
            st.session_state.pop(backup_key, None)
            st.session_state["cleanup_notice"] = (
                f"Deleted project #{result['project_id']} after verifying the backup. "
                f"Backup preserved at {result['backup_path']}. "
                f"Removed {len(result['deleted_generated_files'])} selected generated file(s)."
            )
            st.rerun()
        except (OSError, KeyError, ValueError, RuntimeError) as error:
            st.error(f"Deletion did not complete: {error}")
