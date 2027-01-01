import json

from src.db import Database
from src.models import DocumentMetadata, Passage, Project, StoryItem
from src.reference_images import validate_reference_image


class ProjectRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create(self, project: Project) -> int:
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO projects(title, source_language, original_story, status)
                VALUES (?, ?, ?, ?)
                """,
                (
                    project.title,
                    project.source_language,
                    project.original_story,
                    project.status,
                ),
            )
            return int(cursor.lastrowid)

    def list_all(self) -> list[dict]:
        with self.database.connect() as connection:
            return [
                dict(row)
                for row in connection.execute("SELECT * FROM projects ORDER BY updated_at DESC")
            ]

    def get(self, project_id: int) -> dict | None:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
            return dict(row) if row else None

    def add_story_item(self, item: StoryItem) -> int:
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO story_items(
                    project_id, fact_type, content, status, source_location,
                    confidence, approved
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.project_id,
                    item.fact_type,
                    item.content,
                    item.status.value,
                    item.source_location,
                    item.confidence,
                    int(item.approved),
                ),
            )
            return int(cursor.lastrowid)

    def list_story_items(self, project_id: int) -> list[dict]:
        with self.database.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    "SELECT * FROM story_items WHERE project_id = ? ORDER BY id",
                    (project_id,),
                )
            ]


class ProjectReferenceRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def add_image(
        self,
        project_id: int,
        file_name: str,
        media_type: str,
        sha256: str,
        category: str,
        notes: str,
        image_data: bytes,
    ) -> int | None:
        image_details = validate_reference_image(image_data)
        if image_details["media_type"] != media_type:
            raise ValueError("Reference image format does not match its media type.")
        if image_details["sha256"] != sha256:
            raise ValueError("Reference image checksum does not match its content.")
        with self.database.connect() as connection:
            if (
                connection.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone()
                is None
            ):
                raise KeyError(f"Project {project_id} was not found")
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO project_reference_images(
                    project_id, file_name, media_type, sha256, category, notes, image_data
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    file_name,
                    media_type,
                    sha256,
                    category,
                    notes,
                    image_data,
                ),
            )
            return int(cursor.lastrowid) if cursor.rowcount else None

    def list_images(self, project_id: int, query: str = "") -> list[dict]:
        terms = [term for term in query.strip().split() if term]
        conditions = ["project_id=?"]
        values: list[str | int] = [project_id]
        for term in terms:
            conditions.append("(file_name LIKE ? OR category LIKE ? OR notes LIKE ?)")
            pattern = f"%{term}%"
            values.extend((pattern, pattern, pattern))
        with self.database.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    f"""
                    SELECT id, project_id, file_name, media_type, sha256,
                           category, notes, image_data, created_at
                    FROM project_reference_images
                    WHERE {" AND ".join(conditions)}
                    ORDER BY created_at DESC, id DESC
                    """,
                    values,
                )
            ]


class DocumentRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def find_by_hash(self, sha256: str) -> dict | None:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM documents WHERE sha256 = ?", (sha256,)
            ).fetchone()
            return dict(row) if row else None

    def create(self, metadata: DocumentMetadata) -> int:
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO documents(
                    title, author, publisher, organisation, source_url,
                    file_name, file_type, legal_source_note, sha256, pages,
                    access_date, extra_json, publication_year, category,
                    source, file_path, processing_status, ocr_required,
                    chapter_headings, extraction_problems, import_date
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    metadata.title,
                    metadata.author,
                    metadata.publisher,
                    metadata.organisation,
                    metadata.source_url,
                    metadata.file_name,
                    metadata.file_type,
                    metadata.legal_source_note,
                    metadata.sha256,
                    metadata.pages,
                    metadata.access_date.isoformat(),
                    json.dumps(metadata.extra, ensure_ascii=False),
                    metadata.publication_year,
                    metadata.category,
                    metadata.source,
                    metadata.file_path,
                    metadata.processing_status,
                    int(metadata.ocr_required),
                    json.dumps(metadata.chapter_headings, ensure_ascii=False),
                    json.dumps(metadata.extraction_problems, ensure_ascii=False),
                    metadata.import_date.isoformat(),
                ),
            )
            return int(cursor.lastrowid)

    def add_passages(self, document_id: int, passages: list[Passage]) -> list[int]:
        with self.database.connect() as connection:
            ids: list[int] = []
            for passage in passages:
                cursor = connection.execute(
                    """
                    INSERT INTO passages(
                        document_id, passage_number, text, page_start,
                        page_end, section_title
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        document_id,
                        passage.passage_number,
                        passage.text,
                        passage.page_start,
                        passage.page_end,
                        passage.section_title,
                    ),
                )
                ids.append(int(cursor.lastrowid))
            return ids

    def list_documents(self) -> list[dict]:
        with self.database.connect() as connection:
            return [
                dict(row)
                for row in connection.execute("SELECT * FROM documents ORDER BY created_at DESC")
            ]

    def update_processing_status(
        self,
        document_id: int,
        status: str,
        problems: list[str],
    ) -> None:
        with self.database.connect() as connection:
            connection.execute(
                """
                UPDATE documents
                SET processing_status=?, extraction_problems=?
                WHERE id=?
                """,
                (status, json.dumps(problems, ensure_ascii=False), document_id),
            )

    def keyword_search(
        self,
        query: str,
        limit: int = 10,
        author: str | None = None,
        category: str | None = None,
    ) -> list[dict]:
        terms = [term for term in query.strip().split() if term]
        if not terms:
            return []
        conditions = (
            "("
            + " OR ".join(
                "(p.text LIKE ? OR p.section_title LIKE ? OR d.title LIKE ?)" for _ in terms
            )
            + ")"
        )
        values: list[object] = []
        for term in terms:
            pattern = f"%{term}%"
            values.extend((pattern, pattern, pattern))
        author_clause = ""
        if author:
            author_clause = " AND lower(COALESCE(d.author, '')) = lower(?)"
            values.append(author.strip())
        category_clause = ""
        if category:
            category_clause = " AND lower(COALESCE(d.category, '')) = lower(?)"
            values.append(category.strip())
        ranking_values: list[str] = []
        for term in terms:
            pattern = f"%{term}%"
            ranking_values.extend((pattern, pattern, pattern))
        if limit < 1:
            raise ValueError("limit must be positive")
        values.append(limit)
        with self.database.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    f"""
                    SELECT p.*, d.title, d.author, d.publisher, d.organisation,
                           d.source_url, d.file_name, d.category, d.publication_year,
                           d.access_date, d.import_date
                    FROM passages p
                    JOIN documents d ON d.id = p.document_id
                    WHERE {conditions}{author_clause}{category_clause}
                    ORDER BY (
                        {
                        " + ".join(
                            "(CASE WHEN p.text LIKE ? OR p.section_title LIKE ? "
                            "OR d.title LIKE ? THEN 1 ELSE 0 END)"
                            for _ in terms
                        )
                    }
                    ) DESC, p.document_id, p.passage_number
                    LIMIT ?
                    """,
                    values[:-1] + ranking_values + values[-1:],
                )
            ]


class ResearchRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create_source(
        self,
        title: str,
        author: str | None,
        organisation: str | None,
        publisher: str | None,
        publication_year: int | None,
        url: str | None,
        passage: str | None,
        verification_status: str,
        duplicate_of: int | None = None,
    ) -> int:
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO research_sources(
                    title, author, organisation, publisher, publication_year,
                    url, access_date, relevant_passage, verification_status,
                    duplicate_of
                ) VALUES (?, ?, ?, ?, ?, ?, CURRENT_DATE, ?, ?, ?)
                """,
                (
                    title,
                    author,
                    organisation,
                    publisher,
                    publication_year or None,
                    url,
                    passage,
                    verification_status,
                    duplicate_of,
                ),
            )
            return int(cursor.lastrowid)

    def find_by_title_url(self, title: str, url: str) -> dict | None:
        with self.database.connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM research_sources
                WHERE lower(title)=lower(?) OR (url IS NOT NULL AND lower(url)=lower(?))
                LIMIT 1
                """,
                (title.strip(), url.strip()),
            ).fetchone()
            return dict(row) if row else None

    def verify_source(
        self,
        source_id: int,
        author: str | None,
        organisation: str | None,
        publisher: str | None,
        publication_year: int | None,
        url: str | None,
        relevant_passage: str,
    ) -> None:
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE research_sources
                SET author=?, organisation=?, publisher=?, publication_year=?,
                    url=?, relevant_passage=?, access_date=CURRENT_DATE,
                    verification_status='VERIFIED'
                WHERE id=?
                """,
                (
                    author,
                    organisation,
                    publisher,
                    publication_year,
                    url,
                    relevant_passage,
                    source_id,
                ),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Research source {source_id} was not found")

    def list_sources(self) -> list[dict]:
        with self.database.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    "SELECT * FROM research_sources ORDER BY created_at DESC"
                )
            ]

    def search_sources(self, query: str) -> list[dict]:
        terms = [term for term in query.strip().split() if term]
        if not terms:
            return []
        conditions = " AND ".join(
            "(title LIKE ? OR COALESCE(relevant_passage, '') LIKE ?)" for _ in terms
        )
        values: list[str] = []
        for term in terms:
            pattern = f"%{term}%"
            values.extend((pattern, pattern))
        with self.database.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    f"""
                    SELECT * FROM research_sources
                    WHERE verification_status='VERIFIED' AND {conditions}
                    ORDER BY created_at DESC
                    LIMIT 10
                    """,
                    values,
                )
            ]

    def create_report(
        self,
        question: str,
        report_markdown: str,
        mode: str,
        authors: list[str],
        source_references: list[dict],
    ) -> int:
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO research_reports(
                    research_question, report_markdown, mode, authors,
                    source_references
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    question,
                    report_markdown,
                    mode,
                    json.dumps(authors, ensure_ascii=False),
                    json.dumps(source_references, ensure_ascii=False),
                ),
            )
            return int(cursor.lastrowid)

    def update_report(self, report_id: int, report_markdown: str) -> None:
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE research_reports
                SET report_markdown=?, updated_at=CURRENT_TIMESTAMP
                WHERE id=?
                """,
                (report_markdown, report_id),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Research report {report_id} was not found")

    def list_reports(self, search: str = "") -> list[dict]:
        pattern = f"%{search.strip()}%"
        with self.database.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT id, research_question, mode, authors, created_at, updated_at
                    FROM research_reports
                    WHERE research_question LIKE ? OR report_markdown LIKE ?
                    ORDER BY updated_at DESC
                    """,
                    (pattern, pattern),
                )
            ]

    def get_report(self, report_id: int) -> dict | None:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM research_reports WHERE id=?", (report_id,)
            ).fetchone()
            return dict(row) if row else None
