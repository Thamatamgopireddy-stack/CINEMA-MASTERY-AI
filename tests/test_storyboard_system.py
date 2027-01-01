import base64
import json
from io import BytesIO
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

from src.db import Database
from src.story_workflow import StoryWorkflow
from src.storyboard import (
    ConfiguredImageProvider,
    ScreenplayShot,
    StoryboardFrame,
    build_graphite_prompt,
    parse_approved_screenplay,
)
from src.storyboard_export import (
    storyboard_index_json,
    storyboard_index_markdown,
    storyboard_pdf_export,
)
from src.storyboard_service import StoryboardService

SCREENPLAY = """# Approved screenplay

## Scene 1 - INT. SMALL HOUSE - NIGHT
Ravi waits by the door.

### Shot 1A - Establishing wide
Ravi stands frame left. The door is at frame right.

### Shot 1B - Insert
Ravi's hand reaches for the latch.

## Scene 2 - EXT. COURTYARD - DAWN
Meena looks toward the gate.

### Shot 2A - Wide
Meena crosses left to right.
"""


def create_approved_project(tmp_path: Path) -> tuple[Database, int]:
    database = Database(tmp_path / "cinema.db")
    workflow = StoryWorkflow(database)
    project_id = workflow.create_project("Storyboard Test", "Original source story")
    direction = workflow.save_direction(
        project_id,
        {"approach_ids": ["visual_storytelling"], "output_language": "Telugu"},
    )
    workflow.approve_direction(project_id, int(direction["revision"]))
    workflow.update_stage(
        project_id,
        "04",
        SCREENPLAY,
        "APPROVED",
    )
    workflow.update_stage(
        project_id,
        "03",
        "# Character Profiles\n\nRavi: approved costume is a dark jacket.",
        "APPROVED",
    )
    service = StoryboardService(database)
    for scene in service.screenplay(project_id)["scenes"]:
        service.save_scene_analysis(
            project_id,
            scene.scene_number,
            f"Emotional purpose for scene {scene.scene_number}.",
            f"Essential visual information for scene {scene.scene_number}.",
        )
    return database, project_id


def complete_panel_fields() -> dict[str, str]:
    return {
        "visual_description": "Ravi reaches toward the door latch.",
        "camera_framing": "Medium close-up",
        "camera_angle": "Eye level",
        "camera_position": "Inside house, facing the door",
        "lens_suggestion": "50mm natural perspective",
        "character_positions": "Ravi frame left; door frame right.",
        "body_language": "Ravi's shoulder is tense; hand hesitates.",
        "background_details": "Plain house interior, doorway visible.",
        "lighting": "Dim practical light from frame left.",
        "composition": "Door latch held in negative space.",
        "screen_direction": "Ravi reaches left-to-right.",
        "camera_movement": "Locked; hold on hesitation.",
        "emotional_purpose": "Hold suspense before the door opens.",
        "continuity_notes": "Dark jacket; hand approaches from frame left.",
    }


def test_parser_extracts_explicit_scene_and_shot_units_only():
    scenes = parse_approved_screenplay(SCREENPLAY)

    assert len(scenes) == 2
    assert [scene.scene_number for scene in scenes] == [1, 2]
    assert [shot.shot_number for shot in scenes[0].shots] == ["1A", "1B"]
    assert scenes[0].complete_text.startswith("Scene 1 - INT. SMALL HOUSE")
    assert "Ravi's hand reaches for the latch." in scenes[0].shots[1].shot_text
    assert len(scenes[0].complete_text) > len(scenes[0].shots[0].shot_text)


def test_duplicate_explicit_shot_numbers_are_rejected():
    screenplay = """## Scene 1 - INT. ROOM - DAY
### Shot 1A - Wide
Action one.
### Shot 1A - Insert
Action two.
"""

    with pytest.raises(ValueError, match="Duplicate shot number"):
        parse_approved_screenplay(screenplay)


def test_storyboard_requires_approved_screenplay(tmp_path):
    database = Database(tmp_path / "cinema.db")
    workflow = StoryWorkflow(database)
    project_id = workflow.create_project("Draft", "Source")
    service = StoryboardService(database)

    with pytest.raises(ValueError, match="APPROVED"):
        service.screenplay(project_id)


def test_panels_are_bound_to_actual_approved_shots_and_indexed(tmp_path):
    database, project_id = create_approved_project(tmp_path)
    service = StoryboardService(database)
    shot = service.shots(project_id)[0]
    frame = StoryboardFrame(
        scene_number=shot.scene_number,
        shot_number=shot.shot_number,
        visual_description=complete_panel_fields()["visual_description"],
        camera_framing="Medium close-up",
        camera_movement="Locked",
        character_positions="Ravi left.",
        background_details="House interior.",
        lighting="Practical from left.",
        continuity_notes="Dark jacket.",
        image_prompt="",
        camera_angle="Eye level",
        camera_position="Inside house",
        lens_suggestion="50mm",
        body_language="Tense hand",
        composition="Latch in negative space",
        screen_direction="Left to right",
        emotional_purpose="Suspense",
        scene_heading=shot.scene_heading,
        source_shot_text=shot.shot_text,
        scene_emotional_purpose="Emotional purpose for scene 1.",
        scene_visual_information="Essential visual information for scene 1.",
    )
    prompt = build_graphite_prompt(
        frame,
        service.character_reference(project_id),
    )
    panel_id = service.save_panel(
        project_id,
        shot,
        complete_panel_fields(),
        prompt,
        service.character_reference(project_id),
    )
    index = service.index(project_id)

    assert panel_id > 0
    assert [entry["status"] for entry in index] == [
        "PANEL CREATED",
        "NOT REVIEWED",
        "NOT REVIEWED",
    ]
    assert index[0]["panel_number"] == 1
    assert index[0]["panel"]["source_shot_text"] == shot.shot_text
    assert "black-and-white graphite pencil" in prompt.lower()
    assert "not anime" in prompt.lower()
    assert "dark jacket" in prompt
    assert "Emotional purpose for scene 1" in prompt
    assert "Essential visual information for scene 1" in prompt
    assert index[0]["complete_scene_text"].startswith("Scene 1")


def test_fake_or_unapproved_shot_cannot_create_panel(tmp_path):
    database, project_id = create_approved_project(tmp_path)
    service = StoryboardService(database)
    fake = ScreenplayShot(
        scene_number=99,
        scene_heading="INT. INVENTED ROOM - NIGHT",
        shot_number="99A",
        scene_text="Invented scene",
        shot_text="Invented shot",
        shot_heading="Shot 99A",
    )

    with pytest.raises(ValueError, match="explicitly numbered shot"):
        service.save_panel_decision(project_id, fake, False, "No panel")


def test_no_panel_decision_is_tracked_without_fabricated_panel(tmp_path):
    database, project_id = create_approved_project(tmp_path)
    service = StoryboardService(database)
    shot = service.shots(project_id)[1]

    service.save_panel_decision(
        project_id,
        shot,
        False,
        "Static insert is clear from screenplay and needs no panel.",
    )
    index = service.index(project_id)

    assert index[1]["status"] == "NO PANEL REQUIRED"
    assert index[1]["panel"] is None


def test_panel_numbers_are_sequential_and_updating_does_not_duplicate(tmp_path):
    database, project_id = create_approved_project(tmp_path)
    service = StoryboardService(database)
    first, second = service.shots(project_id)[:2]

    first_id = service.save_panel(
        project_id,
        first,
        complete_panel_fields(),
        "First panel prompt",
    )
    updated_first_id = service.save_panel(
        project_id,
        first,
        complete_panel_fields(),
        "Updated first panel prompt",
    )
    second_id = service.save_panel(
        project_id,
        second,
        complete_panel_fields(),
        "Second panel prompt",
    )

    panels = service.list_panels(project_id)
    assert first_id == updated_first_id
    assert second_id != first_id
    assert [panel["panel_number"] for panel in panels] == [1, 2]
    assert len(panels) == 2
    assert panels[0]["image_prompt"] == "Updated first panel prompt"
    assert service.panel_number(project_id, first) == 1
    assert service.panel_number(project_id, service.shots(project_id)[2]) == 3


def test_scene_without_shot_is_indexed_as_missing_not_invented(tmp_path):
    database, project_id = create_approved_project(tmp_path)
    workflow = StoryWorkflow(database)
    workflow.update_stage(
        project_id,
        "04",
        """## Scene 1 - INT. ROOM - DAY
This scene has no explicit shot label.
""",
        "REVISED",
    )
    workflow.update_stage(
        project_id,
        "04",
        """## Scene 1 - INT. ROOM - DAY
This scene has no explicit shot label.
""",
        "APPROVED",
    )
    service = StoryboardService(database)
    service.save_scene_analysis(
        project_id,
        1,
        "An unresolved quiet beat.",
        "The character waits by the doorway.",
    )

    index = service.index(project_id)

    assert len(index) == 1
    assert index[0]["shot_number"] == "—"
    assert index[0]["status"] == "NO EXPLICIT SHOTS — REVISE SCREENPLAY"
    assert index[0]["scene_emotional_purpose"] == "An unresolved quiet beat."
    assert index[0]["panel"] is None


def test_changed_approved_shot_is_flagged_as_source_mismatch(tmp_path):
    database, project_id = create_approved_project(tmp_path)
    service = StoryboardService(database)
    shot = service.shots(project_id)[0]
    service.save_panel(
        project_id,
        shot,
        complete_panel_fields(),
        "Graphite prompt",
    )
    with database.connect() as connection:
        connection.execute(
            """
            UPDATE project_stages
            SET content_markdown=replace(content_markdown, 'Ravi stands frame left',
                                         'Ravi stands frame right')
            WHERE project_id=? AND stage_number='04'
            """,
            (project_id,),
        )

    index = service.index(project_id)

    assert index[0]["status"] == "SOURCE MISMATCH"


def test_panel_requires_every_production_field(tmp_path):
    database, project_id = create_approved_project(tmp_path)
    service = StoryboardService(database)
    shot = service.shots(project_id)[0]

    with pytest.raises(ValueError, match="camera_angle"):
        service.save_panel(
            project_id,
            shot,
            {"visual_description": "Action"},
            "Graphite prompt",
        )


def test_storyboard_index_and_pdf_keep_panels_separate(tmp_path):
    database, project_id = create_approved_project(tmp_path)
    service = StoryboardService(database)
    shot = service.shots(project_id)[0]
    prompt = build_graphite_prompt(
        StoryboardFrame(
            scene_number=shot.scene_number,
            shot_number=shot.shot_number,
            visual_description="Ravi reaches for the latch.",
            camera_framing="Medium",
            camera_movement="Locked",
            character_positions="Ravi left.",
            background_details="Interior",
            lighting="Practical",
            continuity_notes="Dark jacket",
            image_prompt="",
            camera_angle="Eye level",
            camera_position="Inside",
            lens_suggestion="50mm",
            body_language="Hesitant",
            composition="Door in negative space",
            screen_direction="Left to right",
            emotional_purpose="Suspense",
            scene_heading=shot.scene_heading,
            source_shot_text=shot.shot_text,
            scene_emotional_purpose="Emotional purpose for scene 1.",
            scene_visual_information="Essential visual information for scene 1.",
        )
    )
    service.save_panel(
        project_id,
        shot,
        complete_panel_fields(),
        prompt,
    )
    entries = service.index(project_id)
    markdown = storyboard_index_markdown("Storyboard Test", entries)
    index_json = json.loads(storyboard_index_json("Storyboard Test", entries))
    pdf_path = storyboard_pdf_export(
        "Storyboard Test",
        entries,
        tmp_path / "storyboard.pdf",
    )

    pdf = pymupdf.open(pdf_path)
    page_text = [page.get_text() for page in pdf]
    assert "| 1 | 1A | PANEL CREATED |" in markdown
    assert "PANEL CREATED" in markdown
    assert "### Full image-generation prompt" in markdown
    assert index_json["shots"][0]["panel"]["image_prompt"] == prompt
    assert len(pdf) == 3
    assert "PENDING IMAGE" in page_text[1]
    assert "Ravi reaches for the latch" in page_text[2]
    assert "black-and-white graphite pencil" in page_text[2]


def test_configured_image_provider_writes_image_only_when_provider_returns_image(
    tmp_path,
    monkeypatch,
):
    class FakeResponse:
        headers = {}

        def raise_for_status(self):
            return None

        def json(self):
            image_bytes = BytesIO()
            Image.new("RGB", (2, 2), "white").save(image_bytes, format="PNG")
            return {"image_base64": base64.b64encode(image_bytes.getvalue()).decode()}

    monkeypatch.setattr("src.storyboard.httpx.post", lambda *args, **kwargs: FakeResponse())
    provider = ConfiguredImageProvider(
        "https://images.example/api",
        "test-key",
        "test-provider",
    )
    path = tmp_path / "generated.png"

    status = provider.generate("graphite panel", str(path))

    assert status == "GENERATED"
    with Image.open(path) as image:
        assert image.size == (2, 2)
