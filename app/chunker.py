import re
from app.config import settings
from app.models import Chunk, ExtractedPage

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_FAQ_MARKER_RE = re.compile(r"(?m)^(?=(?:Q\d*\s*[:.]|Question\s*\d*\s*[:.]))", re.IGNORECASE)
_TABLE_SEP_RE = re.compile(r"^\|\s*---(?:\s*\|\s*---)*\s*\|$")


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", name).strip("_").lower()
    return slug or "doc"


def _is_markdown_table(block: str) -> bool:
    lines = [ln.strip() for ln in block.strip().splitlines() if ln.strip()]
    if len(lines) < 3:
        return False
    return (
        lines[0].startswith("|")
        and lines[0].endswith("|")
        and bool(_TABLE_SEP_RE.match(lines[1]))
        and all(ln.startswith("|") for ln in lines[2:])
    )


def _split_long_unit_by_words(text: str, max_len: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    parts: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if len(candidate) <= max_len:
            current = candidate
        else:
            parts.append(current)
            current = word
    parts.append(current)
    return parts


def _split_prose_into_units(paragraph: str, max_len: int) -> list[str]:
    """Split a paragraph into sentence-aligned units that fit within max_len."""
    para = paragraph.strip()
    if not para:
        return []
    if len(para) <= max_len:
        return [para]

    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(para) if s.strip()]
    units: list[str] = []
    for sent in sentences:
        if len(sent) <= max_len:
            units.append(sent)
        else:
            units.extend(_split_long_unit_by_words(sent, max_len))
    return units


def _overlap_tail(text: str, overlap: int) -> str:
    """Return up to `overlap` trailing characters aligned to sentence or word boundary."""
    if overlap <= 0 or not text:
        return ""
    if len(text) <= overlap:
        return text

    tail = text[-overlap:]
    # Prefer starting at a sentence boundary inside the tail if available
    sent_match = re.search(r"(?<=[.!?])\s+", tail)
    if sent_match and sent_match.end() < len(tail):
        return tail[sent_match.end() :].strip()

    # Otherwise avoid cutting in the middle of a word
    space_idx = tail.find(" ")
    if 0 < space_idx < len(tail) - 1:
        return tail[space_idx + 1 :].strip()
    return tail.strip()


def _split_table_block(table_block: str, chunk_size: int) -> list[str]:
    """Split a markdown table while repeating the header + separator in every chunk."""
    lines = [ln.strip() for ln in table_block.strip().splitlines() if ln.strip()]
    header_block = f"{lines[0]}\n{lines[1]}"
    data_rows = lines[2:]

    if len(table_block.strip()) <= chunk_size:
        return ["\n".join(lines)]

    chunks: list[str] = []
    current_rows: list[str] = []

    for row in data_rows:
        candidate = "\n".join([header_block, *current_rows, row])
        if len(candidate) <= chunk_size or not current_rows:
            current_rows.append(row)
        else:
            chunks.append("\n".join([header_block, *current_rows]))
            current_rows = [row]

    if current_rows:
        chunks.append("\n".join([header_block, *current_rows]))

    return chunks


def _chunk_prose_paragraphs(
    paragraphs: list[str], chunk_size: int, chunk_overlap: int
) -> list[str]:
    """Pack paragraphs/sentences into chunks with configurable overlap."""
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        units = _split_prose_into_units(para, chunk_size)
        for u_idx, unit in enumerate(units):
            joiner = "\n\n" if (u_idx == 0 and current) else (" " if current else "")
            candidate = f"{current}{joiner}{unit}" if current else unit

            if len(candidate) <= chunk_size:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                    prefix = _overlap_tail(current, chunk_overlap)
                    if prefix and len(f"{prefix} {unit}") <= chunk_size:
                        current = f"{prefix} {unit}"
                    else:
                        current = unit
                else:
                    current = unit

    if current:
        chunks.append(current)
    return chunks


def _chunk_pdf_page_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """Chunk a single PDF page's text, preserving table headers and paragraph/sentence boundaries."""
    raw_blocks = [b.strip() for b in re.split(r"\n{2,}", text.strip()) if b.strip()]
    results: list[str] = []
    prose_buffer: list[str] = []

    def flush_prose() -> None:
        nonlocal prose_buffer
        if prose_buffer:
            results.extend(_chunk_prose_paragraphs(prose_buffer, chunk_size, chunk_overlap))
            prose_buffer = []

    for block in raw_blocks:
        if _is_markdown_table(block):
            # If the table fits with the last prose chunk, keep prose clean and keep table intact
            if len(block) <= chunk_size and prose_buffer:
                combined_prose = "\n\n".join(prose_buffer)
                if len(f"{combined_prose}\n\n{block}") <= chunk_size:
                    prose_buffer.append(block)
                    continue
            flush_prose()
            results.extend(_split_table_block(block, chunk_size))
        else:
            prose_buffer.append(block)

    flush_prose()
    return results


def _split_faq_qa_pairs(text: str) -> list[str]:
    """Split FAQ text into individual Q&A pairs, keeping each Q and A together."""
    stripped = text.strip()
    if _FAQ_MARKER_RE.search(stripped):
        parts = [p.strip() for p in _FAQ_MARKER_RE.split(stripped) if p.strip()]
        if parts:
            return parts

    # Fallback: double-newline separated FAQ blocks
    return [b.strip() for b in re.split(r"\n{2,}", stripped) if b.strip()]


def _chunk_faq_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """Chunk FAQ text while keeping each question and its answer together."""
    pairs = _split_faq_qa_pairs(text)
    chunks: list[str] = []
    current = ""

    for pair in pairs:
        if len(pair) <= chunk_size:
            candidate = f"{current}\n\n{pair}" if current else pair
            if len(candidate) <= chunk_size:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                current = pair
        else:
            # Single Q&A pair exceeds chunk_size: flush current, then split answer while repeating Q
            if current:
                chunks.append(current)
                current = ""

            lines = pair.splitlines()
            q_line = lines[0].strip()
            rest = "\n".join(lines[1:]).strip()
            if not rest:
                chunks.extend(_chunk_prose_paragraphs([pair], chunk_size, chunk_overlap))
            else:
                budget = max(chunk_size - len(q_line) - 1, 100)
                sub_answers = _chunk_prose_paragraphs(
                    [p.strip() for p in re.split(r"\n{2,}", rest) if p.strip()],
                    budget,
                    min(chunk_overlap, budget // 3),
                )
                for sub in sub_answers:
                    chunks.append(f"{q_line}\n{sub}")

    if current:
        chunks.append(current)
    return chunks


def chunk_pages(
    pages: list[ExtractedPage],
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> list[Chunk]:
    """Chunk extracted pages into indexed Chunk objects.

    - Never merges text across PDF pages.
    - Preserves `source_file` and `page` (`None` for FAQ text).
    - Keeps FAQ Q&A pairs together.
    - Keeps table headers with their rows, repeating headers if split.
    """
    size = settings.chunk_size if chunk_size is None else chunk_size
    overlap = settings.chunk_overlap if chunk_overlap is None else chunk_overlap

    if size <= 0:
        raise ValueError("chunk_size must be positive.")
    if overlap < 0 or overlap >= size:
        raise ValueError("chunk_overlap must be >= 0 and less than chunk_size.")

    all_chunks: list[Chunk] = []

    for extracted in pages:
        if extracted.doc_type == "faq":
            texts = _chunk_faq_text(extracted.text, size, overlap)
        else:
            texts = _chunk_pdf_page_text(extracted.text, size, overlap)

        page_tag = f"p{extracted.page}" if extracted.page is not None else "faq"
        file_slug = _slugify(extracted.source_file)

        for idx, chunk_text in enumerate(texts):
            all_chunks.append(
                Chunk(
                    chunk_id=f"{file_slug}_{page_tag}_c{idx}",
                    source_file=extracted.source_file,
                    page=extracted.page,
                    text=chunk_text,
                    doc_type=extracted.doc_type,
                    chunk_index=idx,
                )
            )

    return all_chunks
