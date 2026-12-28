import re
import pymupdf

from app.models import ExtractedPage

MIN_NON_WHITESPACE_CHARS_PER_PAGE = 30


class DocumentExtractionError(ValueError):
    """Base error raised when a document cannot be extracted."""


class UnreadablePDFError(DocumentExtractionError):
    """Raised when one or more PDF pages have too little extractable text."""

    def __init__(self, source_file: str, unreadable_pages: list[int]):
        self.source_file = source_file
        self.unreadable_pages = unreadable_pages
        pages_str = ", ".join(str(p) for p in unreadable_pages)
        super().__init__(
            f"Scanned or image-only PDFs are not supported. "
            f"Unreadable page(s) in '{source_file}' "
            f"(fewer than {MIN_NON_WHITESPACE_CHARS_PER_PAGE} non-whitespace characters): {pages_str}."
        )


def _clean_cell(cell: str | None) -> str:
    if not cell:
        return ""
    return re.sub(r"\s+", " ", cell).strip()


def _format_table_as_markdown(rows: list[list[str | None]]) -> str:
    """Convert extracted PDF table rows into a clean pipe-delimited markdown table."""
    cleaned_rows = [[_clean_cell(c) for c in row] for row in rows]
    # Drop completely empty rows
    cleaned_rows = [r for r in cleaned_rows if any(cell for cell in r)]
    if not cleaned_rows:
        return ""

    col_count = max(len(r) for r in cleaned_rows)
    padded = [r + [""] * (col_count - len(r)) for r in cleaned_rows]

    header = "| " + " | ".join(padded[0]) + " |"
    separator = "| " + " | ".join(["---"] * col_count) + " |"
    body_lines = ["| " + " | ".join(row) + " |" for row in padded[1:]]
    return "\n".join([header, separator, *body_lines])


def _rect_overlaps_any(block_rect: pymupdf.Rect, table_rects: list[pymupdf.Rect]) -> bool:
    """Return True if a text block sits substantially inside any detected table bbox."""
    block_area = block_rect.get_area()
    if block_area <= 0:
        return False
    for trect in table_rects:
        inter = block_rect & trect
        if not inter.is_empty and (inter.get_area() / block_area) >= 0.5:
            return True
    return False


def _extract_page_text_with_tables(page: pymupdf.Page) -> str:
    """Extract page text in reading order, formatting detected tables as markdown."""
    table_items: list[tuple[float, float, str]] = []
    table_rects: list[pymupdf.Rect] = []

    try:
        finder = page.find_tables()
        tables = finder.tables if finder else []
    except Exception:
        tables = []

    for tbl in tables:
        rows = tbl.extract()
        md_table = _format_table_as_markdown(rows)
        if md_table:
            rect = pymupdf.Rect(tbl.bbox)
            table_rects.append(rect)
            table_items.append((rect.y0, rect.x0, md_table))

    if not table_items:
        raw_text = page.get_text("text") or ""
        return re.sub(r"\n{3,}", "\n\n", raw_text.replace("\r\n", "\n")).strip()

    # Collect non-table text blocks and interleave with tables by vertical position
    items: list[tuple[float, float, str]] = list(table_items)
    for block in page.get_text("blocks"):
        # block tuple: (x0, y0, x1, y1, text, block_no, block_type)
        x0, y0, x1, y1, text, _, block_type = block
        if block_type != 0:
            continue
        cleaned = re.sub(r"\n{3,}", "\n\n", text.replace("\r\n", "\n")).strip()
        if not cleaned:
            continue
        if _rect_overlaps_any(pymupdf.Rect(x0, y0, x1, y1), table_rects):
            continue
        items.append((y0, x0, cleaned))

    items.sort(key=lambda it: (round(it[0], 1), round(it[1], 1)))
    return "\n\n".join(content for _, _, content in items).strip()


def count_non_whitespace(text: str) -> int:
    return len(re.sub(r"\s+", "", text))


def extract_pdf_bytes(
    pdf_bytes: bytes,
    source_file: str,
    min_non_whitespace_chars: int = MIN_NON_WHITESPACE_CHARS_PER_PAGE,
) -> list[ExtractedPage]:
    """Extract text per page from a text-based PDF.

    Rejects the entire file if any page has fewer than `min_non_whitespace_chars`
    non-whitespace characters, listing all unreadable 1-indexed page numbers.
    """
    if not pdf_bytes:
        raise DocumentExtractionError(f"PDF file '{source_file}' is empty.")

    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise DocumentExtractionError(f"Could not read PDF '{source_file}': {exc}") from exc

    try:
        if doc.page_count == 0:
            raise DocumentExtractionError(f"PDF file '{source_file}' contains no pages.")

        pages: list[ExtractedPage] = []
        unreadable_pages: list[int] = []

        for idx in range(doc.page_count):
            page_num = idx + 1
            text = _extract_page_text_with_tables(doc.load_page(idx))
            if count_non_whitespace(text) < min_non_whitespace_chars:
                unreadable_pages.append(page_num)
            else:
                pages.append(
                    ExtractedPage(
                        source_file=source_file,
                        page=page_num,
                        text=text,
                        doc_type="pdf",
                    )
                )

        if unreadable_pages:
            raise UnreadablePDFError(source_file, unreadable_pages)

        return pages
    finally:
        doc.close()


def extract_faq_text(text: str, source_file: str) -> list[ExtractedPage]:
    """Extract plain FAQ text with page=None."""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if count_non_whitespace(cleaned) == 0:
        raise DocumentExtractionError(f"FAQ file '{source_file}' is empty.")

    return [
        ExtractedPage(
            source_file=source_file,
            page=None,
            text=cleaned,
            doc_type="faq",
        )
    ]
