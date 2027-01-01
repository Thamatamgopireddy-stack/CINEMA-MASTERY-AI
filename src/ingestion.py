import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from docx import Document as DocxDocument


@dataclass
class ExtractedDocument:
    text: str
    pages: int
    page_texts: list[str]
    ocr_required: bool = False
    title: str | None = None
    author: str | None = None
    sections: list["DocumentSection"] | None = None
    problems: list[str] | None = None


@dataclass(frozen=True)
class DocumentSection:
    title: str | None
    text: str
    page_number: int | None = None


CHAPTER_PATTERN = re.compile(
    r"^\s*((chapter|part|section)\s+[\divx]+[^\n]*|"
    r"(అధ్యాయం)\s*[\d౦-౯]*[^\n]*)\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def _text_sections(text: str, page_number: int | None = None) -> list[DocumentSection]:
    sections: list[DocumentSection] = []
    current_title = None
    current: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        is_markdown_heading = bool(re.match(r"^#{1,6}\s+\S", stripped))
        is_chapter = bool(CHAPTER_PATTERN.match(stripped))
        if is_markdown_heading or is_chapter:
            if current:
                body = "\n".join(current).strip()
                if body:
                    sections.append(DocumentSection(current_title, body, page_number))
                current = []
            current_title = (
                stripped.lstrip("#").strip() if is_markdown_heading else stripped
            )
        elif stripped:
            current.append(stripped)
    if current:
        sections.append(
            DocumentSection(current_title, "\n".join(current).strip(), page_number)
        )
    return sections or ([DocumentSection(None, text.strip(), page_number)] if text.strip() else [])


def _plain_text_metadata(text: str) -> tuple[str | None, str | None]:
    title_match = re.search(r"(?m)^\s*title:\s*(.+?)\s*$", text)
    author_match = re.search(r"(?m)^\s*author:\s*(.+?)\s*$", text)
    heading_match = re.search(r"(?m)^\s{0,3}#\s+(.+?)\s*$", text)
    title = (
        title_match.group(1).strip(" \"'")
        if title_match
        else heading_match.group(1).strip()
        if heading_match
        else None
    )
    author = author_match.group(1).strip(" \"'") if author_match else None
    return title, author


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def extract_document(path: Path) -> ExtractedDocument:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        with pymupdf.open(path) as pdf:
            page_texts = [page.get_text("text").strip() for page in pdf]
            if not any(page_text.strip() for page_text in page_texts):
                raise ValueError(
                    "This PDF appears to be scanned or has no extractable text. "
                    "OCR is required; the document was not imported."
                )
            metadata = pdf.metadata or {}
            toc = pdf.get_toc()
        sections: list[DocumentSection] = []
        problems: list[str] = []
        blank_pages = [
            str(page_number)
            for page_number, page_text in enumerate(page_texts, start=1)
            if not page_text
        ]
        if blank_pages:
            problems.append(
                "Pages "
                + ", ".join(blank_pages)
                + " contain no extractable text; OCR may be required."
            )
        for page_number, page_text in enumerate(page_texts, start=1):
            page_sections = _text_sections(page_text, page_number)
            for section in page_sections:
                sections.append(
                    DocumentSection(
                        section.title or _bookmark_for_page(toc, page_number),
                        section.text,
                        section.page_number,
                    )
                )
        if not toc:
            problems.append("No PDF table of contents/bookmarks were found.")
        if not metadata.get("title"):
            problems.append("PDF metadata did not contain a title.")
        if not metadata.get("author"):
            problems.append("PDF metadata did not contain an author.")
        return ExtractedDocument(
            text="\n\n".join(page_texts),
            pages=len(page_texts),
            page_texts=page_texts,
            ocr_required=bool(blank_pages),
            title=metadata.get("title") or None,
            author=metadata.get("author") or None,
            sections=sections,
            problems=problems,
        )

    if suffix == ".docx":
        document = DocxDocument(path)
        sections: list[DocumentSection] = []
        current_title = None
        current: list[str] = []
        for paragraph in document.paragraphs:
            paragraph_text = paragraph.text.strip()
            if not paragraph_text:
                continue
            style_name = paragraph.style.name.lower() if paragraph.style else ""
            if style_name.startswith("heading") or CHAPTER_PATTERN.match(paragraph_text):
                if current:
                    sections.append(DocumentSection(current_title, "\n".join(current)))
                    current = []
                current_title = paragraph_text
            else:
                current.append(paragraph_text)
        if current:
            sections.append(DocumentSection(current_title, "\n".join(current)))
        text = "\n\n".join(
            [f"## {section.title}\n{section.text}" if section.title else section.text
             for section in sections]
        )
        if not text.strip():
            raise ValueError("The DOCX document contains no extractable text.")
        properties = document.core_properties
        detected_author = properties.author
        if detected_author and detected_author.strip().casefold() == "python-docx":
            detected_author = None
        problems = []
        if not properties.title:
            problems.append("DOCX metadata did not contain a title.")
        if not detected_author:
            problems.append("DOCX metadata did not contain an author.")
        return ExtractedDocument(
            text=text,
            pages=0,
            page_texts=[text],
            title=properties.title or None,
            author=detected_author or None,
            sections=sections,
            problems=problems,
        )

    if suffix == ".txt":
        for encoding in ("utf-8-sig", "utf-16", "utf-8"):
            try:
                text = path.read_text(encoding=encoding)
                if not text.strip():
                    raise ValueError("The TXT document contains no text.")
                title, author = _plain_text_metadata(text)
                return ExtractedDocument(
                    text=text,
                    pages=0,
                    page_texts=[text],
                    title=title,
                    author=author,
                    sections=_text_sections(text),
                    problems=(
                        []
                        if title and author
                        else ["TXT metadata could not identify both title and author."]
                    ),
                )
            except UnicodeDecodeError:
                continue
        raise ValueError("TXT file encoding could not be detected")

    if suffix == ".md":
        text = path.read_text(encoding="utf-8")
        if not text.strip():
            raise ValueError("The Markdown document contains no text.")
        title, author = _plain_text_metadata(text)
        return ExtractedDocument(
            text=text,
            pages=0,
            page_texts=[text],
            title=title,
            author=author,
            sections=_text_sections(text),
            problems=(
                []
                if title and author
                else ["Markdown metadata could not identify both title and author."]
            ),
        )

    raise ValueError(f"Unsupported file type: {suffix}")


def _bookmark_for_page(toc: list[list], page_number: int) -> str | None:
    applicable = [entry for entry in toc if len(entry) >= 3 and entry[2] <= page_number]
    return str(applicable[-1][1]) if applicable else None


def split_passages(
    text: str,
    passage_size: int = 1000,
    passage_overlap: int = 150,
) -> list[str]:
    if passage_size <= 0:
        raise ValueError("passage_size must be positive")
    if passage_overlap < 0:
        raise ValueError("passage_overlap cannot be negative")
    if passage_overlap >= passage_size:
        raise ValueError("passage_overlap must be smaller than passage_size")

    clean_text = " ".join(text.split())
    if not clean_text:
        return []

    passages: list[str] = []
    start = 0
    while start < len(clean_text):
        end = min(start + passage_size, len(clean_text))
        if end < len(clean_text):
            boundary_candidates = [
                clean_text.rfind(mark, start + passage_size // 2, end)
                for mark in (". ", "? ", "! ", "; ", ", ", " ")
            ]
            boundary = max(boundary_candidates)
            if boundary > start:
                end = boundary + 1
        passages.append(clean_text[start:end])
        if end == len(clean_text):
            break
        start = end - passage_overlap
    return passages

