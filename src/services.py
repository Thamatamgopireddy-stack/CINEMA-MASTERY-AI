import shutil
from datetime import date
from pathlib import Path

import httpx
from chromadb.errors import ChromaError

from src.config import AppSettings
from src.db import Database
from src.ingestion import (
    DocumentSection,
    extract_document,
    sha256_file,
    split_passages,
)
from src.logging_config import configure_logging
from src.models import DocumentMetadata, Passage
from src.repository import DocumentRepository
from src.retrieval import PassageRetriever


class DocumentService:
    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.database = Database(settings.resolved(settings.sqlite_path))
        self.repository = DocumentRepository(self.database)
        self.logger = configure_logging(settings.resolved(Path("logs")))

    def ingest(
        self,
        source_path: Path,
        title: str,
        author: str | None,
        publisher: str | None,
        organisation: str | None,
        source_url: str | None,
        legal_source_note: str,
        publication_year: int | None = None,
        category: str | None = None,
        source: str | None = None,
        source_name: str | None = None,
    ) -> dict:
        suffix = source_path.suffix.lower()
        original_file_name = source_name or source_path.name
        if suffix not in {".pdf", ".docx", ".txt", ".md"}:
            raise ValueError("Only PDF, DOCX, TXT and Markdown files are accepted")

        sha256 = sha256_file(source_path)
        existing = self.repository.find_by_hash(sha256)
        if existing:
            return {"duplicate": True, "document": existing}

        destination = (
            self.settings.resolved(self.settings.documents_path)
            / f"{sha256}{suffix}"
        )
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            extracted = extract_document(source_path)
        except (ValueError, OSError, RuntimeError) as error:
            if source_path.resolve() != destination.resolve():
                shutil.copy2(source_path, destination)
            metadata = DocumentMetadata(
                title=title.strip() or Path(original_file_name).stem,
                author=author or None,
                publisher=publisher or None,
                organisation=organisation or None,
                source_url=source_url or None,
                file_name=original_file_name,
                file_type=suffix,
                legal_source_note=legal_source_note,
                sha256=sha256,
                pages=0,
                access_date=date.today(),
                file_path=str(destination),
                processing_status="FAILED",
                extraction_problems=[str(error)],
                publication_year=publication_year or None,
                category=category or None,
                source=source or None,
            )
            failed_id = self.repository.create(metadata)
            self.logger.error(
                "Document extraction failed (id=%s, file=%s): %s",
                failed_id,
                original_file_name,
                error,
            )
            return {
                "duplicate": False,
                "document_id": failed_id,
                "passage_count": 0,
                "processing_status": "FAILED",
                "error": str(error),
            }

        if source_path.resolve() != destination.resolve():
            shutil.copy2(source_path, destination)

        metadata = DocumentMetadata(
            title=title.strip() or extracted.title or Path(original_file_name).stem,
            author=author or extracted.author or None,
            publisher=publisher or None,
            organisation=organisation or None,
            source_url=source_url or None,
            file_name=original_file_name,
            file_type=suffix,
            legal_source_note=legal_source_note,
            sha256=sha256,
            pages=extracted.pages,
            access_date=date.today(),
            file_path=str(destination),
            processing_status=(
                "NEEDS_OCR" if extracted.ocr_required else "COMPLETED"
            ),
            ocr_required=extracted.ocr_required,
            chapter_headings=[
                section.title
                for section in (extracted.sections or [])
                if section.title
            ],
            extraction_problems=extracted.problems or [],
            publication_year=publication_year or None,
            category=category or None,
            source=source or None,
        )
        document_id = self.repository.create(metadata)

        passages: list[Passage] = []
        sections = extracted.sections or [
            DocumentSection(None, extracted.text, None)
        ]
        if extracted.pages:
            for section in sections:
                for text in split_passages(
                    section.text,
                    self.settings.passage_size,
                    self.settings.passage_overlap,
                ):
                    passages.append(
                        Passage(
                            document_id=document_id,
                            passage_number=len(passages) + 1,
                            text=text,
                            page_start=section.page_number,
                            page_end=section.page_number,
                            section_title=section.title,
                        )
                    )
        else:
            for section in sections:
                for text in split_passages(
                    section.text,
                    self.settings.passage_size,
                    self.settings.passage_overlap,
                ):
                    passages.append(
                        Passage(
                            document_id=document_id,
                            passage_number=len(passages) + 1,
                            text=text,
                            page_start=None,
                            page_end=None,
                            section_title=section.title,
                        )
                    )
        passage_ids = self.repository.add_passages(document_id, passages)

        try:
            retriever = PassageRetriever(
                self.settings.resolved(self.settings.chroma_path),
                self.settings.embedding_model,
            )
            retriever.add(
                ids=[f"passage-{passage_id}" for passage_id in passage_ids],
                texts=[passage.text for passage in passages],
                metadatas=[
                    {
                        "document_id": document_id,
                        "title": metadata.title,
                        "author": metadata.author or "",
                        "publisher": metadata.publisher or "",
                        "organisation": metadata.organisation or "",
                        "source_url": metadata.source_url or "",
                        "passage_number": passage.passage_number,
                        "page_start": passage.page_start or 0,
                        "page_end": passage.page_end or 0,
                        "section_title": passage.section_title or "",
                        "category": metadata.category or "",
                    }
                    for passage in passages
                ],
            )
        except (
            ChromaError,
            httpx.HTTPError,
            ImportError,
            OSError,
            RuntimeError,
            ValueError,
        ) as error:
            problems = (extracted.problems or []) + [
                f"Vector indexing failed: {error}"
            ]
            self.repository.update_processing_status(
                document_id,
                "FAILED",
                problems,
            )
            self.logger.exception(
                "Vector indexing failed (document_id=%s)", document_id
            )
            return {
                "duplicate": False,
                "document_id": document_id,
                "passage_count": len(passages),
                "processing_status": "FAILED",
                "error": "Text was extracted, but vector indexing failed. "
                "Review the extraction problem and retry indexing.",
                "extraction_problems": problems,
            }
        return {
            "duplicate": False,
            "document_id": document_id,
            "passage_count": len(passages),
            "processing_status": metadata.processing_status,
            "extraction_problems": extracted.problems or [],
            "chapter_headings": metadata.chapter_headings,
        }

    def search(self, query: str, limit: int = 5) -> dict:
        retriever = PassageRetriever(
            self.settings.resolved(self.settings.chroma_path),
            self.settings.embedding_model,
        )
        return retriever.query(query, limit)

    def keyword_search(self, query: str, limit: int = 10) -> list[dict]:
        return self.repository.keyword_search(query, limit)

