from app.models import GeneratedAnswer, RawCitation, RetrievedChunk
from app.verifier import format_citation_label, verify_generated_answer


def _sample_passages() -> list[RetrievedChunk]:
    return [
        RetrievedChunk(
            chunk_id="fee_brochure_p3_c0",
            source_file="fee_brochure.pdf",
            page=3,
            text="JEE Pinnacle 2-Year annual tuition fee is INR 1,45,000.\nFees can be paid in three instalments.",
            score=0.88,
            doc_type="pdf",
            scope="shared",
        ),
        RetrievedChunk(
            chunk_id="faq_faq_c0",
            source_file="faq.txt",
            page=None,
            text="Q: Are demo classes available?\nA: Yes, students may attend two free demo classes before enrolling.",
            score=0.72,
            doc_type="faq",
            scope="shared",
        ),
    ]


def test_format_citation_label():
    assert format_citation_label("fee_brochure.pdf", 3, "pdf") == "Fee brochure, page 3"
    assert format_citation_label("faq.txt", None, "faq") == "FAQ"
    assert format_citation_label("admission_rules.pdf", 1, "pdf") == "Admission rules, page 1"


def test_verify_passes_for_valid_cited_answer():
    generated = GeneratedAnswer(
        supported=True,
        answer="The JEE Pinnacle 2-Year annual tuition fee is INR 1,45,000 [1], and two free demo classes are offered [2].",
        citations=[
            RawCitation(
                index=1,
                chunk_id="fee_brochure_p3_c0",
                quote="JEE Pinnacle 2-Year annual tuition fee is INR 1,45,000.",
            ),
            RawCitation(
                index=2,
                chunk_id="faq_faq_c0",
                quote="students may attend two free demo classes before enrolling",
            ),
        ],
    )
    ok, citations, reason = verify_generated_answer(generated, _sample_passages())
    assert ok is True
    assert reason is None
    assert len(citations) == 2
    assert citations[0].label == "Fee brochure, page 3"
    assert citations[1].label == "FAQ"
    assert citations[1].page is None


def test_verify_rejects_factual_answer_without_citations():
    generated = GeneratedAnswer(
        supported=True,
        answer="The annual fee is INR 1,45,000.",
        citations=[],
    )
    ok, citations, reason = verify_generated_answer(generated, _sample_passages())
    assert ok is False
    assert citations == []
    assert reason == "missing_citations"


def test_verify_rejects_marker_mismatch():
    generated = GeneratedAnswer(
        supported=True,
        answer="The fee is INR 1,45,000 [1] with scholarships [2].",
        citations=[
            RawCitation(
                index=1,
                chunk_id="fee_brochure_p3_c0",
                quote="JEE Pinnacle 2-Year annual tuition fee is INR 1,45,000.",
            )
        ],
    )
    ok, _, reason = verify_generated_answer(generated, _sample_passages())
    assert ok is False
    assert reason == "marker_citation_mismatch"


def test_verify_rejects_unretrieved_chunk_id():
    generated = GeneratedAnswer(
        supported=True,
        answer="The fee is INR 1,45,000 [1].",
        citations=[
            RawCitation(
                index=1,
                chunk_id="invented_chunk_p9_c0",
                quote="JEE Pinnacle 2-Year annual tuition fee is INR 1,45,000.",
            )
        ],
    )
    ok, _, reason = verify_generated_answer(generated, _sample_passages())
    assert ok is False
    assert reason == "unretrieved_chunk:invented_chunk_p9_c0"


def test_verify_rejects_fabricated_quote():
    generated = GeneratedAnswer(
        supported=True,
        answer="Hostel fees are INR 60,000 [1].",
        citations=[
            RawCitation(
                index=1,
                chunk_id="fee_brochure_p3_c0",
                quote="Hostel fees are INR 60,000 per year.",
            )
        ],
    )
    ok, _, reason = verify_generated_answer(generated, _sample_passages())
    assert ok is False
    assert reason == "quote_not_in_passage:fee_brochure_p3_c0"


def test_verify_handles_whitespace_normalization_in_quote():
    generated = GeneratedAnswer(
        supported=True,
        answer="Fees can be paid in three instalments [1].",
        citations=[
            RawCitation(
                index=1,
                chunk_id="fee_brochure_p3_c0",
                quote="INR 1,45,000. Fees can be paid in three instalments.",
            )
        ],
    )
    ok, citations, reason = verify_generated_answer(generated, _sample_passages())
    assert ok is True
    assert reason is None
    assert len(citations) == 1
