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
