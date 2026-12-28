from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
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
    FeedbackRequest,
    FeedbackResponse,
    RetrieveRequest,
    RetrieveResponse,
    UploadResponse,
)
from app.rag import RAGPipeline
from app.rate_limit import SlidingWindowRateLimiter
from app.retrieval import HybridRetriever, RetrievalMode
from app.vector_store import VectorStore

STATIC_DIR = settings.base_dir / "static"

SAMPLE_QUESTION_GROUPS: list[dict[str, object]] = [
    {
        "group": "Fees",
        "expect_answered": True,
        "questions": [
            "What is the annual tuition fee for JEE Pinnacle?",
            "How is the three-instalment fee plan split and when are instalments due?",
        ],
    },
    {
        "group": "Batches",
        "expect_answered": True,
        "questions": [
            "What are the days and timings for the Weekday Evening batch?",
            "How long is the NEET Repeaters programme?",
        ],
    },
    {
        "group": "Scholarships",
        "expect_answered": True,
        "questions": [
            "What tuition waiver does a student in the top 5% of the MST receive?",
            "Can we combine the sibling discount with an MST scholarship?",
        ],
    },
    {
        "group": "Policies",
        "expect_answered": True,
        "questions": [
            "How much tuition fee is refunded if a student withdraws 10 days after the batch starts?",
            "Does the institute have hostel or bus facilities?",
        ],
    },
    {
        "group": "Not in our documents (see how it responds)",
        "expect_answered": False,
        "questions": [
            "Do you offer coaching for CUET or SAT exams?",
            "Is there a canteen or lunch meal plan available at the campus?",
        ],
    },
]

SAMPLE_QUESTIONS: list[str] = [
    q for grp in SAMPLE_QUESTION_GROUPS for q in grp["questions"]  # type: ignore[union-attr]
]

# Strictly tested, answerable questions from data/eval/test_questions.csv (Q01-Q35)
TESTED_FOLLOWUP_QUESTIONS: dict[str, list[str]] = {
    "fees": [
        "What is the annual tuition fee for JEE Pinnacle?",
        "How much is the annual tuition for the 1-year JEE Sprint course?",
        "How much discount do we get if we pay the full year fee upfront?",
        "How is the three-instalment fee plan split and when are instalments due?",
        "What tuition waiver does a student in the top 5% of the MST receive?",
        "Can we combine the sibling discount with an MST scholarship?",
    ],
    "batches": [
        "What is the maximum number of students allowed in one classroom batch?",
        "How long is the NEET Repeaters programme?",
        "What are the days and timings for the Weekday Evening batch?",
        "Which courses can join the Morning Full-Time batch and what are its hours?",
        "Can my daughter shift from the weekday batch to the weekend batch later in the year?",
    ],
    "admissions": [
        "What Class 10 percentage is needed for JEE Pinnacle without taking the scholarship test?",
        "When do classes start for the 2026-27 academic session?",
        "What is the last date for late admission and is there an extra fee?",
        "What documents must be brought at the time of admission?",
        "What attendance percentage is required to renew an MST scholarship in Year 2?",
    ],
    "refunds": [
        "How much tuition fee is refunded if a student withdraws 10 days after the batch starts?",
        "Is the registration fee refundable if we withdraw before classes start?",
        "Can we get a refund on study material if we withdraw on Day 20?",
        "How long does it take to receive an approved refund and how is it paid?",
        "Is there any refund exception for serious hospitalization after Day 30?",
    ],
    "general": [
        "Can a student try a few classes for free before enrolling?",
        "Does the institute have hostel or bus facilities?",
        "What are the doubt counter timings?",
        "Can a student switch from JEE Pinnacle to NEET Sankalp after joining?",
    ],
}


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
    feedback_file: Path | None = None,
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
    resolved_feedback_file = feedback_file or (
        settings.data_dir / "feedback" / "reported_answers.jsonl"
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if preload_demo:
            sources = store.list_sources()
            if not sources["shared"]:
                ingest_demo_documents(store)
        yield

    app = FastAPI(
        title="Admissions Desk",
        version="0.6.0",
        lifespan=lifespan,
    )
    app.state.vector_store = store
    app.state.retriever = retriever
    app.state.rag = RAGPipeline(vector_store=store, generator=gen, retriever=retriever)
    app.state.rate_limiter = limiter
    app.state.feedback_file = resolved_feedback_file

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
            "sample_question_groups": SAMPLE_QUESTION_GROUPS,
            "followup_questions": TESTED_FOLLOWUP_QUESTIONS,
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

    @app.post("/api/feedback", response_model=FeedbackResponse)
    def report_wrong_answer(request: Request, payload: FeedbackRequest) -> FeedbackResponse:
        """Save an anonymous wrong-answer report with zero personal details."""
        _enforce_rate_limit(request)

        record = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "question": payload.question.strip(),
            "answer": payload.answer.strip(),
            "answered": payload.answered,
            "citation_labels": [lbl.strip() for lbl in payload.citation_labels if lbl.strip()],
        }
        fb_path: Path = app.state.feedback_file
        fb_path.parent.mkdir(parents=True, exist_ok=True)
        with fb_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

        return FeedbackResponse(
            saved=True,
            message="Reported. Saved without personal details.",
        )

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
