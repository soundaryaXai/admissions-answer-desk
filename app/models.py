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
