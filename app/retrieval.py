import re
from typing import Literal, Protocol

from rank_bm25 import BM25Okapi

from app.config import settings
from app.models import RetrievedChunk
from app.vector_store import VectorStore

RetrievalMode = Literal["vector", "hybrid", "hybrid_rerank"]
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def bm25_search(
    question: str,
    corpus: list[RetrievedChunk],
    top_k: int,
) -> list[RetrievedChunk]:
    """Rank corpus chunks with BM25Okapi keyword search."""
    if not corpus:
        return []
    query_tokens = tokenize(question)
    if not query_tokens:
        return []

    tokenized_docs = [tokenize(p.text) for p in corpus]
    bm25 = BM25Okapi(tokenized_docs)
    scores = bm25.get_scores(query_tokens)

    scored: list[RetrievedChunk] = []
    for passage, score in zip(corpus, scores):
        if score > 0:
            scored.append(passage.model_copy(update={"score": round(float(score), 4)}))

    scored.sort(key=lambda p: p.score, reverse=True)
    return scored[:top_k]


def reciprocal_rank_fusion(
    ranked_lists: list[list[RetrievedChunk]],
    rrf_k: int = 60,
    top_k: int = 12,
) -> list[RetrievedChunk]:
    """Fuse multiple ranked lists with Reciprocal Rank Fusion (RRF)."""
    scores_by_id: dict[str, float] = {}
    passage_by_id: dict[str, RetrievedChunk] = {}

    for ranked in ranked_lists:
        for rank_idx, item in enumerate(ranked, start=1):
            scores_by_id[item.chunk_id] = scores_by_id.get(item.chunk_id, 0.0) + (
                1.0 / (rrf_k + rank_idx)
            )
            if item.chunk_id not in passage_by_id:
                passage_by_id[item.chunk_id] = item

    fused = [
        passage_by_id[cid].model_copy(update={"score": round(score, 6)})
        for cid, score in scores_by_id.items()
    ]
    fused.sort(key=lambda p: p.score, reverse=True)
    return fused[:top_k]


class Reranker(Protocol):
    def rerank(
        self, question: str, candidates: list[RetrievedChunk], top_k: int
    ) -> list[RetrievedChunk]: ...


class CrossEncoderReranker:
    """Lazy-loaded local CrossEncoder reranker (default: cross-encoder/ms-marco-MiniLM-L-6-v2)."""

    def __init__(self, model_name: str | None = None):
        self.model_name = model_name or settings.reranker_model
        self._model = None

    def _load(self):
        if self._model is None:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self.model_name)
        return self._model

    def rerank(
        self, question: str, candidates: list[RetrievedChunk], top_k: int
    ) -> list[RetrievedChunk]:
        if not candidates:
            return []
        model = self._load()
        pairs = [(question, c.text) for c in candidates]
        raw_scores = model.predict(pairs)
        reranked = [
            cand.model_copy(update={"score": round(float(score), 4)})
            for cand, score in zip(candidates, raw_scores)
        ]
        reranked.sort(key=lambda p: p.score, reverse=True)
        return reranked[:top_k]


class HybridRetriever:
    """Configurable retriever supporting vector-only, hybrid (vector+BM25 RRF), and hybrid+rerank."""

    def __init__(
        self,
        vector_store: VectorStore,
        mode: RetrievalMode | None = None,
        reranker: Reranker | None = None,
        rrf_k: int | None = None,
        rerank_candidates: int | None = None,
    ):
        self.vector_store = vector_store
        self.mode: RetrievalMode = mode or settings.retrieval_mode  # type: ignore[assignment]
        self.reranker: Reranker = reranker or CrossEncoderReranker()
        self.rrf_k = settings.rrf_k if rrf_k is None else rrf_k
        self.rerank_candidates = (
            settings.rerank_candidates if rerank_candidates is None else rerank_candidates
        )

    def retrieve(
        self,
        question: str,
        session_id: str | None = None,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        k = top_k or settings.top_k

        if self.mode == "vector":
            return self.vector_store.retrieve(question=question, session_id=session_id, top_k=k)

        candidate_k = max(k * 2, self.rerank_candidates)
        vector_hits = self.vector_store.retrieve(
            question=question, session_id=session_id, top_k=candidate_k
        )
        corpus = self.vector_store.get_all_passages(session_id=session_id)
        bm25_hits = bm25_search(question=question, corpus=corpus, top_k=candidate_k)

        fused = reciprocal_rank_fusion(
            [vector_hits, bm25_hits],
            rrf_k=self.rrf_k,
            top_k=candidate_k if self.mode == "hybrid_rerank" else k,
        )

        if self.mode == "hybrid":
            return fused[:k]

        return self.reranker.rerank(question=question, candidates=fused, top_k=k)
