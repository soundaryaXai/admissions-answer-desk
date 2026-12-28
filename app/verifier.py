import re
from pathlib import Path

from app.config import settings
from app.models import Citation, ContactInfo, GeneratedAnswer, RetrievedChunk

REFUSAL_MESSAGE = "I couldn't find that in our documents. The front desk can help."
_MARKER_RE = re.compile(r"\[(\d+)\]")


def get_contact_info() -> ContactInfo:
    return ContactInfo(
        institute_name=settings.institute_name,
        phone=settings.institute_phone,
        hours=settings.institute_hours,
    )


def format_citation_label(source_file: str, page: int | None, doc_type: str = "pdf") -> str:
    """Format a readable footnote label such as 'Fee brochure, page 3' or 'FAQ'."""
    stem = Path(source_file).stem
    words = [w for w in re.split(r"[_\-\s]+", stem) if w]
    if not words:
        title = "Document"
    else:
        formatted_words: list[str] = []
        for idx, word in enumerate(words):
            if word.lower() in {"faq", "faqs", "jee", "neet", "pdf"}:
                formatted_words.append(word.upper())
            elif idx == 0:
                formatted_words.append(word.capitalize())
            else:
                formatted_words.append(word.lower())
        title = " ".join(formatted_words)

    if doc_type == "faq" or page is None:
        return title
    return f"{title}, page {page}"


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def verify_generated_answer(
    generated: GeneratedAnswer,
    retrieved: list[RetrievedChunk],
) -> tuple[bool, list[Citation], str | None]:
    """Verify that an LLM answer is properly cited against retrieved passages.

    Checks:
    1. Model marked the answer as supported and non-empty.
    2. At least one citation is provided for any factual answer.
    3. Inline markers [1], [2], ... in the answer match the citation indices 1-to-1.
    4. Every cited chunk_id exists in the retrieved passages.
    5. Every citation's quote actually appears in its retrieved passage.
    """
    if not generated.supported:
        return False, [], "model_refused"

    answer_text = generated.answer.strip()
    if not answer_text:
        return False, [], "empty_answer"

    if not generated.citations:
        return False, [], "missing_citations"

    # Check for duplicate citation indices
    citation_indices = [c.index for c in generated.citations]
    if len(citation_indices) != len(set(citation_indices)):
        return False, [], "duplicate_citation_index"

    # Check inline markers match citation indices 1-to-1
    markers_in_text = {int(m) for m in _MARKER_RE.findall(answer_text)}
    if not markers_in_text:
        return False, [], "missing_inline_markers"
    if markers_in_text != set(citation_indices):
        return False, [], "marker_citation_mismatch"

    retrieved_by_id = {p.chunk_id: p for p in retrieved}
    verified: list[Citation] = []

    for raw in sorted(generated.citations, key=lambda c: c.index):
        passage = retrieved_by_id.get(raw.chunk_id)
        if passage is None:
            return False, [], f"unretrieved_chunk:{raw.chunk_id}"

        quote = raw.quote.strip()
        if len(quote) < 3:
            return False, [], f"empty_quote:{raw.chunk_id}"

        if _normalize_text(quote) not in _normalize_text(passage.text):
            return False, [], f"quote_not_in_passage:{raw.chunk_id}"

        verified.append(
            Citation(
                index=raw.index,
                chunk_id=passage.chunk_id,
                label=format_citation_label(
                    passage.source_file, passage.page, passage.doc_type
                ),
                source_file=passage.source_file,
                page=passage.page,
                passage=passage.text,
                quote=quote,
            )
        )

    return True, verified, None
