from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile

from app.chunker import chunk_pages
from app.config import settings
from app.extract import DocumentExtractionError, extract_faq_text, extract_pdf_bytes
from app.generator import AnswerGenerator, GeminiAnswerGenerator
from app.models import (
    AskRequest,
    AskResponse,
    RetrieveRequest,
    RetrieveResponse,
    UploadResponse,
)
from app.rag import RAGPipeline
from app.vector_store import VectorStore


def create_app(
    vector_store: VectorStore | None = None,
    generator: AnswerGenerator | None = None,
) -> FastAPI:
    app = FastAPI(
        title=f"{settings.institute_name} Admissions Assistant",
        version="0.2.0",
    )
    store = vector_store or VectorStore()
    gen = generator or GeminiAnswerGenerator()
    app.state.vector_store = store
    app.state.rag = RAGPipeline(vector_store=store, generator=gen)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "institute": settings.institute_name}

    @app.get("/api/documents")
    def list_documents(session_id: str | None = Query(default=None)) -> dict[str, list[str]]:
        store: VectorStore = app.state.vector_store
        return store.list_sources(session_id=session_id)

    @app.post("/api/upload", response_model=UploadResponse)
    async def upload_document(
        file: UploadFile = File(...),
        session_id: str | None = Form(default=None),
    ) -> UploadResponse:
        filename = Path(file.filename or "uploaded_file").name
        ext = Path(filename).suffix.lower()
        if ext not in {".pdf", ".txt"}:
            raise HTTPException(
                status_code=400,
                detail="Only text-based PDF (.pdf) and FAQ text (.txt) files are supported.",
            )

        raw_bytes = await file.read()
        max_bytes = settings.max_upload_mb * 1024 * 1024
        if len(raw_bytes) > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds the {settings.max_upload_mb} MB upload limit.",
            )

        try:
            if ext == ".pdf":
                pages = extract_pdf_bytes(raw_bytes, source_file=filename)
                pages_processed: int | None = len(pages)
                doc_type = "pdf"
            else:
                try:
                    decoded = raw_bytes.decode("utf-8")
                except UnicodeDecodeError:
                    decoded = raw_bytes.decode("latin-1")
                pages = extract_faq_text(decoded, source_file=filename)
                pages_processed = None
                doc_type = "faq"
        except DocumentExtractionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        chunks = chunk_pages(pages)
        active_session = (session_id or "").strip() or uuid4().hex
        store: VectorStore = app.state.vector_store
        indexed = store.index_session_chunks(active_session, chunks)

        return UploadResponse(
            source_file=filename,
            doc_type=doc_type,  # type: ignore[arg-type]
            pages_processed=pages_processed,
            chunks_indexed=indexed,
            session_id=active_session,
        )

    @app.post("/api/retrieve", response_model=RetrieveResponse)
    def retrieve_passages(payload: RetrieveRequest) -> RetrieveResponse:
        question = payload.question.strip()
        if not question:
            raise HTTPException(status_code=400, detail="Question cannot be empty.")
        if len(question) > settings.max_question_chars:
            raise HTTPException(
                status_code=400,
                detail=f"Question exceeds the {settings.max_question_chars}-character limit.",
            )

        store: VectorStore = app.state.vector_store
        passages = store.retrieve(
            question=question,
            session_id=payload.session_id,
            top_k=payload.top_k,
        )
        return RetrieveResponse(question=question, passages=passages)

    @app.post("/api/ask", response_model=AskResponse)
    def ask_question(payload: AskRequest) -> AskResponse:
        question = payload.question.strip()
        if not question:
            raise HTTPException(status_code=400, detail="Question cannot be empty.")
        if len(question) > settings.max_question_chars:
            raise HTTPException(
                status_code=400,
                detail=f"Question exceeds the {settings.max_question_chars}-character limit.",
            )

        rag: RAGPipeline = app.state.rag
        try:
            return rag.answer_question(
                question=question,
                session_id=payload.session_id,
                top_k=payload.top_k,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    return app


app = create_app()
