import pytest

from app.chunker import chunk_pages
from app.models import ExtractedPage


def test_chunk_never_merges_across_pdf_pages():
    pages = [
        ExtractedPage(
            source_file="fees.pdf",
            page=1,
            text="Short text on page one about JEE Pinnacle fees.",
            doc_type="pdf",
        ),
        ExtractedPage(
            source_file="fees.pdf",
            page=2,
            text="Short text on page two about NEET Sankalp fees.",
            doc_type="pdf",
        ),
    ]
    chunks = chunk_pages(pages, chunk_size=700, chunk_overlap=120)

    assert len(chunks) == 2
    assert chunks[0].page == 1
    assert chunks[0].source_file == "fees.pdf"
    assert "page one" in chunks[0].text
    assert "page two" not in chunks[0].text
    assert chunks[1].page == 2
    assert "page two" in chunks[1].text


def test_chunk_splits_on_sentence_boundaries_with_overlap():
    sentences = [
        f"Sentence {i} explains a specific VidyaPath Academy admission policy rule."
        for i in range(1, 16)
    ]
    page = ExtractedPage(
        source_file="rules.pdf",
        page=1,
        text=" ".join(sentences),
        doc_type="pdf",
    )
    chunks = chunk_pages([page], chunk_size=260, chunk_overlap=80)

    assert len(chunks) >= 3
    for chunk in chunks:
        assert len(chunk.text) <= 260
        assert chunk.page == 1
        assert chunk.source_file == "rules.pdf"

    # Verify consecutive chunks share overlapping content
    overlap_found = any(
        any(s in chunks[i].text and s in chunks[i + 1].text for s in sentences)
        for i in range(len(chunks) - 1)
    )
    assert overlap_found


def test_chunk_keeps_faq_question_and_answer_together():
    faq_text = (
        "Q: Is there a scholarship test for Class 11 students?\n"
        "A: Yes, the VidyaPath Merit Scholarship Test (VMST) is held every second Sunday "
        "and offers up to 60% tuition fee waiver based on rank.\n\n"
        "Q: Can fees be paid in instalments?\n"
        "A: Yes, annual fees can be split into three instalments: 50% at admission, "
        "25% after 60 days, and 25% after 120 days.\n\n"
        "Q: Do you provide hostel accommodation?\n"
        "A: VidyaPath Academy is a day-scholar coaching institute and does not run an in-house hostel."
    )
    page = ExtractedPage(
        source_file="faq.txt",
        page=None,
        text=faq_text,
        doc_type="faq",
    )
    chunks = chunk_pages([page], chunk_size=260, chunk_overlap=40)

    assert len(chunks) == 3
    for chunk in chunks:
        assert chunk.page is None
        assert chunk.source_file == "faq.txt"
        assert chunk.doc_type == "faq"
        assert "Q:" in chunk.text and "A:" in chunk.text


def test_chunk_repeats_question_if_single_faq_exceeds_chunk_size():
    long_answer = " ".join(
        [f"Detail {i} about the scholarship documentation and verification steps." for i in range(1, 12)]
    )
    faq_text = f"Q: What documents are needed for the scholarship?\nA: {long_answer}"
    page = ExtractedPage(source_file="faq.txt", page=None, text=faq_text, doc_type="faq")

    chunks = chunk_pages([page], chunk_size=240, chunk_overlap=40)

    assert len(chunks) >= 2
    for chunk in chunks:
        assert chunk.page is None
        assert chunk.text.startswith("Q: What documents are needed for the scholarship?")


def test_chunk_repeats_table_header_when_table_is_split():
    table_lines = [
        "| Course | Duration | Annual Fee | Batch Timing |",
        "| --- | --- | --- | --- |",
        "| JEE Pinnacle 2-Year | 24 Months | INR 1,45,000 | 4:00 PM - 7:30 PM |",
        "| JEE Sprint 1-Year | 12 Months | INR 98,000 | 4:00 PM - 7:30 PM |",
        "| NEET Sankalp 2-Year | 24 Months | INR 1,35,000 | 4:00 PM - 7:30 PM |",
        "| NEET Repeaters Batch | 10 Months | INR 88,000 | 8:30 AM - 1:30 PM |",
        "| Foundation Class 9 | 10 Months | INR 52,000 | 5:00 PM - 7:00 PM |",
        "| Foundation Class 10 | 10 Months | INR 56,000 | 5:00 PM - 7:00 PM |",
    ]
    page = ExtractedPage(
        source_file="fee_brochure.pdf",
        page=3,
        text="\n".join(table_lines),
        doc_type="pdf",
    )

    chunks = chunk_pages([page], chunk_size=260, chunk_overlap=40)

    assert len(chunks) >= 3
    header = "| Course | Duration | Annual Fee | Batch Timing |"
    separator = "| --- | --- | --- | --- |"
    for chunk in chunks:
        assert chunk.page == 3
        assert chunk.text.startswith(f"{header}\n{separator}\n")

    # Ensure every course row appears in at least one chunk
    combined = "\n".join(c.text for c in chunks)
    for course in ["JEE Pinnacle", "JEE Sprint", "NEET Sankalp", "NEET Repeaters", "Foundation Class 9", "Foundation Class 10"]:
        assert course in combined


def test_chunk_validates_config_bounds():
    page = ExtractedPage(source_file="a.pdf", page=1, text="Some valid text here.", doc_type="pdf")
    with pytest.raises(ValueError):
        chunk_pages([page], chunk_size=0, chunk_overlap=0)
    with pytest.raises(ValueError):
        chunk_pages([page], chunk_size=200, chunk_overlap=200)
