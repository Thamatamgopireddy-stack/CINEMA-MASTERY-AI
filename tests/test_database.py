import sqlite3

import pytest

from src.db import Database
from src.models import Project
from src.repository import ProjectRepository


def test_project_round_trip(tmp_path):
    database = Database(tmp_path / "test.db")
    repository = ProjectRepository(database)

    project_id = repository.create(
        Project(
            title="Test Film",
            source_language="English",
            original_story="A character begins a journey.",
        )
    )
    project = repository.get(project_id)

    assert project is not None
    assert project["title"] == "Test Film"
    assert project["original_story"] == "A character begins a journey."


def test_existing_project_database_migrates_without_replacing_story(tmp_path):
    database_path = tmp_path / "existing.db"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE projects (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                source_language TEXT NOT NULL,
                original_story TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO projects
            VALUES (1, 'Existing', 'Tenglish', 'Original raw story.', 'draft', 'a', 'b')
            """
        )

    database = Database(database_path)

    with database.connect() as connection:
        project = connection.execute(
            "SELECT title, source_language, output_language, original_story FROM projects"
        ).fetchone()
        tables = {
            row["name"]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }

    assert tuple(project) == (
        "Existing",
        "Tenglish",
        "Telugu",
        "Original raw story.",
    )
    assert "project_source_files" in tables
    assert "project_stage_revisions" in tables
    assert "project_directions" in tables


def test_database_connection_closes_when_context_exits(tmp_path):
    database = Database(tmp_path / "test.db")

    with database.connect() as connection:
        connection.execute("SELECT 1")

    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        connection.execute("SELECT 1")
