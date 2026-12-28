import logging
import time

from app.config import settings
from app.generator import AnswerGenerator, GeminiAnswerGenerator
from app.models import AskResponse
from app.retrieval import HybridRetriever
from app.vector_store import VectorStore
from app.verifier import REFUSAL_MESSAGE, get_contact_info, verify_generated_answer

logger = logging.getLogger("admissions_assistant.rag")


class RAGPipeline:
    """Retrieve -> Generate -> Verify citations -> Refuse cleanly on missing support."""

    def __init__(
        self,
        vector_store: VectorStore,
        generator: AnswerGenerator | None = None,
        retriever: HybridRetriever | None = None,
    ):
        self.vector_store = vector_store
        self.retriever: HybridRetriever = retriever or HybridRetriever(vector_store=vector_store)
        self.generator: AnswerGenerator = generator or GeminiAnswerGenerator()

    def _refuse(self, question: str, reason: str, start_time: float) -> AskResponse:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        return AskResponse(
            question=question,
            answered=False,
            answer=REFUSAL_MESSAGE,
            citations=[],
            contact=get_contact_info(),
            refusal_reason=reason,
            latency_ms=latency_ms,
        )

    def answer_question(
        self,
        question: str,
        session_id: str | None = None,
        top_k: int | None = None,
    ) -> AskResponse:
        start_time = time.perf_counter()
        k = top_k or settings.top_k

        passages = self.retriever.retrieve(
            question=question,
            session_id=session_id,
            top_k=k,
        )

        # Log retrieval scores for observability and baseline/hybrid comparisons
        score_summary = [
            {
                "chunk_id": p.chunk_id,
                "source_file": p.source_file,
                "page": p.page,
                "score": p.score,
                "scope": p.scope,
            }
            for p in passages
        ]
        logger.info("Retrieval for %r returned %d passage(s): %s", question, len(passages), score_summary)

        # Skip LLM only if nothing is retrieved (no hard cosine cutoff)
        if not passages:
            return self._refuse(question, reason="no_passages_retrieved", start_time=start_time)

        generated = self.generator.generate(question=question, passages=passages)
        ok, verified_citations, failure_reason = verify_generated_answer(generated, passages)

        if not ok:
            logger.info(
                "Refusing answer for %r after verification (%s).",
                question,
                failure_reason,
            )
            return self._refuse(
                question,
                reason=failure_reason or "verification_failed",
                start_time=start_time,
            )

        latency_ms = int((time.perf_counter() - start_time) * 1000)
        return AskResponse(
            question=question,
            answered=True,
            answer=generated.answer.strip(),
            citations=verified_citations,
            contact=None,
            refusal_reason=None,
            latency_ms=latency_ms,
        )
