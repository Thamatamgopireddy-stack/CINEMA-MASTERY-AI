from pathlib import Path

from src.db import Database
from src.storyboard import ScreenplayShot, parse_approved_screenplay


class StoryboardService:
    def __init__(self, database: Database) -> None:
        self.database = database

    def screenplay(self, project_id: int) -> dict:
        with self.database.connect() as connection:
            row = connection.execute(
                """
                SELECT id, stage_number, stage_name, content_markdown,
                       approval_status, revision
                FROM project_stages
                WHERE project_id=? AND stage_number='04'
                """,
                (project_id,),
            ).fetchone()
        if row is None:
            raise ValueError("This project has no Screenplay stage.")
        stage = dict(row)
        if stage["approval_status"] != "APPROVED":
            raise ValueError(
                "Storyboard production is locked until the screenplay stage is "
                f"APPROVED (current status: {stage['approval_status']})."
            )
        scenes = parse_approved_screenplay(stage["content_markdown"])
        if not scenes:
            raise ValueError(
                "No screenplay scene headings were found. Use scene headings such as "
                "'INT. HOUSE - NIGHT' or '## Scene 1 - INT. HOUSE - NIGHT'."
            )
        return {**stage, "scenes": scenes}

    def shots(self, project_id: int) -> list[ScreenplayShot]:
        stage = self.screenplay(project_id)
        shots = [
            shot
            for scene in stage["scenes"]
            for shot in scene.shots
        ]
        return shots

    def approved_character_reference(self, project_id: int) -> str:
        with self.database.connect() as connection:
            row = connection.execute(
                """
                SELECT content_markdown FROM project_stages
                WHERE project_id=? AND stage_number='03'
                  AND approval_status='APPROVED'
                """,
                (project_id,),
            ).fetchone()
        if row is None:
            return ""
        return str(row["content_markdown"])

    def get_scene_analysis(self, project_id: int, scene_number: int) -> dict | None:
        stage = self.screenplay(project_id)
        with self.database.connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM storyboard_scene_analysis
                WHERE project_id=? AND screenplay_stage_id=? AND screenplay_revision=?
                  AND scene_number=?
                """,
                (project_id, stage["id"], stage["revision"], scene_number),
            ).fetchone()
            return dict(row) if row else None

    def save_scene_analysis(
        self,
        project_id: int,
        scene_number: int,
        emotional_purpose: str,
        visual_information: str,
    ) -> int:
        stage = self.screenplay(project_id)
        scene = next(
            (
                scene
                for scene in stage["scenes"]
                if scene.scene_number == scene_number
            ),
            None,
        )
        if scene is None:
            raise ValueError(
                "Scene analysis must refer to a scene in the approved screenplay."
            )
        if not emotional_purpose.strip() or not visual_information.strip():
            raise ValueError(
                "Record both the scene emotional purpose and essential visual information."
            )
        with self.database.connect() as connection:
            connection.execute(
                """
                INSERT INTO storyboard_scene_analysis(
                    project_id, screenplay_stage_id, screenplay_revision,
                    scene_number, scene_heading, complete_scene_text,
                    emotional_purpose, visual_information
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(
                    project_id, screenplay_stage_id, screenplay_revision, scene_number
                ) DO UPDATE SET
                    scene_heading=excluded.scene_heading,
                    complete_scene_text=excluded.complete_scene_text,
                    emotional_purpose=excluded.emotional_purpose,
                    visual_information=excluded.visual_information,
                    updated_at=CURRENT_TIMESTAMP
                """,
                (
                    project_id,
                    stage["id"],
                    stage["revision"],
                    scene.scene_number,
                    scene.heading,
                    scene.complete_text,
                    emotional_purpose.strip(),
                    visual_information.strip(),
                ),
            )
            row = connection.execute(
                """
                SELECT id FROM storyboard_scene_analysis
                WHERE project_id=? AND screenplay_stage_id=? AND screenplay_revision=?
                  AND scene_number=?
                """,
                (project_id, stage["id"], stage["revision"], scene_number),
            ).fetchone()
            return int(row["id"])

    def panel_decisions(self, project_id: int) -> list[dict]:
        stage = self.screenplay(project_id)
        with self.database.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT * FROM storyboard_shot_decisions
                    WHERE project_id=? AND screenplay_stage_id=? AND screenplay_revision=?
                    ORDER BY scene_number, shot_number
                    """,
                    (project_id, stage["id"], stage["revision"]),
                )
            ]

    def save_panel_decision(
        self,
        project_id: int,
        shot: ScreenplayShot,
        requires_panel: bool,
        reason: str,
    ) -> int:
        stage = self.screenplay(project_id)
        shot = self._find_approved_shot(stage, shot)
        if not self.get_scene_analysis(project_id, shot.scene_number):
            raise ValueError(
                "Record the complete scene's emotional purpose and visual information "
                "before deciding which shots need panels."
            )
        if requires_panel and not reason.strip():
            reason = "Panel required for the selected screenplay shot."
        if not requires_panel and not reason.strip():
            raise ValueError("Explain why this shot does not need a storyboard panel.")
        with self.database.connect() as connection:
            connection.execute(
                """
                INSERT INTO storyboard_shot_decisions(
                    project_id, screenplay_stage_id, screenplay_revision,
                    scene_number, shot_number, requires_panel, reason,
                    scene_heading, shot_heading, shot_text
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(
                    project_id, screenplay_stage_id, screenplay_revision,
                    scene_number, shot_number
                ) DO UPDATE SET
                    requires_panel=excluded.requires_panel,
                    reason=excluded.reason,
                    scene_heading=excluded.scene_heading,
                    shot_heading=excluded.shot_heading,
                    shot_text=excluded.shot_text,
                    updated_at=CURRENT_TIMESTAMP
                """,
                (
                    project_id,
                    stage["id"],
                    stage["revision"],
                    shot.scene_number,
                    shot.shot_number,
                    int(requires_panel),
                    reason.strip(),
                    shot.scene_heading,
                    shot.shot_heading,
                    shot.shot_text,
                ),
            )
            row = connection.execute(
                """
                SELECT id FROM storyboard_shot_decisions
                WHERE project_id=? AND screenplay_stage_id=? AND screenplay_revision=?
                  AND scene_number=? AND shot_number=?
                """,
                (
                    project_id,
                    stage["id"],
                    stage["revision"],
                    shot.scene_number,
                    shot.shot_number,
                ),
            ).fetchone()
            return int(row["id"])

    def save_panel(
        self,
        project_id: int,
        shot: ScreenplayShot,
        fields: dict[str, str],
        image_prompt: str,
        character_design_reference: str = "",
    ) -> int:
        stage = self.screenplay(project_id)
        shot = self._find_approved_shot(stage, shot)
        if not shot.shot_text.strip():
            raise ValueError("The screenplay shot has no shot text to storyboard.")
        if not self.get_scene_analysis(project_id, shot.scene_number):
            raise ValueError(
                "Record scene emotional purpose and visual information before panel creation."
            )
        scene_analysis = self.get_scene_analysis(project_id, shot.scene_number)
        required_fields = (
            "visual_description",
            "camera_framing",
            "camera_angle",
            "camera_position",
            "lens_suggestion",
            "character_positions",
            "body_language",
            "background_details",
            "lighting",
            "composition",
            "screen_direction",
            "camera_movement",
            "emotional_purpose",
            "continuity_notes",
        )
        missing = [key for key in required_fields if not fields.get(key, "").strip()]
        if missing:
            raise ValueError(
                "Complete all panel fields before saving: " + ", ".join(missing)
            )
        if not image_prompt.strip():
            raise ValueError("Save the full image-generation prompt with the panel.")

        with self.database.connect() as connection:
            existing = connection.execute(
                """
                SELECT id, panel_number FROM storyboard_frames
                WHERE project_id=? AND screenplay_stage_id=? AND screenplay_revision=?
                  AND scene_number=? AND shot_number=?
                ORDER BY panel_number LIMIT 1
                """,
                (
                    project_id,
                    stage["id"],
                    stage["revision"],
                    shot.scene_number,
                    shot.shot_number,
                ),
            ).fetchone()
            if existing:
                panel_id = int(existing["id"])
                panel_number = int(existing["panel_number"])
                connection.execute(
                    """
                    UPDATE storyboard_frames SET
                        visual_description=?, camera_framing=?, camera_movement=?,
                        character_positions=?, background_details=?, lighting=?,
                        continuity_notes=?, image_prompt=?, panel_number=?,
                        camera_angle=?, camera_position=?, lens_suggestion=?,
                        body_language=?, composition=?, screen_direction=?,
                        emotional_purpose=?, scene_heading=?, source_shot_text=?,
                        screenplay_stage_id=?, screenplay_revision=?,
                        character_design_reference=?,
                        scene_emotional_purpose=?, scene_visual_information=?,
                        panel_status='DRAFT', image_status='PROMPT_ONLY'
                    WHERE id=?
                    """,
                    (
                        fields["visual_description"],
                        fields["camera_framing"],
                        fields["camera_movement"],
                        fields["character_positions"],
                        fields["background_details"],
                        fields["lighting"],
                        fields["continuity_notes"],
                        image_prompt,
                        panel_number,
                        fields["camera_angle"],
                        fields["camera_position"],
                        fields["lens_suggestion"],
                        fields["body_language"],
                        fields["composition"],
                        fields["screen_direction"],
                        fields["emotional_purpose"],
                        shot.scene_heading,
                        shot.shot_text,
                        stage["id"],
                        stage["revision"],
                        character_design_reference,
                        scene_analysis["emotional_purpose"],
                        scene_analysis["visual_information"],
                        panel_id,
                    ),
                )
            else:
                panel_number = int(
                    connection.execute(
                        "SELECT COALESCE(MAX(panel_number), 0) + 1 FROM storyboard_frames "
                        "WHERE project_id=?",
                        (project_id,),
                    ).fetchone()[0]
                )
                cursor = connection.execute(
                    """
                    INSERT INTO storyboard_frames(
                        project_id, scene_number, shot_number,
                        visual_description, camera_framing, camera_movement,
                        character_positions, background_details, lighting,
                        continuity_notes, image_prompt, image_status,
                        panel_number, camera_angle, camera_position,
                        lens_suggestion, body_language, composition,
                        screen_direction, emotional_purpose, scene_heading,
                        source_shot_text, screenplay_stage_id, screenplay_revision,
                        panel_status, character_design_reference,
                        scene_emotional_purpose, scene_visual_information
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PROMPT_ONLY',
                              ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'DRAFT', ?, ?, ?)
                    """,
                    (
                        project_id,
                        shot.scene_number,
                        shot.shot_number,
                        fields["visual_description"],
                        fields["camera_framing"],
                        fields["camera_movement"],
                        fields["character_positions"],
                        fields["background_details"],
                        fields["lighting"],
                        fields["continuity_notes"],
                        image_prompt,
                        panel_number,
                        fields["camera_angle"],
                        fields["camera_position"],
                        fields["lens_suggestion"],
                        fields["body_language"],
                        fields["composition"],
                        fields["screen_direction"],
                        fields["emotional_purpose"],
                        shot.scene_heading,
                        shot.shot_text,
                        stage["id"],
                        stage["revision"],
                        character_design_reference,
                        scene_analysis["emotional_purpose"],
                        scene_analysis["visual_information"],
                    ),
                )
                panel_id = int(cursor.lastrowid)

            connection.execute(
                """
                INSERT INTO storyboard_shot_decisions(
                    project_id, screenplay_stage_id, screenplay_revision,
                    scene_number, shot_number, requires_panel, reason,
                    scene_heading, shot_heading, shot_text
                ) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
                ON CONFLICT(
                    project_id, screenplay_stage_id, screenplay_revision,
                    scene_number, shot_number
                ) DO UPDATE SET
                    requires_panel=1,
                    reason=excluded.reason,
                    scene_heading=excluded.scene_heading,
                    shot_heading=excluded.shot_heading,
                    shot_text=excluded.shot_text,
                    updated_at=CURRENT_TIMESTAMP
                """,
                (
                    project_id,
                    stage["id"],
                    stage["revision"],
                    shot.scene_number,
                    shot.shot_number,
                    "Storyboard panel created for this approved screenplay shot.",
                    shot.scene_heading,
                    shot.shot_heading,
                    shot.shot_text,
                ),
            )
        return panel_id

    def list_panels(self, project_id: int) -> list[dict]:
        with self.database.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT * FROM storyboard_frames
                    WHERE project_id=?
                    ORDER BY panel_number, scene_number, shot_number
                    """,
                    (project_id,),
                )
            ]

    def panel_number(self, project_id: int, shot: ScreenplayShot) -> int:
        stage = self.screenplay(project_id)
        shot = self._find_approved_shot(stage, shot)
        with self.database.connect() as connection:
            existing = connection.execute(
                """
                SELECT panel_number FROM storyboard_frames
                WHERE project_id=? AND screenplay_stage_id=? AND screenplay_revision=?
                  AND scene_number=? AND shot_number=?
                ORDER BY panel_number LIMIT 1
                """,
                (
                    project_id,
                    stage["id"],
                    stage["revision"],
                    shot.scene_number,
                    shot.shot_number,
                ),
            ).fetchone()
            if existing:
                return int(existing["panel_number"])
            next_number = connection.execute(
                """
                SELECT COALESCE(MAX(panel_number), 0) + 1
                FROM storyboard_frames WHERE project_id=?
                """,
                (project_id,),
            ).fetchone()[0]
            return int(next_number)

    def index(self, project_id: int) -> list[dict]:
        stage = self.screenplay(project_id)
        shots = [
            shot
            for scene in stage["scenes"]
            for shot in scene.shots
        ]
        with self.database.connect() as connection:
            panels = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT * FROM storyboard_frames
                    WHERE project_id=? AND screenplay_stage_id=? AND screenplay_revision=?
                    """,
                    (project_id, stage["id"], stage["revision"]),
                )
            ]
            decisions = {
                (row["scene_number"], row["shot_number"]): dict(row)
                for row in connection.execute(
                    """
                    SELECT * FROM storyboard_shot_decisions
                    WHERE project_id=? AND screenplay_stage_id=? AND screenplay_revision=?
                    """,
                    (project_id, stage["id"], stage["revision"]),
                )
            }
        panel_map = {
            (panel["scene_number"], panel["shot_number"]): panel
            for panel in panels
        }
        scene_analysis = {
            scene.scene_number: self.get_scene_analysis(
                project_id,
                scene.scene_number,
            )
            for scene in stage["scenes"]
        }
        entries = []
        scenes_with_shots = {shot.scene_number for shot in shots}
        for shot in shots:
            key = (shot.scene_number, shot.shot_number)
            panel = panel_map.get(key)
            decision = decisions.get(key)
            if panel:
                if (
                    panel["source_shot_text"] != shot.shot_text
                    or panel["scene_heading"] != shot.scene_heading
                ):
                    status = "SOURCE MISMATCH"
                else:
                    status = "PANEL CREATED"
            elif decision and not decision["requires_panel"]:
                status = "NO PANEL REQUIRED"
            elif decision:
                status = "PANEL REQUIRED — PENDING"
            else:
                status = "NOT REVIEWED"
            entries.append(
                {
                    "scene_number": shot.scene_number,
                    "scene_heading": shot.scene_heading,
                    "shot_number": shot.shot_number,
                    "shot_heading": shot.shot_heading,
                    "status": status,
                    "panel_number": panel["panel_number"] if panel else None,
                    "decision_reason": decision["reason"] if decision else "",
                    "source_shot_text": shot.shot_text,
                    "panel": panel,
                    "complete_scene_text": shot.scene_text,
                    "scene_emotional_purpose": (
                        scene_analysis[key[0]]["emotional_purpose"]
                        if scene_analysis.get(key[0])
                        else ""
                    ),
                    "scene_visual_information": (
                        scene_analysis[key[0]]["visual_information"]
                        if scene_analysis.get(key[0])
                        else ""
                    ),
                }
            )
        for scene in stage["scenes"]:
            if scene.scene_number not in scenes_with_shots:
                analysis = scene_analysis.get(scene.scene_number)
                entries.append(
                    {
                        "scene_number": scene.scene_number,
                        "scene_heading": scene.heading,
                        "shot_number": "—",
                        "shot_heading": "",
                        "status": "NO EXPLICIT SHOTS — REVISE SCREENPLAY",
                        "panel_number": None,
                        "decision_reason": (
                            "No shot divisions were present in the approved screenplay."
                        ),
                        "source_shot_text": "",
                        "panel": None,
                        "complete_scene_text": scene.complete_text,
                        "scene_emotional_purpose": (
                            analysis["emotional_purpose"] if analysis else ""
                        ),
                        "scene_visual_information": (
                            analysis["visual_information"] if analysis else ""
                        ),
                    }
                )
        scene_order = {
            scene.scene_number: index
            for index, scene in enumerate(stage["scenes"])
        }
        shot_order = {
            (shot.scene_number, shot.shot_number): index
            for index, shot in enumerate(shots)
        }
        entries.sort(
            key=lambda entry: (
                scene_order[entry["scene_number"]],
                shot_order.get(
                    (entry["scene_number"], entry["shot_number"]),
                    -1,
                ),
            )
        )
        return entries

    def character_reference(self, project_id: int) -> str:
        return self.approved_character_reference(project_id)

    @staticmethod
    def _find_approved_shot(stage: dict, requested: ScreenplayShot) -> ScreenplayShot:
        for scene in stage["scenes"]:
            for shot in scene.shots:
                if (
                    shot.scene_number == requested.scene_number
                    and shot.shot_number == requested.shot_number
                ):
                    if shot.shot_text != requested.shot_text:
                        raise ValueError(
                            "Shot text does not match the currently approved screenplay."
                        )
                    return shot
        raise ValueError(
            "Storyboard panels and decisions must refer to an explicitly numbered "
            "shot in the currently approved screenplay."
        )

    def save_generated_image(self, panel_id: int, image_path: Path) -> None:
        if not image_path.is_file() or image_path.stat().st_size == 0:
            raise ValueError("Generated image file does not exist or is empty.")
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE storyboard_frames
                SET image_status='GENERATED', image_file_path=?
                WHERE id=?
                """,
                (str(image_path), panel_id),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Storyboard panel {panel_id} was not found")

    def get_panel(self, panel_id: int) -> dict | None:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM storyboard_frames WHERE id=?",
                (panel_id,),
            ).fetchone()
            return dict(row) if row else None
