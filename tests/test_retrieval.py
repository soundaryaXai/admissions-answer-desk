from app.models import Chunk, RetrievedChunk
from app.retrieval import HybridRetriever, bm25_search, reciprocal_rank_fusion
from app.vector_store import VectorStore
from tests.test_vector_store import SimpleHashEmbedder


class KeywordBoostReranker:
    """Deterministic test reranker that scores by exact substring overlap with '10 months'."""

    def rerank(
        self, question: str, candidates: list[RetrievedChunk], top_k: int
    ) -> list[RetrievedChunk]:
        q_words = set(question.lower().split())
        scored = []
        for c in candidates:
            overlap = sum(1 for w in q_words if w in c.text.lower())
            bonus = 10.0 if "10 months" in c.text.lower() else 0.0
            scored.append(c.model_copy(update={"score": round(overlap + bonus, 4)}))
        scored.sort(key=lambda p: p.score, reverse=True)
        return scored[:top_k]


def _make_corpus_store() -> VectorStore:
    store = VectorStore(embedder=SimpleHashEmbedder(), ephemeral_shared=True)
    store.index_shared_chunks(
        [
            Chunk(
                chunk_id="course_p1_c1",
                source_file="course_and_batch_list.pdf",
                page=1,
                text="| Course Name | Duration |\n| --- | --- |\n| NEET Repeaters | 10 Months |",
                doc_type="pdf",
                chunk_index=1,
            ),
            Chunk(
                chunk_id="course_p2_c1",
                source_file="course_and_batch_list.pdf",
                page=2,
                text="Morning Full-Time batch runs Mon to Fri 8:30 AM - 1:30 PM for NEET Repeaters.",
                doc_type="pdf",
                chunk_index=1,
            ),
            Chunk(
                chunk_id="fee_p1_c1",
                source_file="fee_brochure.pdf",
                page=1,
                text="JEE Pinnacle annual tuition fee is INR 1,45,000.",
                doc_type="pdf",
                chunk_index=1,
            ),
        ]
    )
    return store


def test_bm25_search_ranks_exact_keyword_match_first():
    store = _make_corpus_store()
    corpus = store.get_all_passages()
    hits = bm25_search("NEET Repeaters duration", corpus, top_k=2)
    assert len(hits) >= 1
    assert hits[0].chunk_id == "course_p1_c1"


def test_reciprocal_rank_fusion_combines_ranked_lists():
    a = RetrievedChunk(
        chunk_id="c1", source_file="a.pdf", page=1, text="doc 1", score=0.9, doc_type="pdf"
    )
    b = RetrievedChunk(
        chunk_id="c2", source_file="a.pdf", page=2, text="doc 2", score=0.8, doc_type="pdf"
    )
    fused = reciprocal_rank_fusion([[a, b], [b, a]], rrf_k=60, top_k=2)
    assert len(fused) == 2
    assert abs(fused[0].score - fused[1].score) < 1e-6


def test_hybrid_and_rerank_modes_with_session_isolation():
    store = _make_corpus_store()
    store.index_session_chunks(
        "sess-a",
        [
            Chunk(
                chunk_id="priv_p1_c0",
                source_file="private_note.pdf",
                page=1,
                text="Exclusive astronomy camp fee is INR 9,999.",
                doc_type="pdf",
                chunk_index=0,
            )
        ],
    )

    hybrid = HybridRetriever(vector_store=store, mode="hybrid")
    hits_a = hybrid.retrieve("astronomy camp fee", session_id="sess-a", top_k=3)
    assert any(h.chunk_id == "priv_p1_c0" for h in hits_a)

    # Visitor B must NOT see Visitor A's chunk via BM25 or vector search
    hits_b = hybrid.retrieve("astronomy camp fee", session_id="sess-b", top_k=3)
    assert all(h.chunk_id != "priv_p1_c0" for h in hits_b)

    reranked = HybridRetriever(
        vector_store=store, mode="hybrid_rerank", reranker=KeywordBoostReranker()
    )
    top = reranked.retrieve("How long is NEET Repeaters?", top_k=2)
    assert top[0].chunk_id == "course_p1_c1"
