"""Run the 10 unseen holdout questions ONCE on the current default setup.

Retries ONLY technical API errors (429/503/transient network); never retries refusals or answers.
"""

import csv
import json
import random
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import settings
from app.generator import GeminiAnswerGenerator
from app.ingest import ingest_demo_documents
from app.rag import RAGPipeline
from app.retrieval import HybridRetriever
from app.vector_store import VectorStore

CSV_PATH = ROOT / "data" / "eval" / "unseen_questions.csv"
OUT_JSON = ROOT / "data" / "eval" / "unseen_10_results.json"

RETRYABLE_MARKERS = ("429", "resource_exhausted", "rate", "quota", "503", "unavailable", "deadline")


def _is_retryable(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(m in msg for m in RETRYABLE_MARKERS)


def _call_with_backoff(fn, max_retries: int = 5, base_delay: float = 2.0):
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if attempt == max_retries or not _is_retryable(exc):
                raise
            sleep_s = base_delay * (2**attempt) + random.uniform(0.2, 1.0)
            print(f"  [api retry {attempt + 1}/{max_retries}] {exc}; sleeping {sleep_s:.1f}s...", flush=True)
            time.sleep(sleep_s)
    assert last_exc is not None
    raise last_exc


def main() -> int:
    store = VectorStore(ephemeral_shared=True)
    count = ingest_demo_documents(store)
    retriever = HybridRetriever(vector_store=store, mode=settings.retrieval_mode)  # type: ignore[arg-type]
    pipeline = RAGPipeline(
        vector_store=store,
        generator=GeminiAnswerGenerator(),
        retriever=retriever,
    )
    print(
        f"Loaded {count} chunks | retrieval={settings.retrieval_mode} | "
        f"model={settings.gemini_model} | embedder={settings.embedding_model}",
        flush=True,
    )

    with CSV_PATH.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    results = []
    latencies: list[int] = []

    for idx, row in enumerate(rows, start=1):
        qid = row["id"]
        q = row["question"]
        answerable = row["answerable"].strip().lower() == "true"

        retrieved_objs = retriever.retrieve(q, top_k=settings.top_k)
        retrieved = [
            {
                "chunk_id": p.chunk_id,
                "source_file": p.source_file,
                "page": p.page,
                "score": p.score,
            }
            for p in retrieved_objs
        ]

        rec = {
            "id": qid,
            "question": q,
            "answerable": answerable,
            "expected_answer": row["expected_answer"],
            "expected_sources": row["expected_sources"],
            "retrieved_passages": retrieved,
        }

        try:
            resp = _call_with_backoff(lambda question=q: pipeline.answer_question(question, top_k=settings.top_k))
            latencies.append(resp.latency_ms)
            rec.update(
                {
                    "status": "answered" if resp.answered else "refused",
                    "answer": resp.answer,
                    "citations": [c.model_dump() for c in resp.citations],
                    "refusal_reason": resp.refusal_reason,
                    "error_message": None,
                    "latency_ms": resp.latency_ms,
                }
            )
            cites = [c.label for c in resp.citations]
            print(
                f"[{idx:02d}/10] {qid} ({'A' if answerable else 'U'}) -> {rec['status'].upper()} | "
                f"cites={cites} | {resp.latency_ms}ms\n  ANS: {resp.answer}",
                flush=True,
            )
        except Exception as exc:
            rec.update(
                {
                    "status": "api_error",
                    "answer": "",
                    "citations": [],
                    "refusal_reason": None,
                    "error_message": str(exc),
                    "latency_ms": None,
                }
            )
            print(f"[{idx:02d}/10] {qid} -> API_ERROR: {exc}", flush=True)

        results.append(rec)
        time.sleep(2.0)

    payload = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "run_type": "unseen_holdout_10_single_run",
        "model": settings.gemini_model,
        "retrieval_mode": settings.retrieval_mode,
        "embedding_model": settings.embedding_model,
        "reranker_model": settings.reranker_model,
        "top_k": settings.top_k,
        "median_latency_ms": int(statistics.median(latencies)) if latencies else None,
        "max_latency_ms": max(latencies) if latencies else None,
        "api_errors": sum(1 for r in results if r["status"] == "api_error"),
        "results": results,
    }

    OUT_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved unseen 10-question results to {OUT_JSON}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
