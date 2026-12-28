from fastapi.testclient import TestClient

from app.main import create_app
from app.models import GeneratedAnswer, RetrievedChunk
from app.vector_store import VectorStore
from tests.test_vector_store import SimpleHashEmbedder


class RefusalStubGenerator:
    def generate(self, question: str, passages: list[RetrievedChunk]) -> GeneratedAnswer:
        return GeneratedAnswer(supported=False, answer="", citations=[])


def test_static_ui_and_meta_endpoints():
    store = VectorStore(embedder=SimpleHashEmbedder(), ephemeral_shared=True)
    app = create_app(
        vector_store=store,
        generator=RefusalStubGenerator(),
        preload_demo=False,
        retrieval_mode="vector",
    )
    client = TestClient(app)

    home = client.get("/")
    assert home.status_code == 200
    assert "Ask us about admissions" in home.text
    assert "Looking through the brochure" in home.text
    assert "automated assistant" in home.text.lower()

    css = client.get("/static/styles.css")
    assert css.status_code == 200
    assert "#1F5C4A" in css.text
    assert "#FEF08A" in css.text
    assert "gradient(" not in css.text.lower()

    meta = client.get("/api/meta")
    assert meta.status_code == 200
    body = meta.json()
    assert body["institute_name"] == "VidyaPath Academy"
    assert len(body["sample_questions"]) >= 5
    assert "api_key" not in meta.text.lower()


def test_rate_limit_blocks_excess_ask_requests():
    store = VectorStore(embedder=SimpleHashEmbedder(), ephemeral_shared=True)
    app = create_app(
        vector_store=store,
        generator=RefusalStubGenerator(),
        preload_demo=False,
        rate_limit_per_minute=2,
        retrieval_mode="vector",
    )
    client = TestClient(app)

    r1 = client.post("/api/ask", json={"question": "First question?"})
    r2 = client.post("/api/ask", json={"question": "Second question?"})
    r3 = client.post("/api/ask", json={"question": "Third question?"})

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 429
    assert "Retry-After" in r3.headers


def test_upload_rejects_oversized_file():
    store = VectorStore(embedder=SimpleHashEmbedder(), ephemeral_shared=True)
    app = create_app(
        vector_store=store,
        generator=RefusalStubGenerator(),
        preload_demo=False,
        retrieval_mode="vector",
    )
    client = TestClient(app)

    oversized = b"a" * (5 * 1024 * 1024 + 10)
    res = client.post(
        "/api/upload",
        files={"file": ("huge.txt", oversized, "text/plain")},
    )
    assert res.status_code == 413


def test_preload_demo_loads_all_five_documents_on_startup():
    store = VectorStore(embedder=SimpleHashEmbedder(), ephemeral_shared=True)
    app = create_app(
        vector_store=store,
        generator=RefusalStubGenerator(),
        preload_demo=True,
        retrieval_mode="vector",
    )

    with TestClient(app) as client:
        docs = client.get("/api/documents").json()
        assert docs["shared"] == [
            "admission_rules.pdf",
            "course_and_batch_list.pdf",
            "faq.txt",
            "fee_brochure.pdf",
            "refund_policy.pdf",
        ]
        assert docs["session"] == []
