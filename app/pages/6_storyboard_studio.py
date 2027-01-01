import re
import sqlite3
import sys
from pathlib import Path

import streamlit as st

project_root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(project_root))

from src.config import get_settings  # noqa: E402
from src.db import Database  # noqa: E402
from src.export import available_export_path  # noqa: E402
from src.storyboard import (  # noqa: E402
    ConfiguredImageProvider,
    StoryboardFrame,
    build_graphite_prompt,
)
from src.storyboard_export import (  # noqa: E402
    storyboard_index_json,
    storyboard_index_markdown,
    storyboard_pdf_export,
)
from src.storyboard_service import StoryboardService  # noqa: E402

st.set_page_config(page_title="Storyboard Studio", layout="wide")
st.title("Professional Storyboard Studio")
st.caption(
    "Panels are created only from explicit shots in an APPROVED screenplay. "
    "No scene or shot is invented to fill a storyboard."
)

settings = get_settings()
database = Database(settings.resolved(settings.sqlite_path))
service = StoryboardService(database)

with database.connect() as connection:
    projects = [
        dict(row)
        for row in connection.execute(
            "SELECT id, title FROM projects ORDER BY id DESC"
        )
    ]

if not projects:
    st.info("Create a movie project and screenplay before using the storyboard studio.")
    st.stop()

project_id = st.selectbox(
    "Movie project",
    [project["id"] for project in projects],
    format_func=lambda value: next(
        project["title"] for project in projects if project["id"] == value
    ),
)
project_title = next(
    project["title"] for project in projects if project["id"] == project_id
)

try:
    screenplay = service.screenplay(project_id)
except ValueError as error:
    st.warning(str(error))
    st.info(
        "Open Film Project Stages, complete stage 04 with screenplay scene headings "
        "and explicit shot labels, then set the screenplay status to APPROVED."
    )
    st.stop()

scenes = screenplay["scenes"]
all_shots = [shot for scene in scenes for shot in scene.shots]
if not all_shots:
    st.warning(
        "The approved screenplay contains scenes but no explicit shot divisions. "
        "Add shot labels (for example, '### Shot 1A - Establishing wide') to the "
        "screenplay and approve its revised version. The storyboard studio will not "
        "invent shots. You can still review the scenes and export the coverage index."
    )

approved_reference = service.character_reference(project_id)
if approved_reference:
    st.success("Approved Character Profiles are attached as the consistent design reference.")
else:
    st.warning(
        "No APPROVED Character Profiles stage found. Character appearance will not be "
        "invented. Add approved design references to stage 03 for film-wide consistency."
    )

tab_create, tab_index, tab_export = st.tabs(
    ["Scene and panel production", "Storyboard index", "Export storyboard PDF"]
)

with tab_create:
    selected_scene_number = st.selectbox(
        "Scene",
        [scene.scene_number for scene in scenes],
        format_func=lambda number: next(
            f"Scene {scene.scene_number}: {scene.heading}"
            for scene in scenes
            if scene.scene_number == number
        ),
    )
    scene = next(
        scene for scene in scenes if scene.scene_number == selected_scene_number
    )
    saved_scene_analysis = service.get_scene_analysis(
        project_id,
        scene.scene_number,
    )
    st.subheader("Complete approved scene")
    st.text_area(
        "Read the full scene before designing panels",
        scene.complete_text,
        height=250,
        disabled=True,
        key=f"complete_scene_{project_id}_{scene.scene_number}_{screenplay['revision']}",
    )
    scene_emotion = st.text_area(
        "Scene emotional purpose",
        placeholder="Describe the approved scene's emotional change or audience experience.",
        value=(
            saved_scene_analysis["emotional_purpose"]
            if saved_scene_analysis
            else ""
        ),
        help="This is a user-authored analysis, not an automatically inferred story fact.",
        key=f"scene_emotion_{project_id}_{scene.scene_number}_{screenplay['revision']}",
    )
    visual_information = st.text_area(
        "Essential visual information",
        placeholder="What must the audience see or understand in this scene?",
        value=(
            saved_scene_analysis["visual_information"]
            if saved_scene_analysis
            else ""
        ),
        key=f"scene_visual_{project_id}_{scene.scene_number}_{screenplay['revision']}",
    )
    if st.button(
        "Save complete-scene analysis",
        key=f"save_scene_analysis_{project_id}_{scene.scene_number}_{screenplay['revision']}",
    ):
        try:
            service.save_scene_analysis(
                project_id,
                scene.scene_number,
                scene_emotion,
                visual_information,
            )
            st.success(
                "Scene analysis saved against the exact approved screenplay scene."
            )
            saved_scene_analysis = service.get_scene_analysis(
                project_id,
                scene.scene_number,
            )
        except ValueError as error:
            st.error(str(error))
    if saved_scene_analysis:
        st.success("Scene purpose and essential visual information are recorded.")
    else:
        st.warning(
            "Save the complete-scene analysis before making shot-panel decisions."
        )

    scene_shots = list(scene.shots)
    if not scene_shots:
        st.warning(
            "This scene has no explicitly numbered screenplay shots, so no panel can "
            "be created. Revise and re-approve the screenplay shot division."
        )
    else:
        shot_labels = [
            f"Shot {shot.shot_number}: {shot.shot_heading}" for shot in scene_shots
        ]
        selected_label = st.selectbox("Approved screenplay shot", shot_labels)
        selected_index = shot_labels.index(selected_label)
        shot = scene_shots[selected_index]
        with st.expander("Exact source shot text"):
            st.text(shot.shot_heading + "\n" + shot.shot_text)

        requires_panel = st.radio(
            "Does this screenplay shot need a storyboard panel?",
            ["Yes — create panel", "No — record reason"],
            horizontal=True,
            key=f"panel_decision_{project_id}_{scene.scene_number}_{shot.shot_number}_{screenplay['revision']}",
        )
        panel_required = requires_panel.startswith("Yes")
        decision_reason = st.text_input(
            "Panel decision reason",
            value=(
                "Panel required to communicate the approved shot visually."
                if panel_required
                else ""
            ),
        )

        if not panel_required:
            if st.button("Record no-panel decision"):
                try:
                    service.save_panel_decision(
                        project_id,
                        shot,
                        False,
                        decision_reason,
                    )
                    st.success(
                        f"Recorded that scene {shot.scene_number}, shot "
                        f"{shot.shot_number} does not require a panel."
                    )
                except (KeyError, ValueError, sqlite3.Error) as error:
                    st.error(str(error))

        else:
            st.subheader("Panel production details")
            col1, col2 = st.columns(2)
            with col1:
                visual = st.text_area(
                    "Visual action / information",
                    value=shot.shot_text,
                    key=f"visual_{project_id}_{shot.scene_number}_{shot.shot_number}_{screenplay['revision']}",
                )
                shot_size = st.text_input(
                    "Shot size",
                    placeholder="Wide / medium / close-up / insert",
                )
                camera_angle = st.text_input(
                    "Camera angle",
                    placeholder="Eye level / high / low / over-the-shoulder",
                )
                camera_position = st.text_input(
                    "Camera position",
                    placeholder="Position relative to characters and set",
                )
                lens = st.text_input(
                    "Lens suggestion",
                    placeholder="Focal length or perspective; optional suggestion label",
                )
                character_positions = st.text_area(
                    "Character positions",
                    placeholder="Positions, eyelines, distance and screen placement",
                )
                body_language = st.text_area(
                    "Character body language",
                    placeholder="Visible gesture, posture and action",
                )
            with col2:
                background = st.text_area("Background details")
                lighting = st.text_area(
                    "Lighting",
                    placeholder="Direction, source and contrast",
                )
                composition = st.text_area(
                    "Composition",
                    placeholder="Visual hierarchy, negative space, depth and balance",
                )
                screen_direction = st.text_input(
                    "Screen direction",
                    placeholder="For example: character travels left-to-right",
                )
                movement = st.text_input(
                    "Camera movement",
                    placeholder="Locked, pan, tilt, track; include movement purpose",
                )
                emotional_purpose = st.text_area(
                    "Shot emotional purpose",
                    value=scene_emotion,
                    placeholder="What should this shot make the audience feel or notice?",
                )
                continuity = st.text_area(
                    "Continuity notes",
                    placeholder="Costume, prop, position, eyeline or screen direction",
                )

            character_reference = st.text_area(
                "Additional approved character / costume / prop reference",
                value=approved_reference,
                help=(
                    "Use stable approved reference text. Do not invent missing appearance "
                    "details; keep this consistent between panels."
                ),
                key=f"character_reference_{project_id}_{shot.scene_number}_{shot.shot_number}_{screenplay['revision']}",
            )

            fields = {
                "visual_description": visual,
                "camera_framing": shot_size,
                "camera_angle": camera_angle,
                "camera_position": camera_position,
                "lens_suggestion": lens,
                "character_positions": character_positions,
                "body_language": body_language,
                "background_details": background,
                "lighting": lighting,
                "composition": composition,
                "screen_direction": screen_direction,
                "camera_movement": movement,
                "emotional_purpose": emotional_purpose,
                "continuity_notes": continuity,
            }
            frame = StoryboardFrame(
                scene_number=shot.scene_number,
                shot_number=shot.shot_number,
                visual_description=visual,
                camera_framing=shot_size,
                camera_movement=movement,
                character_positions=character_positions,
                background_details=background,
                lighting=lighting,
                continuity_notes=continuity,
                image_prompt="",
                panel_number=service.panel_number(project_id, shot),
                camera_angle=camera_angle,
                camera_position=camera_position,
                lens_suggestion=lens,
                body_language=body_language,
                composition=composition,
                screen_direction=screen_direction,
                emotional_purpose=emotional_purpose,
                scene_heading=shot.scene_heading,
                source_shot_text=shot.shot_text,
                screenplay_stage_id=int(screenplay["id"]),
                screenplay_revision=int(screenplay["revision"]),
                character_design_reference=character_reference,
                scene_emotional_purpose=(
                    saved_scene_analysis["emotional_purpose"]
                    if saved_scene_analysis
                    else ""
                ),
                scene_visual_information=(
                    saved_scene_analysis["visual_information"]
                    if saved_scene_analysis
                    else ""
                ),
            )
            prompt = build_graphite_prompt(frame)
            st.subheader("Separate-panel graphite prompt")
            st.code(prompt, language="text")

            if st.button("Save storyboard panel", type="primary"):
                try:
                    if not decision_reason.strip():
                        raise ValueError("Explain why this shot needs a panel.")
                    panel_id = service.save_panel(
                        project_id,
                        shot,
                        fields,
                        prompt,
                        character_design_reference=character_reference,
                    )
                    st.success(
                        f"Saved panel for Scene {shot.scene_number}, Shot "
                        f"{shot.shot_number}. Panel numbering is assigned sequentially."
                    )
                    st.session_state["last_saved_panel"] = {
                        "id": panel_id,
                        "scene_number": shot.scene_number,
                        "shot_number": shot.shot_number,
                        "screenplay_stage_id": int(screenplay["id"]),
                        "screenplay_revision": int(screenplay["revision"]),
                    }
                except (KeyError, ValueError, sqlite3.Error) as error:
                    st.error(str(error))

            image_configured = bool(
                settings.image_provider
                and settings.image_api_url
                and settings.image_api_key
            )
            if image_configured:
                if st.button("Generate image from saved prompt"):
                    saved_panel_ref = st.session_state.get("last_saved_panel")
                    current_ref = {
                        "scene_number": shot.scene_number,
                        "shot_number": shot.shot_number,
                        "screenplay_stage_id": int(screenplay["id"]),
                        "screenplay_revision": int(screenplay["revision"]),
                    }
                    if not saved_panel_ref or any(
                        saved_panel_ref.get(key) != value
                        for key, value in current_ref.items()
                    ):
                        st.error("Save the panel first.")
                    else:
                        try:
                            panel_id = int(saved_panel_ref["id"])
                            saved_panel = service.get_panel(panel_id)
                            if not saved_panel:
                                raise ValueError("Saved storyboard panel was not found.")
                            provider = ConfiguredImageProvider(
                                settings.image_api_url,
                                settings.image_api_key,
                                settings.image_provider,
                            )
                            output_dir = (
                                settings.resolved(Path("data/storyboards"))
                                / f"project-{project_id}"
                            )
                            output = available_export_path(
                                output_dir,
                                f"panel-{panel_id:05d}",
                                ".png",
                            )
                            status = provider.generate(
                                saved_panel["image_prompt"],
                                str(output),
                            )
                            if status == "GENERATED":
                                service.save_generated_image(panel_id, output)
                                st.success(f"Image generated and saved to {output}.")
                        except (OSError, RuntimeError, ValueError) as error:
                            st.error(f"Image provider failed: {error}")
            else:
                st.info(
                    "PENDING IMAGE — no image provider is configured. The full prompt "
                    "will be saved; no generated image will be claimed."
                )

with tab_index:
    try:
        entries = service.index(project_id)
    except (ValueError, sqlite3.Error) as error:
        st.error(f"Could not build storyboard index: {error}")
        entries = []
    if entries:
        for entry in entries:
            heading = (
                f"Scene {entry['scene_number']} / Shot {entry['shot_number']} — "
                f"{entry['status']}"
            )
            if entry["panel_number"]:
                heading += f" — Panel {entry['panel_number']:03d}"
            with st.expander(heading):
                st.caption(entry["scene_heading"])
                st.markdown("**Exact screenplay shot text**")
                st.text(entry["source_shot_text"])
                if entry["panel"]:
                    panel = entry["panel"]
                    st.markdown(f"**Panel {panel['panel_number']:03d}**")
                    if (
                        panel.get("image_status") == "GENERATED"
                        and panel.get("image_file_path")
                        and Path(panel["image_file_path"]).is_file()
                    ):
                        st.image(panel["image_file_path"])
                    elif panel.get("image_status") == "GENERATED":
                        st.warning(
                            "GENERATED IMAGE FILE MISSING — regenerate the image or "
                            "restore its file."
                        )
                    else:
                        st.warning("PENDING IMAGE — prompt saved; no image generated.")
                    st.code(panel["image_prompt"], language="text")
                    st.write(
                        f"**Shot:** {panel['camera_framing']} | "
                        f"**Angle:** {panel['camera_angle']} | "
                        f"**Lens:** {panel['lens_suggestion']}"
                    )
                    st.write(f"**Composition:** {panel['composition']}")
                    st.write(f"**Emotional purpose:** {panel['emotional_purpose']}")
                    st.write(f"**Continuity:** {panel['continuity_notes']}")
                elif entry["decision_reason"]:
                    st.write(entry["decision_reason"])
    else:
        if entries:
            for entry in entries:
                st.warning(
                    f"Scene {entry['scene_number']}: {entry['status']} — "
                    f"{entry['scene_heading']}"
                )
        else:
            st.info("No explicit screenplay shots found to index.")

with tab_export:
    entries = service.index(project_id)
    index_markdown = storyboard_index_markdown(project_title, entries)
    st.markdown(index_markdown)
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", project_title).strip("_") or "film"
    st.download_button(
        "Download storyboard index (Markdown)",
        index_markdown,
        file_name=f"{slug}-storyboard-index.md",
        mime="text/markdown",
    )
    index_json = storyboard_index_json(project_title, entries)
    st.download_button(
        "Download storyboard index (JSON)",
        index_json,
        file_name=f"{slug}-storyboard-index.json",
        mime="application/json",
    )
    if st.button("Build storyboard PDF"):
        try:
            output = available_export_path(
                settings.resolved(Path("exports/storyboards")),
                f"{slug}-storyboard",
                ".pdf",
            )
            storyboard_pdf_export(project_title, entries, output)
            st.success(f"PDF created: {output}")
            st.download_button(
                "Download storyboard PDF",
                output.read_bytes(),
                file_name=output.name,
                mime="application/pdf",
                key=f"download_storyboard_pdf_{project_id}",
            )
        except (OSError, ValueError, sqlite3.Error) as error:
            st.error(f"PDF export failed: {error}")
