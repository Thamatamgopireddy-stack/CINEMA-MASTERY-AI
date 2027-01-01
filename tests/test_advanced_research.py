import json
import sqlite3
from datetime import date

import pymupdf
from docx import Document

from src.config import AppSettings
from src.db import Database
from src.ingestion import extract_document
from src.models import DocumentMetadata, Passage
from src.repository import DocumentRepository, ResearchRepository
from src.research import ExternalSearchProvider, ResearchResult
from src.research_workspace import ResearchWorkspace
from src.services import DocumentService


class FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {
            "results": [
                {
                    "title": "Film source",
                    "url": "https://example.org/film",
                    "snippet": "An unverified candidate summary.",
                    "author": "Researcher",
                }
            ]
        }


class FakeProvider:
    def search(self, query: str, limit: int = 10) -> list[ResearchResult]:
        return [
            ResearchResult(
                title="Web candidate",
                url="https://example.org/candidate",
                snippet="This search snippet is not verified evidence.",
                author="Web Author",
            )
        ]


def test_pdf_metadata_toc_and_real_page_references(tmp_path):
    path = tmp_path / "book.pdf"
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "First chapter evidence.")
    pdf.new_page().insert_text((72, 72), "Second chapter evidence.")
    pdf.set_toc([[1, "Story Structure", 1], [1, "Scene Design", 2]])
    pdf.set_metadata({"title": "PDF Film Book", "author": "PDF Author"})
    pdf.save(path)
    pdf.close()

    extracted = extract_document(path)

    assert extracted.title == "PDF Film Book"
    assert extracted.author == "PDF Author"
    assert [section.page_number for section in extracted.sections] == [1, 2]
    assert [section.title for section in extracted.sections] == [
        "Story Structure",
        "Scene Design",
    ]


def test_docx_heading_and_author_metadata(tmp_path):
    path = tmp_path / "book.docx"
    document = Document()
    document.core_properties.title = "Directing Book"
    document.core_properties.author = "Director Author"
    document.add_paragraph("Chapter 1: Blocking", style="Heading 1")
    document.add_paragraph("Blocking shapes audience attention.")
    document.save(path)

    extracted = extract_document(path)

    assert extracted.title == "Directing Book"
    assert extracted.author == "Director Author"
    assert extracted.sections[0].title == "Chapter 1: Blocking"
    assert extracted.sections[0].page_number is None


def test_docx_default_generator_is_not_mistaken_for_book_author(tmp_path):
    path = tmp_path / "no-author.docx"
    document = Document()
    document.add_paragraph("Text without core author metadata.")
    document.save(path)

    extracted = extract_document(path)

    assert extracted.author is None
    assert any("did not contain an author" in problem for problem in extracted.problems)


def test_scanned_pdf_failure_is_recorded(tmp_path):
    source = tmp_path / "scanned.pdf"
    pdf = pymupdf.open()
    pdf.new_page()
    pdf.save(source)
    pdf.close()
    settings = AppSettings(project_root=tmp_path)
    service = DocumentService(settings)

    result = service.ingest(
        source,
        "Scanned film book",
        None,
        None,
        None,
        None,
        "User supplied legally.",
        category="Film history",
    )
    document = service.repository.list_documents()[0]

    assert result["processing_status"] == "FAILED"
    assert "OCR is required" in result["error"]
    assert document["processing_status"] == "FAILED"
    assert "OCR is required" in json.loads(document["extraction_problems"])[0]


def test_markdown_import_categorizes_and_stores_chapter_passages(tmp_path, monkeypatch):
    class FakeRetriever:
        def __init__(self, *args, **kwargs):
            pass

        def add(self, ids, texts, metadatas):
            assert len(ids) == len(texts) == len(metadatas)

    monkeypatch.setattr("src.services.PassageRetriever", FakeRetriever)
    source = tmp_path / "notes.md"
    source.write_text(
        "# Cinematography Notes\n\n"
        "## Motivated Lighting\n\nA motivated source gives light a story reason.\n",
        encoding="utf-8",
    )
    settings = AppSettings(project_root=tmp_path, passage_size=50, passage_overlap=10)
    service = DocumentService(settings)

    result = service.ingest(
        source,
        "",
        None,
        None,
        None,
        None,
        "User supplied legally.",
        category="Cinematography",
    )
    document = service.repository.list_documents()[0]
    passages = service.keyword_search("motivated")

    assert result["processing_status"] == "COMPLETED"
    assert document["title"] == "Cinematography Notes"
    assert document["category"] == "Cinematography"
    assert "Motivated Lighting" in json.loads(document["chapter_headings"])
    assert passages[0]["section_title"] == "Motivated Lighting"
    assert passages[0]["page_start"] is None
    assert document["import_date"]
    assert json.loads(document["extraction_problems"])


def test_indexing_failure_is_persisted_as_processing_problem(tmp_path, monkeypatch):
    class FailedRetriever:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("Embedding model unavailable")

    monkeypatch.setattr("src.services.PassageRetriever", FailedRetriever)
    source = tmp_path / "failure.txt"
    source.write_text("A film note with enough searchable text.", encoding="utf-8")
    service = DocumentService(AppSettings(project_root=tmp_path))

    result = service.ingest(
        source,
        "Index failure",
        None,
        None,
        None,
        None,
        "Legal test note",
    )
    saved = service.repository.list_documents()[0]

    assert result["processing_status"] == "FAILED"
    assert "indexing failed" in result["error"].lower()
    assert saved["processing_status"] == "FAILED"
    assert "Embedding model unavailable" in json.loads(saved["extraction_problems"])[-1]


def test_research_report_comparison_history_and_unverified_web(tmp_path):
    settings = AppSettings(project_root=tmp_path)
    database = Database(settings.resolved(settings.sqlite_path))
    documents = DocumentRepository(database)
    sources = ResearchRepository(database)

    for author, title, passage in (
        (
            "Author One",
            "Story Construction One",
            "Story construction builds causality through choice.",
        ),
        (
            "Author Two",
            "Story Construction Two",
            "Story construction uses a compact beat sequence.",
        ),
    ):
        document_id = documents.create(
            DocumentMetadata(
                title=title,
                author=author,
                file_name=f"{author}.txt",
                file_type=".txt",
                legal_source_note="Legal test material.",
                sha256=f"hash-{author}",
                pages=1,
                access_date=date.today(),
            )
        )
        documents.add_passages(
            document_id,
            [
                Passage(
                    document_id=document_id,
                    passage_number=1,
                    text=passage,
                    page_start=1,
                    page_end=1,
                    section_title="Story Construction",
                )
            ],
        )
    workspace = ResearchWorkspace(settings, provider=FakeProvider())
    workspace.document_service.search = lambda query, limit=5: {
        "documents": [[]],
        "metadatas": [[]],
    }

    report = workspace.build_report(
        "Compare Author One approach to story construction with Author Two approach",
        authors=["Author One", "Author Two"],
        include_web=True,
    )
    saved = sources.get_report(report["id"])
    history = sources.list_reports("story construction")
    references = json.loads(saved["source_references"])

    assert report["mode"] == "AUTHOR_COMPARISON"
    assert "Author One" in report["report_markdown"]
    assert "causality through choice" in report["report_markdown"]
    assert "compact beat sequence" in report["report_markdown"]
    assert "UNVERIFIED" in report["report_markdown"]
    assert any(item["kind"] == "EXTERNAL_WEB_CANDIDATE" for item in references)
    assert history[0]["id"] == report["id"]


def test_configured_search_provider_contract(monkeypatch):
    def fake_get(url, params, headers, timeout):
        assert params["q"] == "lighting"
        assert headers["Authorization"] == "Bearer test-secret"
        return FakeResponse()

    monkeypatch.setattr("src.research.requests.get", fake_get)
    provider = ExternalSearchProvider(
        "Configured provider",
        "test-secret",
        "https://search.example/api",
    )

    results = provider.search("lighting")

    assert results[0].title == "Film source"
    assert results[0].url == "https://example.org/film"


def test_unverified_search_result_can_be_manually_verified(tmp_path):
    database = Database(tmp_path / "cinema.db")
    repository = ResearchRepository(database)
    source_id = repository.create_source(
        "Candidate source",
        "Author",
        None,
        None,
        None,
        "https://example.org/candidate",
        "Search snippet only",
        "UNVERIFIED",
    )

    repository.verify_source(
        source_id,
        "Author",
        "Film Research Group",
        "Publisher",
        2024,
        "https://example.org/candidate",
        "Passage checked on the actual source page.",
    )
    saved = repository.find_by_title_url(
        "Candidate source",
        "https://example.org/candidate",
    )

    assert saved["verification_status"] == "VERIFIED"
    assert saved["relevant_passage"] == "Passage checked on the actual source page."
    assert saved["publication_year"] == 2024


def test_keyword_search_author_and_category_filters_apply_to_all_terms(tmp_path):
    database = Database(tmp_path / "cinema.db")
    repository = DocumentRepository(database)
    for author, category, text in (
        ("Author A", "Story structure", "Causality creates structural tension."),
        ("Author B", "Editing", "Montage creates rhythmic tension."),
    ):
        document_id = repository.create(
            DocumentMetadata(
                title=f"{author} book",
                author=author,
                file_name=f"{author}.txt",
                file_type=".txt",
                legal_source_note="Legal test material.",
                sha256=f"filter-{author}",
                pages=1,
                access_date=date.today(),
                category=category,
            )
        )
        repository.add_passages(
            document_id,
            [
                Passage(
                    document_id=document_id,
                    passage_number=1,
                    text=text,
                )
            ],
        )

    matches = repository.keyword_search(
        "causality montage",
        author="Author A",
        category="Story structure",
    )

    assert len(matches) == 1
    assert matches[0]["author"] == "Author A"


def test_existing_library_database_migrates_without_losing_documents(tmp_path):
    database_path = tmp_path / "legacy.db"
    connection = sqlite3.connect(database_path)
    connection.execute(
        """
        CREATE TABLE documents (
            id INTEGER PRIMARY KEY,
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
        )
        """
    )
    connection.execute(
        """
        INSERT INTO documents(
            title, file_name, file_type, legal_source_note, sha256, access_date
        ) VALUES ('Existing Film Book', 'existing.pdf', '.pdf', 'Legal', 'legacy-hash',
                  '2025-01-01')
        """
    )
    connection.commit()
    connection.close()

    database = Database(database_path)

    with database.connect() as migrated:
        columns = {
            row["name"] for row in migrated.execute("PRAGMA table_info(documents)")
        }
        existing = migrated.execute(
            "SELECT title FROM documents WHERE sha256='legacy-hash'"
        ).fetchone()
        report_table = migrated.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='research_reports'"
        ).fetchone()

    assert {"chapter_headings", "extraction_problems", "import_date"} <= columns
    assert existing["title"] == "Existing Film Book"
    assert report_table is not None


def test_report_preserves_keyword_results_when_semantic_backend_fails(tmp_path):
    settings = AppSettings(project_root=tmp_path)
    database = Database(settings.resolved(settings.sqlite_path))
    repository = DocumentRepository(database)
    document_id = repository.create(
        DocumentMetadata(
            title="Story Notes",
            author="Researcher",
            file_name="story.txt",
            file_type=".txt",
            legal_source_note="Legal test material.",
            sha256="report-fallback",
            pages=0,
            access_date=date.today(),
        )
    )
    repository.add_passages(
        document_id,
        [
            Passage(
                document_id=document_id,
                passage_number=1,
                text="Story structure relies on causal choices.",
            )
        ],
    )
    workspace = ResearchWorkspace(settings)

    def failed_semantic_search(query, limit=5):
        raise RuntimeError("Embedding download unavailable")

    workspace.document_service.search = failed_semantic_search
    result = workspace.build_report("story structure")

    assert result["semantic_error"] == "Embedding download unavailable"
    assert result["local_passages"]
    assert "Semantic retrieval warning" in result["report_markdown"]
    assert "page reference unavailable" in result["report_markdown"]
