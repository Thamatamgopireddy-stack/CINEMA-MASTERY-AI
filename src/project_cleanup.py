from __future__ import annotations

import base64
import hashlib
import json
import os
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from src.db import Database

_PROJECT_TABLES = (
    ("projects", "id"),
    ("project_source_files", "project_id"),
    ("project_archives", "project_id"),
    ("project_reference_images", "project_id"),
    ("story_items", "project_id"),
    ("project_stages", "project_id"),
    ("project_directions", "project_id"),
    ("storyboard_frames", "project_id"),
    ("storyboard_shot_decisions", "project_id"),
    ("storyboard_scene_analysis", "project_id"),
    ("research_notes", "project_id"),
)
_SAFE_GENERATED_ROOTS = (
    Path("data/storyboards"),
    Path("exports/storyboards"),
)
_PROTECTED_PATHS = (
    ".env",
    "src/",
    "app/",
    "tests/",
    ".agents/",
    ".claude/",
    "data/sqlite/ (project database)",
    "data/documents/ (Cinema Knowledge Library)",
    "data/chroma/ (knowledge index and model cache)",
    "unrecognised or unlinked files and folders",
)


class ProjectCleanup:
    def __init__(self, database: Database, project_root: Path) -> None:
        self.database = database
        self.project_root = project_root.resolve()
        self.backup_root = self.project_root / "exports" / "project-backups"

    def project_inventory(self) -> list[dict[str, Any]]:
        with self.database.connect() as connection:
            projects = connection.execute(
                """
                SELECT id, title, source_language, output_language, status,
                       created_at, updated_at, length(original_story) AS story_chars
                FROM projects ORDER BY id
                """
            ).fetchall()
            return [
                {
                    **dict(project),
                    **self._project_counts(connection, int(project["id"])),
                    "generated_files": self._generated_files(connection, int(project["id"])),
                    "protected_generated_files": self._protected_generated_files(
                        connection, int(project["id"])
                    ),
                }
                for project in projects
            ]

    def project_preview(self, project_id: int) -> dict[str, Any]:
        with self.database.connect() as connection:
            project = connection.execute(
                "SELECT * FROM projects WHERE id=?", (project_id,)
            ).fetchone()
            if project is None:
                raise KeyError(f"Project {project_id} was not found.")
            stages = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT stage_number, stage_name, content_markdown,
                           approval_status, revision
                    FROM project_stages WHERE project_id=? ORDER BY stage_number
                    """,
                    (project_id,),
                )
            ]
            stage_revisions = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT r.stage_name, r.revision, r.content_markdown,
                           r.approval_status, r.captured_at
                    FROM project_stage_revisions r
                    JOIN project_stages s ON s.id=r.stage_id
                    WHERE s.project_id=? ORDER BY r.stage_name, r.revision DESC
                    """,
                    (project_id,),
                )
            ]
            story_items = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT fact_type, content, status, source_location, confidence,
                           approved, created_at
                    FROM story_items WHERE project_id=? ORDER BY id
                    """,
                    (project_id,),
                )
            ]
            directions = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT revision, content_json, approval_status, created_at
                    FROM project_directions WHERE project_id=? ORDER BY revision DESC
                    """,
                    (project_id,),
                )
            ]
            storyboard_frames = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT scene_number, shot_number, visual_description, image_prompt,
                           image_status, image_file_path
                    FROM storyboard_frames WHERE project_id=? ORDER BY scene_number, shot_number
                    """,
                    (project_id,),
                )
            ]
            source_file = connection.execute(
                """
                SELECT file_name, media_type, sha256, length(content) AS byte_count
                FROM project_source_files WHERE project_id=?
                """,
                (project_id,),
            ).fetchone()
            reference_images = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT id, file_name, media_type, sha256, category, notes, created_at
                    FROM project_reference_images WHERE project_id=? ORDER BY id
                    """,
                    (project_id,),
                )
            ]
            preview = dict(project)
            preview["counts"] = self._project_counts(connection, project_id)
            preview["stages"] = stages
            preview["stage_revisions"] = stage_revisions
            preview["story_items"] = story_items
            preview["directions"] = directions
            preview["storyboard_frames"] = storyboard_frames
            preview["source_file"] = dict(source_file) if source_file else None
            preview["reference_images"] = reference_images
            preview["generated_files"] = self._generated_files(connection, project_id)
            preview["protected_generated_files"] = self._protected_generated_files(
                connection, project_id
            )
            preview["protected_paths"] = list(_PROTECTED_PATHS)
            return preview

    def archive_project(self, project_id: int) -> None:
        with self.database.connect() as connection:
            project = connection.execute(
                "SELECT status FROM projects WHERE id=?", (project_id,)
            ).fetchone()
            if project is None:
                raise KeyError(f"Project {project_id} was not found.")
            if project["status"] == "archived":
                return
            connection.execute(
                """
                INSERT INTO project_archives(project_id, previous_status)
                VALUES (?, ?)
                ON CONFLICT(project_id) DO UPDATE SET
                    previous_status=excluded.previous_status,
                    archived_at=CURRENT_TIMESTAMP
                """,
                (project_id, project["status"]),
            )
            connection.execute(
                """
                UPDATE projects SET status='archived', updated_at=CURRENT_TIMESTAMP
                WHERE id=?
                """,
                (project_id,),
            )

    def restore_project(self, project_id: int) -> None:
        with self.database.connect() as connection:
            row = connection.execute(
                """
                SELECT previous_status FROM project_archives WHERE project_id=?
                """,
                (project_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"Project {project_id} is not archived.")
            connection.execute(
                """
                UPDATE projects SET status=?, updated_at=CURRENT_TIMESTAMP WHERE id=?
                """,
                (row["previous_status"], project_id),
            )
            connection.execute("DELETE FROM project_archives WHERE project_id=?", (project_id,))

    def create_backup(
        self,
        project_id: int,
        selected_generated_files: list[str] | None = None,
    ) -> Path:
        selected = self._validate_selected_files(project_id, selected_generated_files or [])
        payload = self._project_payload(project_id)
        payload_json = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        digest = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
        self.backup_root.mkdir(parents=True, exist_ok=True)
        try:
            self.backup_root.resolve(strict=True).relative_to(self.project_root)
        except ValueError as error:
            raise ValueError("Backup folder must remain inside the project directory.") from error
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target = self.backup_root / f"project-{project_id}-{stamp}.zip"
        temporary = target.with_suffix(".tmp")
        manifest_files: list[dict[str, str]] = []
        try:
            with zipfile.ZipFile(temporary, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("project.json", payload_json)
                for source in selected:
                    file_bytes = source.read_bytes()
                    relative = source.relative_to(self.project_root).as_posix()
                    archive_name = (
                        f"generated_files/{hashlib.sha256(relative.encode()).hexdigest()[:12]}-"
                        f"{source.name}"
                    )
                    archive.writestr(archive_name, file_bytes)
                    manifest_files.append(
                        {
                            "path": str(source),
                            "archive_name": archive_name,
                            "sha256": hashlib.sha256(file_bytes).hexdigest(),
                        }
                    )
                archive.writestr(
                    "manifest.json",
                    json.dumps(
                        {
                            "project_id": project_id,
                            "project_digest": digest,
                            "generated_files": manifest_files,
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                )
            os.replace(temporary, target)
        finally:
            if temporary.exists():
                temporary.unlink()
        return target

    def delete_project(
        self,
        project_id: int,
        backup_path: Path,
        selected_generated_files: list[str] | None,
        confirmation: str,
    ) -> dict[str, Any]:
        expected_confirmation = f"DELETE PROJECT {project_id}"
        if confirmation != expected_confirmation:
            raise ValueError(f"Type {expected_confirmation!r} to confirm permanent deletion.")

        payload, manifest = self._read_and_validate_backup(backup_path, project_id)
        current_payload = self._project_payload(project_id)
        current_digest = self._payload_digest(current_payload)
        if current_digest != manifest["project_digest"]:
            raise ValueError("Project data changed after backup; create a new backup.")

        selected = self._validate_selected_files(project_id, selected_generated_files or [])
        saved_files = {
            str(Path(item["path"]).resolve()): item for item in manifest["generated_files"]
        }
        selected_paths = {str(path) for path in selected}
        if selected_paths != set(saved_files):
            raise ValueError(
                "The selected generated files differ from the backup. Create a new backup."
            )

        file_copies: list[tuple[Path, bytes]] = []
        for path in selected:
            item = saved_files[str(path)]
            file_bytes = self._archive_file_bytes(backup_path, item["archive_name"])
            if hashlib.sha256(file_bytes).hexdigest() != item["sha256"]:
                raise ValueError(f"Backup integrity check failed for {path.name}.")
            if hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
                raise ValueError(f"Generated file changed after backup: {path.name}.")
            file_copies.append((path, file_bytes))

        deleted_files: list[tuple[Path, bytes]] = []
        try:
            for path, file_bytes in file_copies:
                path.unlink()
                deleted_files.append((path, file_bytes))
            with self.database.connect() as connection:
                cursor = connection.execute("DELETE FROM projects WHERE id=?", (project_id,))
                if cursor.rowcount != 1:
                    raise KeyError(f"Project {project_id} was not found.")
        except (OSError, sqlite3.Error, KeyError) as error:
            restore_errors: list[str] = []
            for path, file_bytes in deleted_files:
                try:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(file_bytes)
                except OSError as restore_error:
                    restore_errors.append(f"{path}: {restore_error}")
            if restore_errors:
                raise RuntimeError(
                    "Deletion failed and generated-file restoration was incomplete: "
                    + "; ".join(restore_errors)
                ) from error
            raise

        return {
            "project_id": project_id,
            "backup_path": str(backup_path),
            "deleted_generated_files": [str(path) for path, _ in deleted_files],
            "deleted_project_records": sum(
                len(rows) for rows in payload.values() if isinstance(rows, list)
            ),
        }

    def _project_payload(self, project_id: int) -> dict[str, list[dict[str, Any]]]:
        payload: dict[str, list[dict[str, Any]]] = {}
        with self.database.connect() as connection:
            project = connection.execute(
                "SELECT id FROM projects WHERE id=?", (project_id,)
            ).fetchone()
            if project is None:
                raise KeyError(f"Project {project_id} was not found.")
            for table, key in _PROJECT_TABLES:
                payload[table] = [
                    self._json_safe(dict(row))
                    for row in connection.execute(
                        f'SELECT * FROM "{table}" WHERE "{key}"=?',
                        (project_id,),
                    )
                ]
            payload["project_stage_revisions"] = [
                self._json_safe(dict(row))
                for row in connection.execute(
                    """
                    SELECT r.* FROM project_stage_revisions r
                    JOIN project_stages s ON s.id=r.stage_id
                    WHERE s.project_id=?
                    """,
                    (project_id,),
                )
            ]
        return payload

    def _generated_files(
        self, connection: sqlite3.Connection, project_id: int
    ) -> list[dict[str, Any]]:
        rows = connection.execute(
            """
            SELECT DISTINCT image_file_path FROM storyboard_frames
            WHERE project_id=? AND image_file_path IS NOT NULL AND image_file_path <> ''
            """,
            (project_id,),
        ).fetchall()
        files: list[dict[str, Any]] = []
        for row in rows:
            raw_path = Path(str(row["image_file_path"]))
            candidate = raw_path if raw_path.is_absolute() else self.project_root / raw_path
            try:
                resolved = candidate.resolve(strict=True)
            except OSError:
                continue
            if not resolved.is_file() or not self._is_safe_generated_path(resolved):
                continue
            files.append(
                {
                    "path": str(resolved),
                    "name": resolved.name,
                    "size_bytes": resolved.stat().st_size,
                }
            )
        return files

    def _protected_generated_files(
        self, connection: sqlite3.Connection, project_id: int
    ) -> list[dict[str, str]]:
        rows = connection.execute(
            """
            SELECT DISTINCT image_file_path FROM storyboard_frames
            WHERE project_id=? AND image_file_path IS NOT NULL AND image_file_path <> ''
            """,
            (project_id,),
        ).fetchall()
        protected: list[dict[str, str]] = []
        for row in rows:
            raw_path = Path(str(row["image_file_path"]))
            candidate = raw_path if raw_path.is_absolute() else self.project_root / raw_path
            try:
                resolved = candidate.resolve(strict=True)
            except OSError:
                protected.append(
                    {
                        "path": str(candidate),
                        "reason": "Missing or inaccessible; not offered for deletion.",
                    }
                )
                continue
            if not resolved.is_file():
                reason = "Not a regular file; not offered for deletion."
            elif not self._is_safe_generated_path(resolved):
                reason = "Outside approved storyboard-output folders; not offered for deletion."
            else:
                continue
            protected.append({"path": str(resolved), "reason": reason})
        return protected

    def _validate_selected_files(self, project_id: int, selected_paths: list[str]) -> list[Path]:
        if len(set(selected_paths)) != len(selected_paths):
            raise ValueError("A generated file was selected more than once.")
        with self.database.connect() as connection:
            candidates = {item["path"] for item in self._generated_files(connection, project_id)}
        selected: list[Path] = []
        for selected_path in selected_paths:
            path = Path(selected_path).resolve(strict=True)
            if str(path) not in candidates or not self._is_safe_generated_path(path):
                raise ValueError(
                    "Only existing, project-linked storyboard images in approved "
                    "generated folders can be selected."
                )
            selected.append(path)
        return selected

    def _is_safe_generated_path(self, candidate: Path) -> bool:
        for relative_root in _SAFE_GENERATED_ROOTS:
            allowed_root = (self.project_root / relative_root).resolve()
            try:
                allowed_root.relative_to(self.project_root)
                candidate.relative_to(allowed_root)
                return True
            except ValueError:
                continue
        return False

    def _read_and_validate_backup(
        self, backup_path: Path, project_id: int
    ) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
        candidate = backup_path.resolve(strict=True)
        try:
            backup_root = self.backup_root.resolve(strict=True)
            backup_root.relative_to(self.project_root)
            candidate.relative_to(backup_root)
        except (OSError, ValueError) as error:
            raise ValueError("Backup must be inside exports/project-backups.") from error
        try:
            with zipfile.ZipFile(candidate, "r") as archive:
                payload = json.loads(archive.read("project.json"))
                manifest = json.loads(archive.read("manifest.json"))
        except (OSError, zipfile.BadZipFile, KeyError, json.JSONDecodeError) as error:
            raise ValueError("The project backup is missing or invalid.") from error
        if (
            not isinstance(payload, dict)
            or not isinstance(manifest, dict)
            or int(manifest.get("project_id", -1)) != project_id
            or self._payload_digest(payload) != manifest.get("project_digest")
        ):
            raise ValueError("The backup does not match this project or failed integrity checks.")
        return payload, manifest

    @staticmethod
    def _archive_file_bytes(backup_path: Path, archive_name: str) -> bytes:
        try:
            with zipfile.ZipFile(backup_path, "r") as archive:
                return archive.read(archive_name)
        except (OSError, zipfile.BadZipFile, KeyError) as error:
            raise ValueError(
                f"Backup file entry {archive_name!r} is missing or invalid."
            ) from error

    @staticmethod
    def _payload_digest(payload: dict[str, Any]) -> str:
        serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    @staticmethod
    def _json_safe(row: dict[str, Any]) -> dict[str, Any]:
        safe: dict[str, Any] = {}
        for key, value in row.items():
            if isinstance(value, bytes):
                safe[key] = {"base64": base64.b64encode(value).decode("ascii")}
            else:
                safe[key] = value
        return safe

    @staticmethod
    def _project_counts(connection: sqlite3.Connection, project_id: int) -> dict[str, int]:
        counts = {
            "story_items": "story_items",
            "project_stages": "project_stages",
            "project_directions": "project_directions",
            "project_reference_images": "project_reference_images",
            "storyboard_frames": "storyboard_frames",
            "storyboard_shot_decisions": "storyboard_shot_decisions",
            "storyboard_scene_analysis": "storyboard_scene_analysis",
            "research_notes": "research_notes",
            "project_source_files": "project_source_files",
        }
        result = {
            key: int(
                connection.execute(
                    f'SELECT COUNT(*) FROM "{table}" WHERE project_id=?',
                    (project_id,),
                ).fetchone()[0]
            )
            for key, table in counts.items()
        }
        result["project_stage_revisions"] = int(
            connection.execute(
                """
                SELECT COUNT(*) FROM project_stage_revisions r
                JOIN project_stages s ON s.id=r.stage_id
                WHERE s.project_id=?
                """,
                (project_id,),
            ).fetchone()[0]
        )
        return result
