import csv
import json
from pathlib import Path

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
    assert "with the source shown" in home.text
    assert "exact page citations" not in home.text
    assert "Example answer" in home.text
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
    assert body["institute_name"] == "Admissions Desk"
    assert len(body["sample_questions"]) == 10
    group_names = [g["group"] for g in body["sample_question_groups"]]
    assert group_names == [
        "Fees",
        "Batches",
        "Scholarships",
        "Policies",
        "Not in our documents (see how it responds)",
    ]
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


def test_followup_chips_only_use_tested_answerable_questions():
    csv_path = Path(__file__).resolve().parent.parent / "data" / "eval" / "test_questions.csv"
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        answerable_questions = {
            row["question"].strip()
            for row in csv.DictReader(f)
            if row["answerable"].strip().lower() == "true"
        }

    store = VectorStore(embedder=SimpleHashEmbedder(), ephemeral_shared=True)
    app = create_app(
        vector_store=store,
        generator=RefusalStubGenerator(),
        preload_demo=False,
        retrieval_mode="vector",
    )
    client = TestClient(app)

    meta = client.get("/api/meta").json()
    followups = meta["followup_questions"]
    assert followups
    for topic, questions in followups.items():
        assert questions, f"Empty followup topic: {topic}"
        for q in questions:
            assert q in answerable_questions, f"Follow-up not in tested answerable set: {q}"


def test_feedback_endpoint_saves_without_personal_details(tmp_path):
    fb_file = tmp_path / "reported.jsonl"
    store = VectorStore(embedder=SimpleHashEmbedder(), ephemeral_shared=True)
    app = create_app(
        vector_store=store,
        generator=RefusalStubGenerator(),
        preload_demo=False,
        retrieval_mode="vector",
        feedback_file=fb_file,
    )
    client = TestClient(app)

    res = client.post(
        "/api/feedback",
        json={
            "question": "What is the annual tuition fee for JEE Pinnacle?",
            "answer": "INR 1,45,000 [1].",
            "answered": True,
            "citation_labels": ["Fee brochure, page 1"],
        },
        headers={"X-Forwarded-For": "203.0.113.42", "User-Agent": "TestBrowser/1.0"},
    )
    assert res.status_code == 200
    assert res.json()["saved"] is True

    lines = fb_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    saved = json.loads(lines[0])
    assert set(saved.keys()) == {
        "timestamp_utc",
        "question",
        "answer",
        "answered",
        "citation_labels",
    }
    assert "203.0.113.42" not in lines[0]
    assert "TestBrowser" not in lines[0]


def test_ui_uses_source_count_labels_and_non_dialing_contact_buttons():
    store = VectorStore(embedder=SimpleHashEmbedder(), ephemeral_shared=True)
    app = create_app(
        vector_store=store,
        generator=RefusalStubGenerator(),
        preload_demo=False,
        retrieval_mode="vector",
    )
    client = TestClient(app)

    js = client.get("/static/app.js").text
    html = client.get("/").text
    assert '"1 source"' in js
    assert "sources`" in js
    assert "Report wrong answer" in js
    assert "Call front desk" in js
    assert "Message front desk" in js
    assert "tel:" not in js.lower() and "tel:" not in html.lower()
    assert "mailto:" not in js.lower() and "mailto:" not in html.lower()
    assert "sms:" not in js.lower() and "sms:" not in html.lower()
