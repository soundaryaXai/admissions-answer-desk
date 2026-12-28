from typing import Literal
from pydantic import BaseModel, Field


class ExtractedPage(BaseModel):
    """A single extracted PDF page or an entire FAQ text document."""

    source_file: str
    page: int | None = None  # 1-indexed for PDFs, None for FAQ text
    text: str
    doc_type: Literal["pdf", "faq"]


class Chunk(BaseModel):
    """A text chunk ready for indexing and retrieval."""

    chunk_id: str
    source_file: str
    page: int | None = None
    text: str
    doc_type: Literal["pdf", "faq"]
    chunk_index: int


class RetrievedChunk(BaseModel):
    """A retrieved passage with similarity score and provenance."""

    chunk_id: str
    source_file: str
    page: int | None = None
    text: str
    score: float
    doc_type: Literal["pdf", "faq"]
    scope: Literal["shared", "session"] = "shared"


class UploadResponse(BaseModel):
    source_file: str
    doc_type: Literal["pdf", "faq"]
    pages_processed: int | None = None
    chunks_indexed: int
    session_id: str


class RetrieveRequest(BaseModel):
    question: str = Field(..., min_length=1)
    session_id: str | None = None
    top_k: int = Field(default=5, ge=1, le=20)


class RetrieveResponse(BaseModel):
    question: str
    passages: list[RetrievedChunk]


class ContactInfo(BaseModel):
    institute_name: str
    phone: str
    hours: str


class RawCitation(BaseModel):
    """Citation reference emitted by the LLM before programmatic verification."""

    index: int = Field(..., ge=1)
    chunk_id: str
    quote: str


class GeneratedAnswer(BaseModel):
    """Structured output returned by the grounded answer generator."""

    supported: bool
    answer: str
    citations: list[RawCitation] = Field(default_factory=list)


class Citation(BaseModel):
    """Verified citation returned to the frontend for footnote and side-panel display."""

    index: int = Field(..., ge=1)
    chunk_id: str
    label: str  # e.g. "Fee brochure, page 3" or "FAQ"
    source_file: str
    page: int | None = None
    passage: str
    quote: str


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)
    session_id: str | None = None
    top_k: int = Field(default=5, ge=1, le=20)


class AskResponse(BaseModel):
    question: str
    answered: bool
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    contact: ContactInfo | None = None
    refusal_reason: str | None = None
    latency_ms: int = 0


class FeedbackRequest(BaseModel):
    """Anonymous wrong-answer report containing no personal details."""

    question: str = Field(..., min_length=1, max_length=500)
    answer: str = Field(..., min_length=1, max_length=4000)
    answered: bool = True
    citation_labels: list[str] = Field(default_factory=list, max_length=20)


class FeedbackResponse(BaseModel):
    saved: bool
    message: str
