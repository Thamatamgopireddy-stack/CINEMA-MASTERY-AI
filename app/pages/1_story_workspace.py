import json
import sys
import tempfile
import zipfile
from pathlib import Path

import streamlit as st
from docx.opc.exceptions import PackageNotFoundError

project_root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(project_root))

from src.config import get_settings  # noqa: E402
from src.db import Database  # noqa: E402
from src.ingestion import extract_document  # noqa: E402
from src.reference_images import validate_reference_image  # noqa: E402
from src.repository import (  # noqa: E402
    DocumentRepository,
    ProjectReferenceRepository,
    ProjectRepository,
)
from src.screenplay_direction import (  # noqa: E402
    retrieve_screenplay_references,
    screenplay_approaches,
)
from src.story_analysis import analyse_story, detect_language  # noqa: E402
from src.story_workflow import StoryWorkflow  # noqa: E402

st.set_page_config(page_title="Raw Story Analysis", layout="wide")
st.title("Raw Story Analysis")
st.caption(
    "Preserve the source first. Review structured findings and screenplay-direction "
    "options before drafting."
)
st.info(
    "This app currently has no generative AI model connected. Language detection and "
    "story analysis are conservative rule-based checks; screenplay approaches are "
    "editable discussion templates, not AI recommendations or generated screenplays."
)

settings = get_settings()
database = Database(settings.resolved(settings.sqlite_path))
workflow = StoryWorkflow(database)
repository = ProjectRepository(database)
reference_repository = ProjectReferenceRepository(database)

with st.expander("Create movie project", expanded=not bool(repository.list_all())):
    title = st.text_input("Film title", key="story_project_title")
    output_language = st.selectbox(
        "Preferred screenplay language",
        ["Telugu", "English", "Telugu-English Mixed"],
        help="Telugu is the default for dialogue. Technical directions remain in English.",
    )
    source_kind = st.radio(
        "Original story source",
        ["Paste text", "Upload a file"],
        horizontal=True,
    )
    uploaded = None
    if source_kind == "Paste text":
        story_input = st.text_area(
            "Paste the complete original story",
            height=260,
            help="The text is preserved as supplied; it is not automatically translated.",
        )
    else:
        uploaded = st.file_uploader(
            "Upload original story",
            type=["pdf", "docx", "txt", "md"],
        )
        story_input = ""

    if st.button("Create project and preserve source", type="primary"):
        try:
            if source_kind == "Upload a file":
                if uploaded is None:
                    st.error("Choose a PDF, DOCX, TXT, or Markdown story file.")
                    st.stop()
                source_bytes = uploaded.getvalue()
                suffix = Path(uploaded.name).suffix.lower()
                with tempfile.TemporaryDirectory() as temporary_directory:
                    temporary_path = Path(temporary_directory) / f"source{suffix}"
                    temporary_path.write_bytes(source_bytes)
                    original_story = extract_document(temporary_path).text
                source_filename = Path(uploaded.name).name
            else:
                original_story = story_input
                source_bytes = story_input.encode("utf-8")
                source_filename = "original-story.txt"

            if not title.strip() or not original_story.strip():
                st.error("Film title and original story are required.")
                st.stop()
            project_id = workflow.create_project(
                title.strip(),
                original_story,
                detect_language(original_story),
                output_language,
                source_filename,
                source_bytes,
            )
            st.session_state["active_project_id"] = project_id
            st.success(
                f"Created project {project_id}. The extracted story and original "
                "source file are preserved separately."
            )
        except (
            OSError,
            RuntimeError,
            ValueError,
            PackageNotFoundError,
            zipfile.BadZipFile,
        ) as error:
            st.error(f"Could not create the project: {error}")

projects = [project for project in repository.list_all() if project["status"] != "archived"]
if not projects:
    st.info("Create a movie project to begin. Archived projects remain in Safe Project Cleanup.")
    st.stop()

project_ids = [int(project["id"]) for project in projects]
requested_id = st.session_state.get("active_project_id")
initial_index = project_ids.index(requested_id) if requested_id in project_ids else 0
project_id = st.selectbox(
    "Active project",
    options=project_ids,
    index=initial_index,
    format_func=lambda value: next(
        f"{project['title']} (#{project['id']}) — {project['source_language']}"
        for project in projects
        if project["id"] == value
    ),
)
st.session_state["active_project_id"] = project_id
project = repository.get(project_id)
if project is None:
    st.error("The selected project no longer exists.")
    st.stop()

with st.expander("Language settings"):
    language_options = ["Telugu", "English", "Telugu-English Mixed"]
    current_language = project.get("output_language", "Telugu")
    selected_language = st.selectbox(
        "Preferred screenplay output",
        language_options,
        index=language_options.index(current_language)
        if current_language in language_options
        else 0,
        key=f"output_language_{project_id}",
    )
    if st.button("Save language preference", key=f"save_language_{project_id}"):
        try:
            result = workflow.update_output_language(project_id, selected_language)
            updated_project = repository.get(project_id)
            if updated_project is None:
                st.error("The project was removed while updating its language preference.")
                st.stop()
            project = updated_project
            if result["direction_revision"] is not None:
                st.warning(
                    "A new DRAFT direction revision was created; re-approve it before "
                    "editing the screenplay."
                )
            else:
                st.success("Output-language preference saved.")
        except (KeyError, ValueError) as error:
            st.error(f"Could not save language preference: {error}")

st.subheader(project["title"])
st.caption(
    f"Detected source language: {project['source_language']} · "
    f"Preferred output: {project.get('output_language', 'Telugu')}"
)

source_file = workflow.get_source_file(project_id)
st.download_button(
    "Download unchanged original source file",
    data=source_file["content"],
    file_name=source_file["file_name"],
    mime=source_file["media_type"],
    key=f"original_source_{project_id}",
)
with st.expander("Preview original story text"):
    st.text(project["original_story"])

analysis_tab, approaches_tab, approval_tab, visual_tab = st.tabs(
    [
        "Story analysis",
        "Screenplay approaches & references",
        "Approval & revision history",
        "Visual references",
    ]
)

with analysis_tab:
    st.subheader("Conservative analysis preview")
    st.caption(
        "The original source is not modified. Items marked UNRESOLVED require human "
        "review because this installation has no semantic AI model."
    )
    findings = analyse_story(project["original_story"])
    grouped: dict[str, list] = {}
    for finding in findings:
        grouped.setdefault(finding.status, []).append(finding)
    for status in ("ORIGINAL FACT", "INTERPRETATION", "SUGGESTION", "UNRESOLVED"):
        status_findings = grouped.get(status, [])
        with st.expander(f"{status} ({len(status_findings)})", expanded=status == "ORIGINAL FACT"):
            if not status_findings:
                st.info(
                    "No items were generated for this label. Semantic interpretations and "
                    "creative suggestions are not invented without a connected model."
                )
            for finding in status_findings:
                st.markdown(f"**{finding.fact_type}:** {finding.content}")
    st.warning(
        "This analysis can verify source length, sentence count, visible quoted dialogue, "
        "and a rough language pattern. It does not claim semantic extraction of plot, "
        "characters, chronology, contradictions, or emotional beats."
    )

    save_analysis = st.checkbox(
        "I reviewed this rule-based analysis and want to save it to stage 01 as a draft revision.",
        key=f"save_analysis_consent_{project_id}",
    )
    if st.button(
        "Save analysis as a new stage revision",
        disabled=not save_analysis,
        key=f"save_analysis_{project_id}",
    ):
        analysis_markdown = "# 01 Story Analysis\n\n"
        analysis_markdown += (
            "**Analysis mode:** Conservative rule-based checks; semantic fields remain "
            "unresolved without a generative model.\n\n"
        )
        for status in ("ORIGINAL FACT", "INTERPRETATION", "SUGGESTION", "UNRESOLVED"):
            analysis_markdown += f"## {status}\n\n"
            items = grouped.get(status, [])
            if not items:
                analysis_markdown += "No items generated.\n\n"
            for item in items:
                analysis_markdown += f"- **{item.fact_type}:** {item.content}\n"
            analysis_markdown += "\n"
        current_stage = next(
            (stage for stage in workflow.list_stages(project_id) if stage["stage_number"] == "01"),
            None,
        )
        if current_stage is None:
            st.error("Project stage 01 was not found; no changes were saved.")
        else:
            status = "NEEDS REVIEW" if current_stage["approval_status"] == "APPROVED" else "DRAFT"
            updated = workflow.update_stage(project_id, "01", analysis_markdown, status)
            st.success(
                f"Saved analysis revision {updated['revision']}; previous stage "
                "content remains in revision history."
            )

with approaches_tab:
    st.subheader("Choose a screenplay presentation direction")
    st.caption(
        "These four distinct templates are suggestions only. They are not ranked or "
        "personalised by AI. Combining approaches creates a new draft revision."
    )
    approaches = screenplay_approaches()
    for approach in approaches:
        with st.expander(approach["name"]):
            st.write(approach["description"])
            st.markdown(
                f"**Presentation:** {approach['presentation']}  \n"
                f"**Strengths:** {approach['strengths']}  \n"
                f"**Possible weaknesses:** {approach['weaknesses']}  \n"
                f"**Audience experience:** {approach['audience_experience']}  \n"
                f"**Character treatment:** {approach['character_treatment']}  \n"
                f"**Emotional scenes:** {approach['emotional_scenes']}  \n"
                f"**Suspense:** {approach['suspense_treatment']}  \n"
                f"**Visual presentation:** {approach['visual_style']}  \n"
                f"**Dialogue:** {approach['dialogue_style']}  \n"
                f"**Pacing:** {approach['pacing']}  \n"
                f"**Cinematography:** {approach['cinematography']}  \n"
                f"**Story preservation:** {approach['preservation']}"
            )

    directions = workflow.list_directions(project_id)
    latest = directions[0] if directions else None
    latest_content = json.loads(latest["content_json"]) if latest else {}
    default_ids = latest_content.get("approach_ids", [])
    approach_names = {item["id"]: item["name"] for item in approaches}
    selected_ids = st.multiselect(
        "Select one approach or combine compatible approaches",
        options=list(approach_names),
        default=[item for item in default_ids if item in approach_names],
        format_func=lambda value: approach_names[value],
        key=f"approach_selection_{project_id}",
    )
    modification_notes = st.text_area(
        "Optional direction changes or elements to combine",
        value=latest_content.get("modification_notes", ""),
        height=100,
        key=f"approach_notes_{project_id}",
    )
    if st.button(
        "Explain selected direction (offline guidance)",
        disabled=not selected_ids,
        key=f"explain_direction_{project_id}",
    ):
        st.info(
            "No AI model is connected. The notes below are the saved approach criteria, "
            "not a story-specific AI explanation."
        )
        for approach in approaches:
            if approach["id"] in selected_ids:
                st.markdown(
                    f"**{approach['name']}**  \n"
                    f"{approach['description']}  \n"
                    f"Strength: {approach['strengths']}  \n"
                    f"Trade-off: {approach['weaknesses']}"
                )
    if st.button(
        "Search the local Cinema Knowledge Library",
        key=f"retrieve_refs_{project_id}",
    ):
        try:
            reference_repository = DocumentRepository(database)
            st.session_state[f"knowledge_refs_{project_id}"] = retrieve_screenplay_references(
                reference_repository
            )
        except (OSError, RuntimeError, ValueError) as error:
            st.error(f"Library search failed: {error}")

    references = st.session_state.get(f"knowledge_refs_{project_id}", [])
    st.markdown("### SCREENPLAY KNOWLEDGE REFERENCES")
    if not references:
        st.info(
            "No relevant indexed book passages are available for this project yet. "
            "No book, author, quotation, or page reference will be invented. Import and "
            "index legally supplied books in the Document Library."
        )
    else:
        for reference in references:
            with st.expander(
                f"{reference['title']} — {reference['author']} ({reference['location']})"
            ):
                st.write(f"**Relevant concept:** {reference['concept']}")
                st.write(f"**Retrieved passage:** {reference['passage']}")
                st.write(f"**Application:** {reference['application']}")

    if st.button(
        "Save selected direction as a new draft revision",
        type="primary",
        disabled=not selected_ids,
        key=f"save_direction_{project_id}",
    ):
        selected = [approach for approach in approaches if approach["id"] in selected_ids]
        saved = workflow.save_direction(
            project_id,
            {
                "approach_ids": selected_ids,
                "approaches": selected,
                "modification_notes": modification_notes,
                "output_language": project.get("output_language", "Telugu"),
                "knowledge_references": references,
            },
        )
        st.success(
            f"Saved direction revision {saved['revision']} as DRAFT. "
            "Earlier approved directions are retained."
        )

with approval_tab:
    st.subheader("Approve the screenplay direction")
    directions = workflow.list_directions(project_id)
    if not directions:
        st.info("Select and save one or more approaches before requesting approval.")
    else:
        current_direction = directions[0]
        current_content = json.loads(current_direction["content_json"])
        st.markdown(
            f"**Latest revision:** {current_direction['revision']} · "
            f"**Status:** {current_direction['approval_status']}"
        )
        st.write(
            "Selected: "
            + ", ".join(
                approach_names.get(item, item) for item in current_content.get("approach_ids", [])
            )
        )
        if current_content.get("modification_notes"):
            st.write(current_content["modification_notes"])
        st.info(
            "Approving a direction records your decision; it does not generate a screenplay. "
            "This installation has no connected screenplay-generation model. Use the "
            "existing project-stage editor for an explicitly human-written draft."
        )
        if st.button(
            "Approve latest screenplay direction",
            disabled=current_direction["approval_status"] == "APPROVED",
            key=f"approve_direction_{project_id}",
        ):
            approved = workflow.approve_direction(project_id, int(current_direction["revision"]))
            st.success(f"Approved as immutable direction revision {approved['revision']}.")
        with st.expander("Direction revision history"):
            for direction in directions:
                detail = json.loads(direction["content_json"])
                st.markdown(
                    f"**Revision {direction['revision']} — "
                    f"{direction['approval_status']} — {direction['created_at']}**"
                )
                st.write(
                    ", ".join(
                        approach_names.get(item, item) for item in detail.get("approach_ids", [])
                    )
                )

with visual_tab:
    st.subheader("Project visual reference library")
    st.caption(
        "Upload images you have permission to use. References are guidance only, not "
        "proof of story events or finished storyboard art. Images are stored with this "
        "project and included in its cleanup backup."
    )
    reference_uploads = st.file_uploader(
        "Add visual references (PNG, JPEG, WEBP; up to 10 MB each)",
        type=["png", "jpg", "jpeg", "webp"],
        accept_multiple_files=True,
        key=f"reference_upload_{project_id}",
    )
    reference_category = st.text_input(
        "Reference category (for example: lighting, framing, location)",
        key=f"reference_category_{project_id}",
    )
    reference_notes = st.text_area(
        "Why these references are relevant",
        key=f"reference_notes_{project_id}",
        height=80,
    )
    reference_permission = st.checkbox(
        "I own these images or have permission to use them as visual references.",
        key=f"reference_permission_{project_id}",
    )
    if st.button(
        "Save uploaded visual references",
        disabled=not reference_uploads or not reference_permission,
        key=f"save_references_{project_id}",
    ):
        for upload in reference_uploads:
            image_data = upload.getvalue()
            try:
                details = validate_reference_image(image_data)
                reference_id = reference_repository.add_image(
                    project_id,
                    upload.name,
                    str(details["media_type"]),
                    str(details["sha256"]),
                    reference_category.strip(),
                    reference_notes.strip(),
                    image_data,
                )
                if reference_id is None:
                    st.info(f"{upload.name} is already in this project's reference library.")
                else:
                    st.success(f"Saved {upload.name} ({details['width']} x {details['height']}).")
            except (KeyError, ValueError) as error:
                st.error(f"Could not save {upload.name}: {error}")

    reference_query = st.text_input(
        "Search this project's reference labels and notes",
        key=f"reference_query_{project_id}",
    )
    saved_references = reference_repository.list_images(project_id, reference_query)
    if not saved_references:
        st.info("No matching user-uploaded visual references are stored for this project.")
    for reference in saved_references:
        st.image(
            reference["image_data"],
            caption=(
                f"USER-UPLOADED reference — {reference['file_name']} · "
                f"{reference['category'] or 'uncategorized'}"
            ),
        )
        if reference["notes"]:
            st.caption(reference["notes"])
