import json
import sys
from pathlib import Path

import streamlit as st

project_root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(project_root))

from src.config import RESEARCH_CATEGORIES, get_settings  # noqa: E402
from src.db import Database  # noqa: E402
from src.repository import ResearchRepository  # noqa: E402
from src.research_workspace import ResearchWorkspace  # noqa: E402

st.set_page_config(page_title="Research Workspace", layout="wide")
st.title("Research Workspace")
st.caption(
    "Build evidence-based research reports from your local library. Retrieved evidence "
    "is not automatically treated as an expert conclusion."
)

settings = get_settings()
database = Database(settings.resolved(settings.sqlite_path))
workspace = ResearchWorkspace(settings)
research_repository = ResearchRepository(database)

tab_research, tab_sources, tab_history = st.tabs(
    ["Research question", "Source verification", "Research history"]
)

with tab_research:
    question = st.text_area("Research question", height=90)
    comparison_enabled = st.checkbox("Compare different authors")
    author_text = ""
    if comparison_enabled:
        author_text = st.text_input(
            "Author names separated by commas",
            placeholder="Author One, Author Two",
        )
    category = st.selectbox(
        "Limit local library to category",
        ["All categories", *RESEARCH_CATEGORIES],
    )
    web_configured = bool(settings.search_provider and settings.search_api_key)
    include_web = st.checkbox(
        "Search configured external web provider",
        value=False,
        disabled=not web_configured,
        help=(
            "Set SEARCH_PROVIDER, SEARCH_API_KEY and SEARCH_API_URL in .env. "
            "Provider fees and availability depend on that provider."
        ),
    )
    if not web_configured:
        st.info(
            "No external search provider is configured. Web evidence is unavailable "
            "until you configure one. You can still research the local library and "
            "manually record sources found through Antigravity browser research."
        )

    if st.button("Search evidence and save report", type="primary"):
        authors = (
            [author.strip() for author in author_text.split(",") if author.strip()]
            if comparison_enabled
            else []
        )
        try:
            result = workspace.build_report(
                question,
                authors=authors,
                include_web=include_web,
                category=None if category == "All categories" else category,
            )
            st.session_state["active_research_report_id"] = result["id"]
            st.session_state["active_research_report"] = result["report_markdown"]
            st.success(
                f"Saved research report {result['id']} with "
                f"{len(result['source_references'])} source reference(s)."
            )
            if result.get("semantic_error"):
                st.warning(
                    "Semantic retrieval was unavailable; keyword and verified-source "
                    "results were used where available. See the saved report limitations."
                )
        except Exception as error:
            st.error(f"Research could not be completed: {error}")

    report_id = st.session_state.get("active_research_report_id")
    report_text = st.session_state.get("active_research_report")
    if report_id and report_text:
        st.subheader(f"Research report {report_id}")
        edited_report = st.text_area(
            "Review and edit report",
            report_text,
            height=500,
            key=f"research_report_editor_{report_id}",
        )
        if st.button("Save report edits"):
            try:
                research_repository.update_report(report_id, edited_report)
                st.session_state["active_research_report"] = edited_report
                st.success("Report edits saved.")
            except Exception as error:
                st.error(f"Could not save report: {error}")

with tab_sources:
    st.subheader("Record or verify a source")
    st.write(
        "External search snippets are candidates, not verified evidence. Open the source, "
        "check author/title and the cited passage, then mark your verification."
    )
    title = st.text_input("Source title")
    author = st.text_input("Author")
    organisation = st.text_input("Organisation")
    publisher = st.text_input("Publisher")
    year = st.number_input("Publication year (0 if unknown)", 0, 2100, 0)
    url = st.text_input("URL")
    passage = st.text_area("Relevant passage or verified finding")
    reviewed = st.checkbox("I opened and checked this source and passage.")
    if st.button("Save source record"):
        if not title.strip():
            st.error("Source title is required.")
        elif not (url.strip() or organisation.strip()):
            st.error("Provide a URL or organisation.")
        elif not passage.strip():
            st.error("Record the relevant passage or finding.")
        elif not reviewed:
            st.error("Verify the source before marking it as verified.")
        else:
            try:
                existing = research_repository.find_by_title_url(
                    title.strip(),
                    url.strip(),
                )
                if existing:
                    if (
                        existing["verification_status"] != "VERIFIED"
                        and reviewed
                        and passage.strip()
                    ):
                        research_repository.verify_source(
                            existing["id"],
                            author.strip() or None,
                            organisation.strip() or None,
                            publisher.strip() or None,
                            int(year) or None,
                            url.strip() or None,
                            passage.strip(),
                        )
                        st.success(
                            f"Updated duplicate {existing['id']} as verified."
                        )
                    else:
                        st.warning(
                            f"Duplicate detected. Existing record ID: {existing['id']}."
                        )
                else:
                    source_id = research_repository.create_source(
                        title.strip(),
                        author.strip() or None,
                        organisation.strip() or None,
                        publisher.strip() or None,
                        int(year) or None,
                        url.strip() or None,
                        passage.strip(),
                        "VERIFIED",
                    )
                    st.success(f"Saved verified source {source_id}.")
            except Exception as error:
                st.error(f"Source could not be saved: {error}")

    st.subheader("Saved source records")
    for source in research_repository.list_sources():
        with st.expander(
            f"{source['title']} — {source['verification_status']} "
            f"(ID {source['id']})"
        ):
            st.write(
                f"Author: {source.get('author') or 'Unknown'} | "
                f"Organisation: {source.get('organisation') or 'Unknown'} | "
                f"Publisher: {source.get('publisher') or 'Unknown'}"
            )
            st.write(f"URL: {source.get('url') or 'Not supplied'}")
            st.write(f"Access date: {source.get('access_date') or 'Not recorded'}")
            st.write(source.get("relevant_passage") or "No passage recorded.")

with tab_history:
    st.subheader("Search previous reports")
    history_query = st.text_input("Search report questions or contents")
    reports = research_repository.list_reports(history_query)
    if reports:
        selected_id = st.selectbox(
            "Saved report",
            [report["id"] for report in reports],
            format_func=lambda report_id: next(
                f"{report['research_question']} — {report['created_at']}"
                for report in reports
                if report["id"] == report_id
            ),
        )
        selected_report = research_repository.get_report(selected_id)
        if selected_report:
            st.markdown(selected_report["report_markdown"])
            st.caption(
                f"Mode: {selected_report['mode']} | "
                f"Authors: {', '.join(json.loads(selected_report['authors'])) or 'None'}"
            )
    else:
        st.info("No matching saved reports.")
