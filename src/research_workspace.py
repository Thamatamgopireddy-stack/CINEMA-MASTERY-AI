import re
from datetime import date
from typing import Any

import httpx
from chromadb.errors import ChromaError

from src.config import AppSettings
from src.db import Database
from src.repository import DocumentRepository, ResearchRepository
from src.research import ExternalSearchProvider, NoProvider, ResearchProvider
from src.services import DocumentService


class ResearchWorkspace:
    def __init__(
        self,
        settings: AppSettings,
        provider: ResearchProvider | None = None,
    ) -> None:
        self.settings = settings
        self.database = Database(settings.resolved(settings.sqlite_path))
        self.documents = DocumentRepository(self.database)
        self.research = ResearchRepository(self.database)
        self.document_service = DocumentService(settings)
        if provider is not None:
            self.provider = provider
        elif settings.search_provider and settings.search_api_key:
            self.provider = ExternalSearchProvider(
                settings.search_provider,
                settings.search_api_key,
                settings.search_api_url,
            )
        else:
            self.provider = NoProvider()

    def build_report(
        self,
        question: str,
        authors: list[str] | None = None,
        include_web: bool = False,
        category: str | None = None,
    ) -> dict[str, Any]:
        question = question.strip()
        if not question:
            raise ValueError("Research question is required.")

        authors = [author.strip() for author in (authors or []) if author.strip()]
        if authors and len(authors) < 2:
            raise ValueError("Author comparison requires at least two author names.")

        evidence_query = _evidence_query(question, authors)
        local_hits = self.documents.keyword_search(
            evidence_query,
            limit=12,
            category=category,
        )
        semantic_error = None
        try:
            semantic_hits = self._semantic_hits(evidence_query, limit=8)
        except (
            ChromaError,
            httpx.HTTPError,
            ImportError,
            OSError,
            RuntimeError,
            ValueError,
        ) as error:
            semantic_hits = []
            semantic_error = str(error)
        if category:
            semantic_hits = [
                hit
                for hit in semantic_hits
                if str(hit.get("category", "")).lower() == category.lower()
            ]
        local_hits = self._merge_passages(local_hits, semantic_hits)
        author_hits = {
            author: self.documents.keyword_search(
                evidence_query,
                limit=8,
                author=author,
                category=category,
            )
            for author in authors
        }
        verified_sources = self.research.search_sources(evidence_query)

        external_results = []
        if include_web:
            external_results = self.provider.search(question, limit=8)

        references: list[dict[str, Any]] = []
        for hit in local_hits:
            references.append(
                {
                    "kind": "LOCAL_BOOK",
                    "title": hit.get("title"),
                    "author": hit.get("author"),
                    "publisher": hit.get("publisher"),
                    "publication_year": hit.get("publication_year"),
                    "access_date": hit.get("access_date"),
                    "import_date": hit.get("import_date"),
                    "url": hit.get("source_url"),
                    "section": hit.get("section_title"),
                    "page_start": hit.get("page_start"),
                    "page_end": hit.get("page_end"),
                    "passage": hit.get("text"),
                    "verification_status": "USER_SUPPLIED_DOCUMENT",
                }
            )
        for result in external_results:
            existing = self.research.find_by_title_url(result.title, result.url)
            if existing and existing["verification_status"] == "VERIFIED":
                if all(source["id"] != existing["id"] for source in verified_sources):
                    verified_sources.append(existing)
                continue
            if not existing:
                self.research.create_source(
                    result.title,
                    result.author,
                    result.organisation,
                    result.publisher,
                    None,
                    result.url,
                    result.snippet,
                    "UNVERIFIED",
                )
            references.append(
                {
                    "kind": "EXTERNAL_WEB_CANDIDATE",
                    "title": result.title,
                    "author": result.author,
                    "organisation": result.organisation,
                    "publisher": result.publisher,
                    "url": result.url,
                    "passage": result.snippet,
                    "verification_status": "UNVERIFIED_SEARCH_RESULT",
                    "access_date": date.today().isoformat(),
                }
            )
        for source in verified_sources:
            references.append(
                {
                    "kind": "VERIFIED_RESEARCH_SOURCE",
                    "title": source["title"],
                    "author": source.get("author"),
                    "organisation": source.get("organisation"),
                    "publisher": source.get("publisher"),
                    "publication_year": source.get("publication_year"),
                    "url": source.get("url"),
                    "passage": source.get("relevant_passage"),
                    "verification_status": "VERIFIED_BY_USER",
                    "access_date": source.get("access_date"),
                }
            )

        report = self._format_report(
            question,
            local_hits,
            references,
            authors,
            author_hits,
            include_web,
            verified_sources,
            semantic_error,
        )
        mode = "AUTHOR_COMPARISON" if authors else "RESEARCH"
        report_id = self.research.create_report(
            question,
            report,
            mode,
            authors,
            references,
        )
        return {
            "id": report_id,
            "question": question,
            "mode": mode,
            "report_markdown": report,
            "source_references": references,
            "local_passages": local_hits,
            "external_candidate_count": len(external_results),
            "semantic_error": semantic_error,
        }

    def _semantic_hits(self, question: str, limit: int) -> list[dict]:
        result = self.document_service.search(question, limit=limit)
        documents = result.get("documents", [[]])[0]
        metadatas = result.get("metadatas", [[]])[0]
        return [
            {
                **metadata,
                "text": text,
                "page_start": metadata.get("page_start") or None,
                "page_end": metadata.get("page_end") or None,
            }
            for text, metadata in zip(documents, metadatas)
        ]

    @staticmethod
    def _merge_passages(
        keyword_hits: list[dict],
        semantic_hits: list[dict],
    ) -> list[dict]:
        merged: list[dict] = []
        seen: set[tuple[str, str, str]] = set()
        for hit in keyword_hits + semantic_hits:
            key = (
                str(hit.get("document_id", "")),
                str(hit.get("passage_number", "")),
                str(hit.get("text", "")),
            )
            if key in seen:
                continue
            seen.add(key)
            merged.append(hit)
        return merged

    @staticmethod
    def _format_report(
        question: str,
        local_hits: list[dict],
        references: list[dict[str, Any]],
        authors: list[str],
        author_hits: dict[str, list[dict]],
        include_web: bool,
        verified_sources: list[dict],
        semantic_error: str | None,
    ) -> str:
        if local_hits:
            short_answer = (
                "Relevant passages were found in the local library. The evidence below "
                "is provided for a grounded answer; interpret it in context rather than "
                "treating one source as universally authoritative."
            )
        else:
            short_answer = (
                "No matching passage was found in the local library. This report does "
                "not assert a factual answer without source evidence."
            )

        book_findings = []
        for index, hit in enumerate(local_hits, start=1):
            page = (
                f"p. {hit['page_start']}"
                if hit.get("page_start") is not None
                else "page reference unavailable"
            )
            section = hit.get("section_title") or "section not identified"
            book_findings.append(
                f"{index}. **{hit.get('title', 'Untitled')}** "
                f"({hit.get('author') or 'author not identified'}), "
                f"{section}, {page}:\n"
                f"   > {str(hit.get('text', '')).replace(chr(10), ' ')}"
            )
        if not book_findings:
            book_findings.append(
                "No matching local-book passages found. Add relevant legally supplied "
                "material or broaden the query."
            )

        web_findings = [
            f"- **{source['title']}** — "
            f"{source.get('author') or source.get('organisation') or 'author not supplied'} "
            f"({source.get('url') or 'URL not supplied'}), access date "
            f"{source.get('access_date') or 'not recorded'}:\n"
            f"  > {source.get('relevant_passage')}\n"
            "  **Status: VERIFIED_BY_USER.**"
            for source in verified_sources
        ]
        if include_web:
            web_findings = [
                f"- **{source['title']}** — {source.get('author') or 'author not supplied'} "
                f"({source.get('url')})\n"
                f"  Candidate search snippet: {source.get('passage')}\n"
                "  **Status: UNVERIFIED.** Open and verify the source before relying on it."
                for source in references
                if source["kind"] == "EXTERNAL_WEB_CANDIDATE"
            ] + web_findings
            if not web_findings:
                web_findings = ["The configured provider returned no usable candidates."]
        else:
            web_findings = [
                "Web search was not requested. No new web evidence is represented in this report."
            ] + web_findings

        comparison = []
        if authors:
            comparison.append(
                "This is an evidence comparison, not a ranking. Neither approach is "
                "presented as universally correct."
            )
            for author in authors:
                hits = author_hits.get(author, [])
                if hits:
                    citation = "; ".join(
                        f"{hit.get('title')} ({_citation_location(hit)})"
                        for hit in hits[:4]
                    )
                    comparison.append(
                        f"- **{author}:** Retrieved {len(hits)} matching passage(s). "
                        f"Review the cited evidence: {citation}.\n"
                        + "\n".join(
                            f"  - Evidence: {str(hit.get('text', ''))[:450]}"
                            for hit in hits[:2]
                        )
                    )
                else:
                    comparison.append(
                        f"- **{author}:** No matching passage was retrieved from "
                        "documents attributed to this author."
                    )
        else:
            comparison.append("No author comparison was requested.")

        source_lines = []
        for index, source in enumerate(references, start=1):
            location = ""
            if source.get("page_start") is not None:
                location = f", p. {source['page_start']}"
            elif source.get("section"):
                location = f", {source['section']}"
            access_date = source.get("access_date") or source.get("import_date")
            access_note = f" Accessed/imported: {access_date}." if access_date else ""
            source_lines.append(
                f"{index}. {source.get('title')} — {source.get('author') or 'author unknown'}"
                f"{location}. {source.get('url') or 'Local legally supplied document'}."
                f" Status: {source.get('verification_status')}.{access_note}"
            )
        if not source_lines:
            source_lines.append("No supporting source references were retrieved.")

        semantic_warning = (
            f"- Semantic retrieval warning: {semantic_error}. "
            "Keyword findings are shown where available."
            if semantic_error
            else ""
        )

        return f"""# Research Report

## Research question
{question}

## Short answer
{short_answer}

## Detailed explanation
This is an evidence worksheet, not an automatically generated expert conclusion.
Read the cited passages and complete or revise the practical explanation below.

## Book-based findings
{chr(10).join(book_findings)}

## External-source findings
{chr(10).join(web_findings)}

## Differences between theories
{chr(10).join(comparison)}

## Practical filmmaking applications
- Application to test:
- Relevant department:
- What evidence supports this application:

## Film examples
No film examples are asserted unless supported by the retrieved sources. Add examples with
their own verifiable citations.

## Limitations and uncertainty
- Search relevance is not proof of correctness.
- Page references are included only when present in the source extraction.
- External search snippets are candidates, not verified evidence.
- The retrieved library may not contain the full context of a theory.
{semantic_warning}

## Source references
{chr(10).join(source_lines)}

**Report created:** {date.today().isoformat()}
"""


def _citation_location(hit: dict) -> str:
    section = hit.get("section_title") or "section unknown"
    page = (
        f"p. {hit['page_start']}"
        if hit.get("page_start")
        else "page unavailable"
    )
    return f"{section}, {page}"


def _evidence_query(question: str, authors: list[str]) -> str:
    query = question
    for author in authors:
        query = re.sub(re.escape(author), " ", query, flags=re.IGNORECASE)
    stop_words = {
        "a",
        "an",
        "and",
        "approach",
        "compare",
        "comparison",
        "does",
        "for",
        "how",
        "in",
        "is",
        "of",
        "on",
        "or",
        "the",
        "their",
        "to",
        "with",
    }
    terms = [
        term
        for term in re.findall(r"\w+", query.lower())
        if term not in stop_words and len(term) > 1
    ]
    return " ".join(terms) or question
