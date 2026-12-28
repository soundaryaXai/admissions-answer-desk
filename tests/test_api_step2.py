import pymupdf
from fastapi.testclient import TestClient

from app.main import create_app
from app.models import GeneratedAnswer, RawCitation, RetrievedChunk
from app.vector_store import VectorStore
from app.verifier import REFUSAL_MESSAGE
from tests.test_vector_store import SimpleHashEmbedder


class SmartStubGenerator:
    """Returns a valid cited answer when 'fee' is asked and a matching passage exists; else refuses."""

    def generate(self, question: str, passages: list[RetrievedChunk]) -> GeneratedAnswer:
        if "fee" in question.lower():
            for p in passages:
                if "1,45,000" in p.text:
                    return GeneratedAnswer(
                        supported=True,
                        answer="The JEE Pinnacle annual fee is INR 1,45,000 [1].",
                        citations=[
                            RawCitation(
                                index=1,
                                chunk_id=p.chunk_id,
                                quote="JEE Pinnacle annual fee is INR 1,45,000",
                            )
                        ],
                    )
        return GeneratedAnswer(supported=False, answer="", citations=[])


def _make_client() -> TestClient:
    store = VectorStore(embedder=SimpleHashEmbedder(), ephemeral_shared=True)
    app = create_app(vector_store=store, generator=SmartStubGenerator(), retrieval_mode="vector")
    return TestClient(app)


def _make_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def test_ask_returns_cited_answer_from_uploaded_pdf():
    client = _make_client()
    pdf = _make_pdf("VidyaPath Academy JEE Pinnacle annual fee is INR 1,45,000 for 2026-27.")
    up = client.post(
        "/api/upload",
        files={"file": ("fee_brochure.pdf", pdf, "application/pdf")},
        data={"session_id": "ask-sess-1"},
    )
    assert up.status_code == 200

    res = client.post(
        "/api/ask",
        json={"question": "What is the JEE Pinnacle fee?", "session_id": "ask-sess-1"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["answered"] is True
    assert "[1]" in body["answer"]
    assert body["contact"] is None
    assert len(body["citations"]) == 1
    assert body["citations"][0]["label"] == "Fee brochure, page 1"
    assert body["citations"][0]["quote"] == "JEE Pinnacle annual fee is INR 1,45,000"


def test_ask_refuses_unsupported_question_with_contact():
    client = _make_client()
    res = client.post(
        "/api/ask",
        json={"question": "Do you provide airport pickup?", "session_id": "empty-sess"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["answered"] is False
    assert body["answer"] == REFUSAL_MESSAGE
    assert body["citations"] == []
    assert body["contact"]["phone"]
    assert body["contact"]["hours"]


def test_ask_rejects_overlong_question():
    client = _make_client()
    res = client.post("/api/ask", json={"question": "x" * 501})
    assert res.status_code == 400
