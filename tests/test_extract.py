import pymupdf
import pytest

from app.extract import (
    DocumentExtractionError,
    UnreadablePDFError,
    extract_faq_text,
    extract_pdf_bytes,
)


def _make_pdf(page_texts: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in page_texts:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text, fontsize=11)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _make_pdf_with_table() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 40), "VidyaPath Academy Fee Structure Overview for 2026-27.", fontsize=12)

    # Draw a 3-row x 3-col bordered table
    x_coords = [50, 220, 360, 500]
    y_coords = [70, 100, 130, 160]
    for y in y_coords:
        page.draw_line((x_coords[0], y), (x_coords[-1], y))
    for x in x_coords:
        page.draw_line((x, y_coords[0]), (x, y_coords[-1]))

    rows = [
        ["Course", "Duration", "Annual Fee"],
        ["JEE Pinnacle", "2 Years", "INR 1,45,000"],
        ["NEET Sankalp", "2 Years", "INR 1,35,000"],
    ]
    for r_idx, row in enumerate(rows):
        for c_idx, cell in enumerate(row):
            page.insert_text((x_coords[c_idx] + 6, y_coords[r_idx] + 20), cell, fontsize=10)

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def test_extract_multipage_pdf_keeps_pages_separate():
    pdf = _make_pdf(
        [
            "Page one contains VidyaPath Academy JEE course eligibility details and schedules.",
            "Page two covers hostel support, library hours, and scholarship test dates.",
        ]
    )
    pages = extract_pdf_bytes(pdf, "brochure.pdf")

    assert len(pages) == 2
    assert pages[0].page == 1
    assert pages[0].source_file == "brochure.pdf"
    assert pages[0].doc_type == "pdf"
    assert "JEE course eligibility" in pages[0].text
    assert pages[1].page == 2
    assert "scholarship test dates" in pages[1].text


def test_extract_pdf_rejects_unreadable_pages_and_lists_numbers():
    pdf = _make_pdf(
        [
            "This first page has plenty of readable text about admission rules and fees.",
            "   short   ",  # < 30 non-whitespace chars -> unreadable (page 2)
            "Page three also has enough readable text about batch timings and batches.",
            "",  # empty / image-only -> unreadable (page 4)
        ]
    )

    with pytest.raises(UnreadablePDFError) as exc_info:
        extract_pdf_bytes(pdf, "mixed_scan.pdf")

    err = exc_info.value
    assert err.unreadable_pages == [2, 4]
    assert "2, 4" in str(err)
    assert "not supported" in str(err).lower()


def test_extract_pdf_preserves_table_headers_and_rows():
    pdf = _make_pdf_with_table()
    pages = extract_pdf_bytes(pdf, "fees.pdf")

    assert len(pages) == 1
    text = pages[0].text
    assert "Course" in text
    assert "Annual Fee" in text
    assert "JEE Pinnacle" in text
    assert "INR 1,45,000" in text
    assert "| --- |" in text


def test_extract_faq_text_sets_page_none():
    faq = "Q: What are the office hours?\nA: Monday to Saturday, 9 AM to 6 PM."
    pages = extract_faq_text(faq, "faq.txt")

    assert len(pages) == 1
    assert pages[0].page is None
    assert pages[0].source_file == "faq.txt"
    assert pages[0].doc_type == "faq"
    assert "office hours" in pages[0].text


def test_extract_faq_text_rejects_empty():
    with pytest.raises(DocumentExtractionError):
        extract_faq_text("   \n\t  ", "empty.txt")
