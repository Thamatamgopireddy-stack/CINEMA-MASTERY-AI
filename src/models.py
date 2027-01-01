from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class SourceStatus(StrEnum):
    ORIGINAL_FACT = "ORIGINAL FACT"
    INTERPRETATION = "INTERPRETATION"
    SUGGESTION = "SUGGESTION"
    UNRESOLVED = "UNRESOLVED"


class Project(BaseModel):
    id: int | None = None
    title: str
    source_language: str = "Mixed"
    original_story: str
    status: str = "draft"
    created_at: datetime | None = None
    updated_at: datetime | None = None


class StoryItem(BaseModel):
    project_id: int
    fact_type: str
    content: str
    status: SourceStatus
    source_location: str | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    approved: bool = False


class DocumentMetadata(BaseModel):
    id: int | None = None
    title: str
    author: str | None = None
    publisher: str | None = None
    organisation: str | None = None
    source_url: str | None = None
    file_name: str
    file_type: str
    legal_source_note: str
    sha256: str
    pages: int = 0
    access_date: date
    import_date: date = Field(default_factory=date.today)
    publication_year: int | None = None
    category: str | None = None
    source: str | None = None
    file_path: str | None = None
    processing_status: str = "COMPLETED"
    ocr_required: bool = False
    chapter_headings: list[str] = Field(default_factory=list)
    extraction_problems: list[str] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)


class Passage(BaseModel):
    document_id: int
    passage_number: int
    text: str
    page_start: int | None = None
    page_end: int | None = None
    section_title: str | None = None
