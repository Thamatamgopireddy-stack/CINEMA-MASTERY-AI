import zipfile
from datetime import date
from pathlib import Path

import pytest

from src.db import Database
from src.models import DocumentMetadata
from src.project_cleanup import ProjectCleanup
from src.repository import DocumentRepository, ProjectRepository
from src.story_workflow import StoryWorkflow


def _create_project(database: Database, title: str = "Film") -> int:
    return StoryWorkflow(database).create_project(title, "Original story source.")


def _add_storyboard_image(database: Database, project_id: int, path: Path) -> None:
    with database.connect() as connection:
        connection.execute(
            """
            INSERT INTO storyboard_frames(
                project_id, scene_number, shot_number, visual_description,
                camera_framing, camera_movement, image_prompt, image_file_path
            ) VALUES (?, 1, '1A', 'Description', 'Wide', 'Locked', 'Prompt', ?)
            """,
            (project_id, str(path)),
        )


def test_project_inventory_archive_and_restore_are_non_destructive(tmp_path):
    database = Database(tmp_path / "data" / "sqlite" / "cinema.db")
    repository = ProjectRepository(database)
    project_id = _create_project(database)
    cleanup = ProjectCleanup(database, tmp_path)

    report = cleanup.project_inventory()
    assert len(report) == 1
    assert report[0]["title"] == "Film"
    assert report[0]["project_stages"] == 13
    assert repository.get(project_id)["original_story"] == "Original story source."

    cleanup.archive_project(project_id)
    assert repository.get(project_id)["status"] == "archived"
    cleanup.restore_project(project_id)
    assert repository.get(project_id)["status"] == "draft"
    assert repository.get(project_id)["original_story"] == "Original story source."


def test_delete_requires_backup_and_confirmation_and_preserves_library(tmp_path):
    database = Database(tmp_path / "data" / "sqlite" / "cinema.db")
    project_id = _create_project(database)
    image_path = tmp_path / "data" / "storyboards" / "panel.png"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"generated storyboard image")
    _add_storyboard_image(database, project_id, image_path)

    library = DocumentRepository(database)
    library.create(
        DocumentMetadata(
            title="Indexed Book",
            file_name="book.pdf",
            file_type=".pdf",
            legal_source_note="User supplied",
            sha256="a" * 64,
            access_date=date.today(),
        )
    )
    cleanup = ProjectCleanup(database, tmp_path)
    selected = [str(image_path.resolve())]
    backup = cleanup.create_backup(project_id, selected)

    with zipfile.ZipFile(backup) as archive:
        assert "project.json" in archive.namelist()
        assert any(name.startswith("generated_files/") for name in archive.namelist())

    with pytest.raises(ValueError, match="Type 'DELETE PROJECT"):
        cleanup.delete_project(project_id, backup, selected, "DELETE")
    assert ProjectRepository(database).get(project_id) is not None
    assert image_path.exists()

    result = cleanup.delete_project(
        project_id,
        backup,
        selected,
        f"DELETE PROJECT {project_id}",
    )
    assert result["deleted_generated_files"] == [str(image_path.resolve())]
    assert not image_path.exists()
    assert ProjectRepository(database).get(project_id) is None
    assert len(library.list_documents()) == 1
    assert backup.is_file()


def test_project_changes_after_backup_block_deletion(tmp_path):
    database = Database(tmp_path / "cinema.db")
    project_id = _create_project(database)
    cleanup = ProjectCleanup(database, tmp_path)
    backup = cleanup.create_backup(project_id)

    with database.connect() as connection:
        connection.execute(
            "UPDATE projects SET title='Changed after backup' WHERE id=?",
            (project_id,),
        )

    with pytest.raises(ValueError, match="changed after backup"):
        cleanup.delete_project(
            project_id,
            backup,
            [],
            f"DELETE PROJECT {project_id}",
        )
    assert ProjectRepository(database).get(project_id)["title"] == "Changed after backup"


def test_unlinked_generated_paths_are_reported_but_never_delete_candidates(tmp_path):
    database = Database(tmp_path / "cinema.db")
    project_id = _create_project(database)
    external_path = tmp_path / "data" / "unknown" / "not-a-storyboard.png"
    external_path.parent.mkdir(parents=True)
    external_path.write_bytes(b"unknown user file")
    _add_storyboard_image(database, project_id, external_path)
    cleanup = ProjectCleanup(database, tmp_path)

    preview = cleanup.project_preview(project_id)

    assert preview["generated_files"] == []
    assert preview["protected_generated_files"] == [
        {
            "path": str(external_path.resolve()),
            "reason": "Outside approved storyboard-output folders; not offered for deletion.",
        }
    ]
