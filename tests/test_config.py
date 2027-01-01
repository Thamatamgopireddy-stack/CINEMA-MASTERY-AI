from pathlib import Path

from src import config


def test_settings_create_sqlite_parent_without_creating_database_as_directory(
    tmp_path: Path,
    monkeypatch,
):
    project_root = tmp_path / "project"
    (project_root / "src").mkdir(parents=True)
    monkeypatch.setattr(config, "__file__", str(project_root / "src" / "config.py"))

    settings = config.get_settings()
    database_path = settings.resolved(settings.sqlite_path)

    assert database_path.parent.is_dir()
    assert not database_path.exists()
