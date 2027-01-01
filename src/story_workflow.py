import json
import re
from dataclasses import dataclass

from src.db import Database

STAGE_NAMES = [
    ("00", "Original Story"),
    ("01", "Story Analysis"),
    ("02", "Story Development"),
    ("03", "Character Profiles"),
    ("04", "Screenplay"),
    ("05", "Director's Treatment"),
    ("06", "Cinematography"),
    ("07", "Storyboards"),
    ("08", "Production Plan"),
    ("09", "Sound and Music"),
    ("10", "Editing and Post-production"),
    ("11", "Continuity and Quality Audit"),
    ("12", "Final Film Package"),
]


@dataclass
class ProjectStage:
    id: int
    project_id: int
    stage_number: str
    stage_name: str
    content_markdown: str
    approval_status: str
    revision: int


class StoryWorkflow:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create_project(self, title: str, story: str, language: str = "Mixed") -> int:
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO projects(title, source_language, original_story, status)
                VALUES (?, ?, ?, 'draft')
                """,
                (title, language, story),
            )
            project_id = int(cursor.lastrowid)
            for number, name in STAGE_NAMES:
                if number == "00":
                    content = (
                        f"# 00 Original Story\n\n"
                        f"Project: {title}\n\n"
                        f"**Approval status:** DRAFT\n\n"
                        f"## Original source text\n\n"
                        f"{story}\n"
                    )
                else:
                    content = (
                        f"# {number} {name}\n\n"
                        f"Project: {title}\n\n"
                        f"**Approval status:** DRAFT\n\n"
                        f"## Structured working document\n\n"
                        f"Add approved material here. No unapproved change will be applied "
                        f"automatically.\n"
                    )
                source_refs = ["original-story"]
                previous = []
                connection.execute(
                    """
                    INSERT INTO project_stages(
                        project_id, stage_number, stage_name, content_markdown,
                        approval_status, source_references, previous_stage_ids
                    ) VALUES (?, ?, ?, ?, 'DRAFT', ?, ?)
                    """,
                    (
                        project_id,
                        number,
                        name,
                        content,
                        json.dumps(source_refs),
                        json.dumps(previous),
                    ),
                )
        return project_id

    def list_stages(self, project_id: int) -> list[dict]:
        with self.database.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT * FROM project_stages
                    WHERE project_id = ?
                    ORDER BY stage_number
                    """,
                    (project_id,),
                )
            ]

    def update_stage(
        self,
        project_id: int,
        stage_number: str,
        content_markdown: str,
        approval_status: str,
    ) -> dict:
        allowed = {"DRAFT", "NEEDS REVIEW", "APPROVED", "REVISED"}
        if approval_status not in allowed:
            raise ValueError("Invalid approval status")
        with self.database.connect() as connection:
            row = connection.execute(
                """
                SELECT id, revision, content_markdown, approval_status
                FROM project_stages WHERE project_id=? AND stage_number=?
                """,
                (project_id, stage_number),
            ).fetchone()
            if row is None:
                raise KeyError("Stage not found")
            content_changed = _content_without_approval_header(
                content_markdown
            ) != _content_without_approval_header(row["content_markdown"])
            if stage_number == "00" and content_changed:
                raise ValueError(
                    "The Original Story stage is read-only. Create a new project to "
                    "replace its source story."
                )
            final_status = approval_status
            if (
                content_changed
                and row["approval_status"] == "APPROVED"
                and approval_status == "APPROVED"
            ):
                final_status = "NEEDS REVIEW"
            revision_changed = content_changed or (
                approval_status != row["approval_status"]
                and final_status in {"REVISED", "NEEDS REVIEW"}
            )
            revision = int(row["revision"]) + int(revision_changed)
            content_markdown = _synchronize_approval_header(
                content_markdown,
                final_status,
            )
            connection.execute(
                """
                UPDATE project_stages
                SET content_markdown=?, approval_status=?, revision=?,
                    updated_at=CURRENT_TIMESTAMP
                WHERE id=?
                """,
                (content_markdown, final_status, revision, int(row["id"])),
            )
            updated = connection.execute(
                "SELECT * FROM project_stages WHERE id=?", (int(row["id"]),)
            ).fetchone()
            return dict(updated)

    def get_original_story(self, project_id: int) -> str:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT original_story FROM projects WHERE id=?", (project_id,)
            ).fetchone()
            if row is None:
                raise KeyError("Project not found")
            return str(row["original_story"])


def _synchronize_approval_header(content: str, approval_status: str) -> str:
    header = f"**Approval status:** {approval_status}"
    if re.search(r"(?m)^\*\*Approval status:\*\*.*$", content):
        return re.sub(
            r"(?m)^\*\*Approval status:\*\*.*$",
            header,
            content,
            count=1,
        )
    lines = content.splitlines()
    insertion_point = 1 if lines and lines[0].lstrip().startswith("# ") else 0
    lines[insertion_point:insertion_point] = ["", header, ""]
    return "\n".join(lines)


def _content_without_approval_header(content: str) -> str:
    content = re.sub(r"(?m)^\*\*Approval status:\*\*.*$", "", content)
    return re.sub(r"\n{3,}", "\n\n", content).strip()
