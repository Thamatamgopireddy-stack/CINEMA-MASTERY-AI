from datetime import date

from src.db import Database
from src.models import DocumentMetadata, Passage
from src.repository import DocumentRepository
from src.research import NoProvider, source_fingerprint


def test_duplicate_source_fingerprint_is_stable():
    first = source_fingerprint("A Cinema Book", "https://example.org/book")
    second = source_fingerprint("a cinema book", "https://EXAMPLE.ORG/book")
    assert first == second


def test_no_research_provider_has_clear_error():
    try:
        NoProvider().search("camera theory")
    except RuntimeError as error:
        assert "No external research provider" in str(error)
    else:
        raise AssertionError("NoProvider should explain the missing provider")


def test_keyword_search_and_citation_metadata(tmp_path):
    database = Database(tmp_path / "cinema.db")
    repository = DocumentRepository(database)
    document_id = repository.create(
        DocumentMetadata(
            title="Lighting Basics",
            author="Test Author",
            publisher="Test Publisher",
            source_url="https://example.org/light",
            file_name="lighting.txt",
            file_type=".txt",
            legal_source_note="Legally supplied test document.",
            sha256="testhash",
            pages=2,
            access_date=date.today(),
            publication_year=2024,
            category="Cinematography",
            source="Legal text",
            file_path=str(tmp_path / "lighting.txt"),
        )
    )
    repository.add_passages(
        document_id,
        [
            Passage(
                document_id=document_id,
                passage_number=1,
                text="Motivated lighting comes from a visible story source.",
                page_start=2,
                page_end=2,
            )
        ],
    )

    matches = repository.keyword_search("motivated lighting")

    assert len(matches) == 1
    assert matches[0]["page_start"] == 2
    assert matches[0]["author"] == "Test Author"
    assert matches[0]["publisher"] == "Test Publisher"


def test_duplicate_document_hash_is_detected(tmp_path):
    database = Database(tmp_path / "cinema.db")
    repository = DocumentRepository(database)
    metadata = DocumentMetadata(
        title="Duplicate Test",
        file_name="same.txt",
        file_type=".txt",
        legal_source_note="Legally supplied test.",
        sha256="identical-document-hash",
        pages=1,
        access_date=date.today(),
        file_path=str(tmp_path / "same.txt"),
    )
    repository.create(metadata)

    existing = repository.find_by_hash("identical-document-hash")

    assert existing is not None
    assert existing["title"] == "Duplicate Test"
