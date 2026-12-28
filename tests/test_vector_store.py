import math
import re

from app.models import Chunk
from app.vector_store import VectorStore


class SimpleHashEmbedder:
    """Deterministic lightweight embedder for fast, offline unit tests."""

    DIM = 64

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.DIM
            tokens = re.findall(r"[a-z0-9]+", text.lower())
            for tok in tokens:
                idx = hash(tok) % self.DIM
                vec[idx] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors


def _make_store() -> VectorStore:
    return VectorStore(embedder=SimpleHashEmbedder(), ephemeral_shared=True)


def test_shared_indexing_and_retrieval_preserves_metadata():
    store = _make_store()
    chunks = [
        Chunk(
            chunk_id="fees_p2_c0",
            source_file="fee_brochure.pdf",
            page=2,
            text="JEE Pinnacle 2-Year annual tuition fee is INR 1,45,000 payable in three instalments.",
            doc_type="pdf",
            chunk_index=0,
        ),
        Chunk(
            chunk_id="faq_c0",
            source_file="faq.txt",
            page=None,
            text="Q: What are the library hours?\nA: The library is open 8 AM to 8 PM Monday to Saturday.",
            doc_type="faq",
            chunk_index=0,
        ),
    ]
    assert store.index_shared_chunks(chunks) == 2

    results = store.retrieve("What is the JEE Pinnacle tuition fee?", top_k=2)
    assert len(results) == 2
    assert results[0].source_file == "fee_brochure.pdf"
    assert results[0].page == 2
    assert results[0].scope == "shared"

    faq_results = store.retrieve("library hours open", top_k=1)
    assert faq_results[0].source_file == "faq.txt"
    assert faq_results[0].page is None
    assert faq_results[0].doc_type == "faq"


def test_session_uploads_stay_isolated_from_other_visitors():
    store = _make_store()
    store.index_shared_chunks(
        [
            Chunk(
                chunk_id="shared_p1_c0",
                source_file="admission_rules.pdf",
                page=1,
                text="Minimum 75% in Class 10 science and math is required for JEE Pinnacle.",
                doc_type="pdf",
                chunk_index=0,
            )
        ]
    )

    store.index_session_chunks(
        "visitor-alpha",
        [
            Chunk(
                chunk_id="custom_p1_c0",
                source_file="private_scholarship_note.pdf",
                page=1,
                text="Special robotics olympiad grant gives 40% discount for visitor alpha.",
                doc_type="pdf",
                chunk_index=0,
            )
        ],
    )

    # Visitor alpha sees their own uploaded doc
    alpha_hits = store.retrieve("robotics olympiad grant discount", session_id="visitor-alpha", top_k=3)
    assert any(h.source_file == "private_scholarship_note.pdf" and h.scope == "session" for h in alpha_hits)

    # Visitor beta does NOT see visitor alpha's doc
    beta_hits = store.retrieve("robotics olympiad grant discount", session_id="visitor-beta", top_k=3)
    assert all(h.source_file != "private_scholarship_note.pdf" for h in beta_hits)

    # Anonymous visitor does NOT see visitor alpha's doc
    anon_hits = store.retrieve("robotics olympiad grant discount", session_id=None, top_k=3)
    assert all(h.source_file != "private_scholarship_note.pdf" for h in anon_hits)

    # list_sources confirms clean separation
    assert store.list_sources("visitor-alpha") == {
        "shared": ["admission_rules.pdf"],
        "session": ["private_scholarship_note.pdf"],
    }
    assert store.list_sources("visitor-beta") == {
        "shared": ["admission_rules.pdf"],
        "session": [],
    }
