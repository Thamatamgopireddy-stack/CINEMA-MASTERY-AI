import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

RESEARCH_CATEGORIES = (
    "Screenwriting",
    "Story structure",
    "Directing",
    "Cinematography",
    "Editing",
    "Acting",
    "Production design",
    "Sound design",
    "Music",
    "VFX",
    "Film production",
    "Indian cinema",
    "Telugu cinema",
    "Film history",
    "Audience psychology",
)


class AppSettings(BaseModel):
    project_root: Path = Field(default_factory=lambda: Path(__file__).resolve().parents[1])
    sqlite_path: Path = Field(default=Path("data/sqlite/cinema.db"))
    chroma_path: Path = Field(default=Path("data/chroma"))
    documents_path: Path = Field(default=Path("data/documents"))
    embedding_model: str = "chroma-default"
    passage_size: int = 1000
    passage_overlap: int = 150
    search_provider: str = ""
    search_api_key: str = ""
    search_api_url: str = ""
    image_provider: str = ""
    image_api_key: str = ""
    image_api_url: str = ""

    def resolved(self, relative_path: Path) -> Path:
        if relative_path.is_absolute():
            return relative_path
        return self.project_root / relative_path


def get_settings() -> AppSettings:
    project_root = Path(__file__).resolve().parents[1]
    load_dotenv(project_root / ".env")
    settings = AppSettings()
    settings.project_root = project_root
    settings.embedding_model = os.getenv(
        "EMBEDDING_MODEL", settings.embedding_model
    )
    settings.passage_size = int(os.getenv("PASSAGE_SIZE", settings.passage_size))
    settings.passage_overlap = int(
        os.getenv("PASSAGE_OVERLAP", settings.passage_overlap)
    )
    settings.search_provider = os.getenv("SEARCH_PROVIDER", "")
    settings.search_api_key = os.getenv("SEARCH_API_KEY", "")
    settings.search_api_url = os.getenv("SEARCH_API_URL", "")
    settings.image_provider = os.getenv("IMAGE_PROVIDER", "")
    settings.image_api_key = os.getenv("IMAGE_API_KEY", "")
    settings.image_api_url = os.getenv("IMAGE_API_URL", "")
    settings.resolved(settings.sqlite_path).parent.mkdir(parents=True, exist_ok=True)
    for relative in (settings.chroma_path, settings.documents_path):
        settings.resolved(relative).mkdir(parents=True, exist_ok=True)
    return settings
