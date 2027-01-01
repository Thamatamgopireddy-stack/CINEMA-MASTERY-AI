import pymupdf
from docx import Document

from src.ingestion import extract_document


def test_pdf_ingestion_preserves_pages(tmp_path):
    path = tmp_path / "film.pdf"
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Cinema storytelling")
    pdf.save(path)
    pdf.close()

    extracted = extract_document(path)

    assert extracted.pages == 1
    assert "Cinema storytelling" in extracted.text
    assert extracted.page_texts[0]


def test_scanned_pdf_is_reported_for_ocr(tmp_path):
    path = tmp_path / "scanned.pdf"
    pdf = pymupdf.open()
    pdf.new_page()
    pdf.save(path)
    pdf.close()

    try:
        extract_document(path)
    except ValueError as error:
        assert "OCR is required" in str(error)
    else:
        raise AssertionError("Scanned PDF should not be imported")


def test_docx_and_markdown_ingestion(tmp_path):
    docx_path = tmp_path / "notes.docx"
    document = Document()
    document.add_paragraph("A legally supplied filmmaking note.")
    document.save(docx_path)

    md_path = tmp_path / "notes.md"
    md_path.write_text("# Lighting\n\nMotivated source.", encoding="utf-8")

    assert "filmmaking note" in extract_document(docx_path).text
    assert "Motivated source" in extract_document(md_path).text
