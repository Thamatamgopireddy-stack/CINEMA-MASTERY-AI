import json
import sys
import tempfile
from pathlib import Path

import streamlit as st

project_root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(project_root))

from src.config import RESEARCH_CATEGORIES, get_settings  # noqa: E402
from src.services import DocumentService  # noqa: E402

st.set_page_config(page_title="Book Library", layout="wide")
st.title("Personal Film School Library")
st.caption(
    "Import only documents you are legally permitted to use. Original files stay in "
    "this project folder."
)

settings = get_settings()
service = DocumentService(settings)

with st.expander("Add a book, article or research note", expanded=True):
    uploaded = st.file_uploader(
        "PDF, DOCX, TXT or Markdown",
        type=["pdf", "docx", "txt", "md"],
    )
    title = st.text_input("Title (leave blank to use detected metadata or filename)")
    author = st.text_input("Author (optional)")
    publisher = st.text_input("Publisher (optional)")
    organisation = st.text_input("Organisation (optional)")
    source_url = st.text_input("Source URL (optional)")
    publication_year = st.number_input(
        "Publication year (0 if unknown)",
        min_value=0,
        max_value=2100,
        value=0,
    )
    category = st.selectbox("Research category", RESEARCH_CATEGORIES)
    source = st.text_input("Source/acquisition note")
    legal_permission = st.checkbox(
        "I own this document or have legal permission to import and search it."
    )

    if st.button("Extract, categorize and index"):
        if uploaded is None:
            st.error("Choose a document.")
        elif not legal_permission:
            st.error("Confirm legal permission before importing this document.")
        else:
            try:
                with tempfile.NamedTemporaryFile(
                    suffix=Path(uploaded.name).suffix,
                    delete=False,
                    dir=settings.resolved(settings.documents_path),
                ) as temporary:
                    temporary.write(uploaded.getbuffer())
                    temporary_path = Path(temporary.name)
                try:
                    result = service.ingest(
                        temporary_path,
                        title.strip(),
                        author.strip() or None,
                        publisher.strip() or None,
                        organisation.strip() or None,
                        source_url.strip() or None,
                        "User confirmed ownership or legal permission.",
                        int(publication_year) or None,
                        category,
                        source.strip() or None,
                        uploaded.name,
                    )
                finally:
                    temporary_path.unlink(missing_ok=True)

                if result["duplicate"]:
                    st.warning(
                        "This exact file is already in the library "
                        f"(document ID {result['document']['id']})."
                    )
                elif result["processing_status"] == "FAILED":
                    st.error(result.get("error", "Document processing failed."))
                    for problem in result.get("extraction_problems", []):
                        st.warning(problem)
                else:
                    st.success(
                        f"Indexed document {result['document_id']} with "
                        f"{result['passage_count']} passages."
                    )
                    for heading in result.get("chapter_headings", []):
                        st.caption(f"Detected heading: {heading}")
                    for problem in result.get("extraction_problems", []):
                        st.warning(problem)
            except Exception as error:
                st.error(f"Import failed: {error}")

st.subheader("Library catalogue")
documents = service.repository.list_documents()
if not documents:
    st.info("Your library is empty.")
else:
    for document in documents:
        with st.expander(
            f"{document['title']} — {document.get('author') or 'author unknown'} "
            f"({document.get('processing_status', 'UNKNOWN')})"
        ):
            st.write(
                f"**Category:** {document.get('category') or 'Not categorized'}"
            )
            st.write(
                f"**Publisher:** {document.get('publisher') or 'Unknown'} | "
                f"**Year:** {document.get('publication_year') or 'Unknown'}"
            )
            st.write(
                f"**Pages:** {document.get('pages') or 'Not available'} | "
                f"**Source:** "
                f"{document.get('source') or document.get('source_url') or 'Not recorded'}"
            )
            st.write(
                f"**Import date:** {document.get('import_date') or 'Not recorded'}"
            )
            headings = json.loads(document.get("chapter_headings") or "[]")
            problems = json.loads(document.get("extraction_problems") or "[]")
            st.write("**Detected chapters/headings:**")
            st.write(", ".join(headings) if headings else "None detected")
            if problems:
                st.warning("Extraction notes: " + " ".join(problems))

st.subheader("Search your library")
query = st.text_input("Search question or terms")
search_mode = st.radio("Search mode", ["Semantic", "Keyword"], horizontal=True)
if st.button("Search library"):
    if not query.strip():
        st.error("Enter a search question.")
    else:
        try:
            if search_mode == "Keyword":
                matches = service.keyword_search(query)
                for match in matches:
                    st.markdown(
                        f"**{match['title']}** — "
                        f"{match.get('author') or 'author unknown'}"
                    )
                    if match.get("page_start") is not None:
                        st.caption(f"Page {match['page_start']}")
                    elif match.get("section_title"):
                        st.caption(match["section_title"])
                    st.write(match["text"])
                if not matches:
                    st.info("No matching passages found.")
            else:
                results = service.search(query)
                docs = results.get("documents", [[]])[0]
                metadatas = results.get("metadatas", [[]])[0]
                distances = results.get("distances", [[]])[0]
                for passage, metadata, distance in zip(docs, metadatas, distances):
                    page = metadata.get("page_start")
                    section = metadata.get("section_title")
                    location = f"Page {page}" if page else (section or "page unavailable")
                    st.markdown(
                        f"**{metadata.get('title', 'Untitled')}** — "
                        f"{metadata.get('author') or 'author unknown'} "
                        f"({location}) — similarity distance {distance:.3f}"
                    )
                    st.write(passage)
                if not docs:
                    st.info("No indexed passages found.")
        except Exception as error:
            st.error(f"Search failed: {error}")
