import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    source_language TEXT NOT NULL DEFAULT 'Mixed',
    output_language TEXT NOT NULL DEFAULT 'Telugu',
    original_story TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS project_source_files (
    project_id INTEGER PRIMARY KEY,
    file_name TEXT NOT NULL,
    media_type TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    content BLOB NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS story_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    fact_type TEXT NOT NULL,
    content TEXT NOT NULL,
    status TEXT NOT NULL,
    source_location TEXT,
    confidence REAL NOT NULL DEFAULT 1.0,
    approved INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    author TEXT,
    publisher TEXT,
    organisation TEXT,
    source_url TEXT,
    file_name TEXT NOT NULL,
    file_type TEXT NOT NULL,
    legal_source_note TEXT NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    pages INTEGER NOT NULL DEFAULT 0,
    access_date TEXT NOT NULL,
    extra_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS passages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL,
    passage_number INTEGER NOT NULL,
    text TEXT NOT NULL,
    page_start INTEGER,
    page_end INTEGER,
    section_title TEXT,
    chroma_id TEXT,
    UNIQUE(document_id, passage_number),
    FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS project_stages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    stage_number TEXT NOT NULL,
    stage_name TEXT NOT NULL,
    content_markdown TEXT NOT NULL,
    approval_status TEXT NOT NULL DEFAULT 'DRAFT',
    source_references TEXT NOT NULL DEFAULT '[]',
    previous_stage_ids TEXT NOT NULL DEFAULT '[]',
    revision INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(project_id, stage_number),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS project_stage_revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stage_id INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    stage_name TEXT NOT NULL,
    content_markdown TEXT NOT NULL,
    approval_status TEXT NOT NULL,
    captured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(stage_id, revision),
    FOREIGN KEY(stage_id) REFERENCES project_stages(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS project_directions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    content_json TEXT NOT NULL,
    approval_status TEXT NOT NULL DEFAULT 'DRAFT',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(project_id, revision),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS project_archives (
    project_id INTEGER PRIMARY KEY,
    previous_status TEXT NOT NULL,
    archived_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS project_reference_images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    file_name TEXT NOT NULL,
    media_type TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    image_data BLOB NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(project_id, sha256),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS storyboard_frames (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    scene_number INTEGER NOT NULL,
    shot_number TEXT NOT NULL,
    visual_description TEXT NOT NULL,
    camera_framing TEXT NOT NULL,
    camera_movement TEXT NOT NULL,
    character_positions TEXT NOT NULL DEFAULT '',
    background_details TEXT NOT NULL DEFAULT '',
    lighting TEXT NOT NULL DEFAULT '',
    continuity_notes TEXT NOT NULL DEFAULT '',
    image_prompt TEXT NOT NULL,
    image_status TEXT NOT NULL DEFAULT 'PROMPT_ONLY',
    image_file_path TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS storyboard_shot_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    screenplay_stage_id INTEGER NOT NULL,
    screenplay_revision INTEGER NOT NULL,
    scene_number INTEGER NOT NULL,
    shot_number TEXT NOT NULL,
    requires_panel INTEGER NOT NULL,
    reason TEXT,
    scene_heading TEXT NOT NULL,
    shot_heading TEXT NOT NULL,
    shot_text TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(project_id, screenplay_stage_id, screenplay_revision, scene_number, shot_number),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(screenplay_stage_id) REFERENCES project_stages(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS storyboard_scene_analysis (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    screenplay_stage_id INTEGER NOT NULL,
    screenplay_revision INTEGER NOT NULL,
    scene_number INTEGER NOT NULL,
    scene_heading TEXT NOT NULL,
    complete_scene_text TEXT NOT NULL,
    emotional_purpose TEXT NOT NULL,
    visual_information TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(project_id, screenplay_stage_id, screenplay_revision, scene_number),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(screenplay_stage_id) REFERENCES project_stages(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS research_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    author TEXT,
    organisation TEXT,
    publisher TEXT,
    publication_year INTEGER,
    url TEXT,
    access_date TEXT,
    relevant_passage TEXT,
    verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED',
    duplicate_of INTEGER,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS research_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER,
    source_id INTEGER,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(source_id) REFERENCES research_sources(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS research_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    research_question TEXT NOT NULL,
    report_markdown TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'RESEARCH',
    authors TEXT NOT NULL DEFAULT '[]',
    source_references TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_story_items_project ON story_items(project_id);
CREATE INDEX IF NOT EXISTS idx_passages_document ON passages(document_id);
CREATE INDEX IF NOT EXISTS idx_research_reports_question ON research_reports(research_question);
"""


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.connect() as connection:
            connection.executescript(SCHEMA)
            self._ensure_project_columns(connection)
            self._ensure_document_columns(connection)
            self._ensure_storyboard_columns(connection)

    @staticmethod
    def _ensure_project_columns(connection: sqlite3.Connection) -> None:
        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(projects)").fetchall()
        }
        if "output_language" not in columns:
            connection.execute(
                "ALTER TABLE projects ADD COLUMN output_language TEXT NOT NULL DEFAULT 'Telugu'"
            )

    @staticmethod
    def _ensure_document_columns(connection: sqlite3.Connection) -> None:
        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(documents)").fetchall()
        }
        migrations = {
            "publication_year": "ALTER TABLE documents ADD COLUMN publication_year INTEGER",
            "category": "ALTER TABLE documents ADD COLUMN category TEXT",
            "source": "ALTER TABLE documents ADD COLUMN source TEXT",
            "file_path": "ALTER TABLE documents ADD COLUMN file_path TEXT",
            "import_date": "ALTER TABLE documents ADD COLUMN import_date TEXT",
            "processing_status": (
                "ALTER TABLE documents ADD COLUMN processing_status TEXT NOT NULL DEFAULT 'PENDING'"
            ),
            "ocr_required": (
                "ALTER TABLE documents ADD COLUMN ocr_required INTEGER NOT NULL DEFAULT 0"
            ),
            "chapter_headings": (
                "ALTER TABLE documents ADD COLUMN chapter_headings TEXT NOT NULL DEFAULT '[]'"
            ),
            "extraction_problems": (
                "ALTER TABLE documents ADD COLUMN extraction_problems TEXT NOT NULL DEFAULT '[]'"
            ),
        }
        for name, statement in migrations.items():
            if name not in columns:
                connection.execute(statement)

    @staticmethod
    def _ensure_storyboard_columns(connection: sqlite3.Connection) -> None:
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(storyboard_frames)").fetchall()
        }
        migrations = {
            "panel_number": (
                "ALTER TABLE storyboard_frames ADD COLUMN panel_number INTEGER NOT NULL DEFAULT 1"
            ),
            "camera_angle": (
                "ALTER TABLE storyboard_frames ADD COLUMN camera_angle TEXT NOT NULL DEFAULT ''"
            ),
            "camera_position": (
                "ALTER TABLE storyboard_frames ADD COLUMN camera_position TEXT NOT NULL DEFAULT ''"
            ),
            "lens_suggestion": (
                "ALTER TABLE storyboard_frames ADD COLUMN lens_suggestion TEXT NOT NULL DEFAULT ''"
            ),
            "body_language": (
                "ALTER TABLE storyboard_frames ADD COLUMN body_language TEXT NOT NULL DEFAULT ''"
            ),
            "composition": (
                "ALTER TABLE storyboard_frames ADD COLUMN composition TEXT NOT NULL DEFAULT ''"
            ),
            "screen_direction": (
                "ALTER TABLE storyboard_frames ADD COLUMN screen_direction TEXT NOT NULL DEFAULT ''"
            ),
            "emotional_purpose": (
                "ALTER TABLE storyboard_frames ADD COLUMN emotional_purpose "
                "TEXT NOT NULL DEFAULT ''"
            ),
            "scene_heading": (
                "ALTER TABLE storyboard_frames ADD COLUMN scene_heading TEXT NOT NULL DEFAULT ''"
            ),
            "source_shot_text": (
                "ALTER TABLE storyboard_frames ADD COLUMN source_shot_text TEXT NOT NULL DEFAULT ''"
            ),
            "screenplay_stage_id": (
                "ALTER TABLE storyboard_frames ADD COLUMN screenplay_stage_id INTEGER"
            ),
            "screenplay_revision": (
                "ALTER TABLE storyboard_frames ADD COLUMN screenplay_revision "
                "INTEGER NOT NULL DEFAULT 0"
            ),
            "panel_status": (
                "ALTER TABLE storyboard_frames ADD COLUMN panel_status "
                "TEXT NOT NULL DEFAULT 'DRAFT'"
            ),
            "character_design_reference": (
                "ALTER TABLE storyboard_frames ADD COLUMN character_design_reference "
                "TEXT NOT NULL DEFAULT ''"
            ),
            "scene_emotional_purpose": (
                "ALTER TABLE storyboard_frames ADD COLUMN scene_emotional_purpose "
                "TEXT NOT NULL DEFAULT ''"
            ),
            "scene_visual_information": (
                "ALTER TABLE storyboard_frames ADD COLUMN scene_visual_information "
                "TEXT NOT NULL DEFAULT ''"
            ),
        }
        for name, statement in migrations.items():
            if name not in columns:
                connection.execute(statement)
