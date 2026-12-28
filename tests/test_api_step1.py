import pymupdf
from fastapi.testclient import TestClient

from app.main import create_app
from app.vector_store import VectorStore
from tests.test_vector_store import SimpleHashEmbedder


def _make_client() -> TestClient:
    store = VectorStore(embedder=SimpleHashEmbedder(), ephemeral_shared=True)
    app = create_app(vector_store=store, retrieval_mode="vector")
    return TestClient(app)


def _make_pdf_bytes(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def test_health_endpoint():
    client = _make_client()
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_upload_pdf_and_retrieve_with_session_isolation():
    client = _make_client()
    pdf_bytes = _make_pdf_bytes(
        [
            "VidyaPath Academy JEE Pinnacle 2-Year annual fee is INR 1,45,000 for 2026-27.",
            "Refund requests submitted within 15 days of batch start get 80% tuition refund.",
        ]
    )

    upload_res = client.post(
        "/api/upload",
        files={"file": ("fee_brochure.pdf", pdf_bytes, "application/pdf")},
        data={"session_id": "sess-1"},
    )
    assert upload_res.status_code == 200
    body = upload_res.json()
    assert body["source_file"] == "fee_brochure.pdf"
    assert body["doc_type"] == "pdf"
    assert body["pages_processed"] == 2
    assert body["chunks_indexed"] == 2
    assert body["session_id"] == "sess-1"

    # Same session retrieves the uploaded PDF
    ret_res = client.post(
        "/api/retrieve",
        json={"question": "What is the JEE Pinnacle annual fee?", "session_id": "sess-1", "top_k": 2},
    )
    assert ret_res.status_code == 200
    passages = ret_res.json()["passages"]
    assert len(passages) >= 1
    assert passages[0]["source_file"] == "fee_brochure.pdf"
    assert passages[0]["page"] == 1

    # Different session does NOT see sess-1's uploaded PDF
    other_res = client.post(
        "/api/retrieve",
        json={"question": "What is the JEE Pinnacle annual fee?", "session_id": "sess-2", "top_k": 2},
    )
    assert other_res.status_code == 200
    assert other_res.json()["passages"] == []


def test_upload_faq_text_has_null_page():
    client = _make_client()
    faq_bytes = (
        "Q: Does VidyaPath Academy offer weekend batches?\n"
        "A: Yes, Saturday and Sunday batches run from 9:00 AM to 2:00 PM."
    ).encode("utf-8")

    res = client.post(
        "/api/upload",
        files={"file": ("faq.txt", faq_bytes, "text/plain")},
        data={"session_id": "sess-faq"},
    )
    assert res.status_code == 200
    assert res.json()["doc_type"] == "faq"
    assert res.json()["pages_processed"] is None

    ret = client.post(
        "/api/retrieve",
        json={"question": "weekend batches timings", "session_id": "sess-faq", "top_k": 1},
    )
    assert ret.status_code == 200
    passage = ret.json()["passages"][0]
    assert passage["source_file"] == "faq.txt"
    assert passage["page"] is None


def test_upload_rejects_unreadable_pdf_and_lists_pages():
    client = _make_client()
    pdf_bytes = _make_pdf_bytes(
        [
            "Page one has valid admissions text with more than thirty non-whitespace characters.",
            "",  # page 2 unreadable
        ]
    )
    res = client.post(
        "/api/upload",
        files={"file": ("scan.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 422
    detail = res.json()["detail"]
    assert "not supported" in detail.lower()
    assert "2" in detail


def test_upload_rejects_unsupported_extension_and_long_question():
    client = _make_client()
    bad_file = client.post(
        "/api/upload",
        files={"file": ("notes.docx", b"hello", "application/octet-stream")},
    )
    assert bad_file.status_code == 400

    long_q = client.post(
        "/api/retrieve",
        json={"question": "a" * 501, "top_k": 3},
    )
    assert long_q.status_code == 400
