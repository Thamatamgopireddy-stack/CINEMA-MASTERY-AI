import hashlib
import json
import mimetypes
import re
from dataclasses import dataclass
from typing import Any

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

    def create_project(
        self,
        title: str,
        story: str,
        language: str = "Mixed",
        output_language: str = "Telugu",
        source_filename: str = "original-story.txt",
        source_bytes: bytes | None = None,
    ) -> int:
        if not title.strip() or not story.strip():
            raise ValueError("Project title and original story are required.")
        if output_language not in {"Telugu", "English", "Telugu-English Mixed"}:
            raise ValueError("Choose Telugu, English, or Telugu-English Mixed output.")
        file_bytes = source_bytes if source_bytes is not None else story.encode("utf-8")
        filename = source_filename.strip() or "original-story.txt"
        media_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO projects(
                    title, source_language, output_language, original_story, status
                )
                VALUES (?, ?, ?, ?, 'draft')
                """,
                (title.strip(), language, output_language, story),
            )
            project_id = int(cursor.lastrowid)
            connection.execute(
                """
                INSERT INTO project_source_files(
                    project_id, file_name, media_type, sha256, content
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    filename,
                    media_type,
                    hashlib.sha256(file_bytes).hexdigest(),
                    file_bytes,
                ),
            )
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

    def get_source_file(self, project_id: int) -> dict[str, Any]:
        with self.database.connect() as connection:
            row = connection.execute(
                """
                SELECT file_name, media_type, sha256, content
                FROM project_source_files WHERE project_id=?
                """,
                (project_id,),
            ).fetchone()
            if row is not None:
                return {
                    "file_name": str(row["file_name"]),
                    "media_type": str(row["media_type"]),
                    "sha256": str(row["sha256"]),
                    "content": bytes(row["content"]),
                }
            project = connection.execute(
                "SELECT original_story FROM projects WHERE id=?", (project_id,)
            ).fetchone()
            if project is None:
                raise KeyError("Project not found")
            content = str(project["original_story"]).encode("utf-8")
            return {
                "file_name": "original-story.txt",
                "media_type": "text/plain",
                "sha256": hashlib.sha256(content).hexdigest(),
                "content": content,
            }

    def update_output_language(self, project_id: int, output_language: str) -> dict:
        if output_language not in {"Telugu", "English", "Telugu-English Mixed"}:
            raise ValueError("Choose Telugu, English, or Telugu-English Mixed output.")
        with self.database.connect() as connection:
            project = connection.execute(
                "SELECT output_language FROM projects WHERE id=?", (project_id,)
            ).fetchone()
            if project is None:
                raise KeyError("Project not found")
            if project["output_language"] == output_language:
                return {"changed": False, "direction_revision": None}
            connection.execute(
                """
                    UPDATE projects SET output_language=?, updated_at=CURRENT_TIMESTAMP
                    WHERE id=?
                    """,
                (output_language, project_id),
            )
            latest = connection.execute(
                """
                    SELECT revision, content_json FROM project_directions
                    WHERE project_id=? ORDER BY revision DESC LIMIT 1
                    """,
                (project_id,),
            ).fetchone()
            direction_revision = None
            if latest is not None:
                content = json.loads(latest["content_json"])
                content["output_language"] = output_language
                direction_revision = int(latest["revision"]) + 1
                connection.execute(
                    """
                        INSERT INTO project_directions(
                            project_id, revision, content_json, approval_status
                        ) VALUES (?, ?, ?, 'DRAFT')
                        """,
                    (
                        project_id,
                        direction_revision,
                        json.dumps(content, ensure_ascii=False, sort_keys=True),
                    ),
                )
            return {"changed": True, "direction_revision": direction_revision}

    def save_direction(self, project_id: int, content: dict[str, Any]) -> dict:
        if not content:
            raise ValueError("A screenplay direction cannot be empty.")
        output_language = content.get("output_language")
        if output_language not in {"Telugu", "English", "Telugu-English Mixed"}:
            raise ValueError("Choose a supported screenplay output language.")
        serialized = json.dumps(content, ensure_ascii=False, sort_keys=True)
        with self.database.connect() as connection:
            if (
                connection.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone()
                is None
            ):
                raise KeyError("Project not found")
            previous = connection.execute(
                "SELECT MAX(revision) AS revision FROM project_directions WHERE project_id=?",
                (project_id,),
            ).fetchone()
            revision = int(previous["revision"] or 0) + 1
            cursor = connection.execute(
                """
                INSERT INTO project_directions(
                    project_id, revision, content_json, approval_status
                ) VALUES (?, ?, ?, 'DRAFT')
                """,
                (project_id, revision, serialized),
            )
            row = connection.execute(
                "SELECT * FROM project_directions WHERE id=?",
                (int(cursor.lastrowid),),
            ).fetchone()
            return dict(row)

    def approve_direction(self, project_id: int, revision: int) -> dict:
        with self.database.connect() as connection:
            latest = connection.execute(
                """
                SELECT * FROM project_directions
                WHERE project_id=? ORDER BY revision DESC LIMIT 1
                """,
                (project_id,),
            ).fetchone()
            if latest is None:
                raise KeyError("No screenplay direction has been saved.")
            if int(latest["revision"]) != revision:
                raise ValueError("Only the latest direction revision can be approved.")
            if latest["approval_status"] == "APPROVED":
                return dict(latest)
            next_revision = revision + 1
            cursor = connection.execute(
                """
                INSERT INTO project_directions(
                    project_id, revision, content_json, approval_status
                ) VALUES (?, ?, ?, 'APPROVED')
                """,
                (project_id, next_revision, latest["content_json"]),
            )
            row = connection.execute(
                "SELECT * FROM project_directions WHERE id=?",
                (int(cursor.lastrowid),),
            ).fetchone()
            return dict(row)

    def list_directions(self, project_id: int) -> list[dict]:
        with self.database.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT * FROM project_directions
                    WHERE project_id=? ORDER BY revision DESC
                    """,
                    (project_id,),
                )
            ]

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
                SELECT id, stage_name, revision, content_markdown, approval_status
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
            if stage_number == "04" and (content_changed or approval_status == "APPROVED"):
                direction = connection.execute(
                    """
                    SELECT approval_status FROM project_directions
                    WHERE project_id=? ORDER BY revision DESC LIMIT 1
                    """,
                    (project_id,),
                ).fetchone()
                if direction is None or direction["approval_status"] != "APPROVED":
                    raise ValueError(
                        "Approve the latest screenplay direction before editing or "
                        "approving the screenplay."
                    )
            final_status = approval_status
            if (
                content_changed
                and row["approval_status"] == "APPROVED"
                and approval_status == "APPROVED"
            ):
                final_status = "NEEDS REVIEW"
            revision_changed = content_changed or final_status != row["approval_status"]
            revision = int(row["revision"]) + int(revision_changed)
            if revision_changed:
                connection.execute(
                    """
                    INSERT INTO project_stage_revisions(
                        stage_id, revision, stage_name, content_markdown,
                        approval_status
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        int(row["id"]),
                        int(row["revision"]),
                        row["stage_name"],
                        row["content_markdown"],
                        row["approval_status"],
                    ),
                )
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
            if stage_number == "04" and content_changed:
                self._flag_approved_dependent_stages(connection, project_id)
            updated = connection.execute(
                "SELECT * FROM project_stages WHERE id=?", (int(row["id"]),)
            ).fetchone()
            return dict(updated)

    def get_stage_revisions(self, project_id: int, stage_number: str) -> list[dict]:
        with self.database.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT r.* FROM project_stage_revisions r
                    JOIN project_stages s ON s.id=r.stage_id
                    WHERE s.project_id=? AND s.stage_number=?
                    ORDER BY r.revision DESC
                    """,
                    (project_id, stage_number),
                )
            ]

    @staticmethod
    def _flag_approved_dependent_stages(connection, project_id: int) -> None:
        rows = connection.execute(
            """
            SELECT id, stage_name, revision, content_markdown, approval_status
            FROM project_stages
            WHERE project_id=? AND stage_number > '04' AND approval_status='APPROVED'
            ORDER BY stage_number
            """,
            (project_id,),
        ).fetchall()
        for row in rows:
            connection.execute(
                """
                INSERT INTO project_stage_revisions(
                    stage_id, revision, stage_name, content_markdown, approval_status
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    int(row["id"]),
                    int(row["revision"]),
                    row["stage_name"],
                    row["content_markdown"],
                    row["approval_status"],
                ),
            )
            connection.execute(
                """
                UPDATE project_stages
                SET content_markdown=?, approval_status='NEEDS REVIEW',
                    revision=revision+1, updated_at=CURRENT_TIMESTAMP
                WHERE id=?
                """,
                (
                    _synchronize_approval_header(row["content_markdown"], "NEEDS REVIEW"),
                    int(row["id"]),
                ),
            )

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
