from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.chunker import chunk_pages
from app.config import settings
from app.extract import DocumentExtractionError, extract_faq_text, extract_pdf_bytes
from app.generator import AnswerGenerator, GeminiAnswerGenerator
from app.ingest import ingest_demo_documents
from app.models import (
    AskRequest,
    AskResponse,
    RetrieveRequest,
    RetrieveResponse,
    UploadResponse,
)
from app.rag import RAGPipeline
from app.rate_limit import SlidingWindowRateLimiter
from app.retrieval import HybridRetriever, RetrievalMode
from app.vector_store import VectorStore

STATIC_DIR = settings.base_dir / "static"

SAMPLE_QUESTIONS = [
    "What is the annual tuition fee for JEE Pinnacle?",
    "How does the three-instalment fee plan work?",
    "What are the timings for the Weekday Evening batch?",
    "How much tuition fee is refunded if a student withdraws within 15 days?",
    "Does VidyaPath Academy have hostel or bus facilities?",
    "Do you offer coaching for CUET or SAT exams?",
]


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def create_app(
    vector_store: VectorStore | None = None,
    generator: AnswerGenerator | None = None,
    preload_demo: bool = False,
    rate_limit_per_minute: int | None = None,
    retrieval_mode: RetrievalMode | None = None,
) -> FastAPI:
    store = vector_store or VectorStore()
    retriever = HybridRetriever(vector_store=store, mode=retrieval_mode)
    gen = generator or GeminiAnswerGenerator()
    limiter = SlidingWindowRateLimiter(
        max_requests=(
            settings.rate_limit_per_minute
            if rate_limit_per_minute is None
            else rate_limit_per_minute
        ),
        window_seconds=60,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if preload_demo:
            sources = store.list_sources()
            if not sources["shared"]:
                ingest_demo_documents(store)
        yield

    app = FastAPI(
        title=f"{settings.institute_name} Admissions Assistant",
        version="0.5.0",
        lifespan=lifespan,
    )
    app.state.vector_store = store
    app.state.retriever = retriever
    app.state.rag = RAGPipeline(vector_store=store, generator=gen, retriever=retriever)
    app.state.rate_limiter = limiter

    def _enforce_rate_limit(request: Request) -> None:
        allowed, retry_after = app.state.rate_limiter.allow(_client_ip(request))
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail=f"Too many requests. Please wait {retry_after} seconds and try again.",
                headers={"Retry-After": str(retry_after)},
            )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "institute": settings.institute_name}

    @app.get("/api/meta")
    def public_meta() -> dict:
        return {
            "institute_name": settings.institute_name,
            "contact": {
                "institute_name": settings.institute_name,
                "phone": settings.institute_phone,
                "hours": settings.institute_hours,
            },
            "limits": {
                "max_question_chars": settings.max_question_chars,
                "max_upload_mb": settings.max_upload_mb,
            },
            "sample_questions": SAMPLE_QUESTIONS,
        }

    @app.get("/api/documents")
    def list_documents(session_id: str | None = Query(default=None)) -> dict[str, list[str]]:
        return app.state.vector_store.list_sources(session_id=session_id)

    @app.post("/api/upload", response_model=UploadResponse)
    async def upload_document(
        request: Request,
        file: UploadFile = File(...),
        session_id: str | None = Form(default=None),
    ) -> UploadResponse:
        _enforce_rate_limit(request)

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
        indexed = app.state.vector_store.index_session_chunks(active_session, chunks)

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

        passages = app.state.retriever.retrieve(
            question=question,
            session_id=payload.session_id,
            top_k=payload.top_k,
        )
        return RetrieveResponse(question=question, passages=passages)

    @app.post("/api/ask", response_model=AskResponse)
    def ask_question(request: Request, payload: AskRequest) -> AskResponse:
        _enforce_rate_limit(request)

        question = payload.question.strip()
        if not question:
            raise HTTPException(status_code=400, detail="Question cannot be empty.")
        if len(question) > settings.max_question_chars:
            raise HTTPException(
                status_code=400,
                detail=f"Question exceeds the {settings.max_question_chars}-character limit.",
            )

        try:
            return app.state.rag.answer_question(
                question=question,
                session_id=payload.session_id,
                top_k=payload.top_k,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def serve_index():
        index_path = STATIC_DIR / "index.html"
        if not index_path.exists():
            raise HTTPException(status_code=404, detail="Web interface not built yet.")
        return FileResponse(str(index_path))

    return app


app = create_app(preload_demo=True)
