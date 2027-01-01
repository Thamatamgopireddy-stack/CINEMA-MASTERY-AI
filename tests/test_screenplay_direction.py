from src.screenplay_direction import (
    retrieve_screenplay_references,
    screenplay_approaches,
)


def test_approaches_have_materially_different_focuses():
    approaches = screenplay_approaches()

    assert len(approaches) == 4
    assert len({item["id"] for item in approaches}) == 4
    assert len({item["presentation"] for item in approaches}) == 4
    assert all(item["preservation"] for item in approaches)


def test_knowledge_references_use_only_retrieved_passages():
    class FakeRepository:
        def keyword_search(self, query, limit=10):
            if "scene objective" not in query:
                return []
            return [
                {
                    "document_id": 3,
                    "passage_number": 2,
                    "title": "A Supplied Book",
                    "author": "A Supplied Author",
                    "text": "Retrieved passage text.",
                    "page_start": 17,
                    "page_end": 17,
                    "section_title": "Scene Design",
                }
            ]

    references = retrieve_screenplay_references(FakeRepository())

    assert references == [
        {
            "title": "A Supplied Book",
            "author": "A Supplied Author",
            "concept": "Scene construction",
            "location": "Page 17",
            "passage": "Retrieved passage text.",
            "application": (
                "Retrieved as a reference for scene construction. "
                "A story-specific application still requires human review."
            ),
            "document_id": 3,
            "passage_number": 2,
        }
    ]
