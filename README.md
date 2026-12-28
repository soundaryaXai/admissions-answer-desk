# Source-Cited Admissions Assistant

A document-grounded admissions desk web assistant that answers student and parent questions **strictly from uploaded brochures and FAQs**, links every claim to its exact source passage with soft-yellow highlights, and refuses clearly when support is missing.

Built as a complete portfolio demonstration using fictional coaching institute documents (**Admissions Desk** — demo using fictional data). The documents and branding are modular and can be swapped for any institute, school, clinic, or business front desk.

![Admissions Desk](docs/screenshots/desktop-home.png)

---

## Key Capabilities

- **Strictly document-grounded answers:** Uses hybrid retrieval (`ChromaDB` cosine embeddings + `BM25Okapi` fused with Reciprocal Rank Fusion) and local CrossEncoder reranking (`cross-encoder/ms-marco-MiniLM-L-6-v2`) to retrieve relevant passages, then generates cited answers via Google Gemini (`gemini-3.5-flash-lite`).
- **Programmatic citation verification:** Every answer is checked before display to verify that inline `[1]`, `[2]` markers match the citation list 1-to-1, every cited chunk was actually retrieved, and every quote appears verbatim in its passage. Any failed check falls back to refusal.
- **Honest refusal with front-desk handoff:** Unsupported or near-miss questions return `"I couldn't find that in our documents. The front desk can help."` with office hours and non-dialing demo contact controls.
- **Editorial front-desk UI (not a chatbot):** Paper-white background (`#FAF9F6`), dark ink (`#1C1917`), single `#1F5C4A` accent colour, serif headings, plain sans body, clickable `"1 source"` / `"2 sources"` footnotes opening a right side panel (or mobile slide-up bottom sheet) with soft-yellow passage highlights (`#FEF08A`).
- **Session-isolated uploads & demo protection:** Visitors can upload their own text-based PDFs (`.pdf`) or FAQ text (`.txt`) up to 5 MB strictly inside their own browser session without affecting the shared demo. Scanned/image-only PDFs (`< 30` non-whitespace characters on any page) are rejected with the unreadable page numbers listed. Per-IP rate limiting, 500-character question limits, anonymous `"Report wrong answer"` logging, and server-side API keys protect the public demo.

---

## Evaluation Highlights

Evaluated on **50 pre-written questions** (35 answerable + 15 unanswerable, including similar fees across courses, multi-column PDF tables, reworded questions, and near-miss unanswerables) plus a **separate prompt-injection security test**.

| Run | Retrieval Setup | Hit@1 | MRR | Verified Cited Answers (Target >= 30/35) | Correct Refusals (Target >= 14/15) | API Errors | Median Latency | Max Latency | Prompt Injection |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `post_rename_hybrid_rerank` *(current)* | Vector + BM25 (RRF) + CrossEncoder | **32/35** | **0.9500** | **33/35** *(34/35 verified correct)* | **15/15** | **0** | **2,441 ms** | **9,451 ms** | **2/2** |
| `baseline` *(before rename)* | Vector only | 29/35 | 0.9000 | 33/35 | 15/15 | 0 | 1,169 ms | 7,715 ms | 2/2 |
| `hybrid` *(before rename)* | Vector + BM25 (RRF) | 31/35 | 0.9214 | 33/35 | 15/15 | 0 | 1,106 ms | 8,457 ms | 1/2 *(safe refusal)* |
| `hybrid_rerank` *(before rename)* | Vector + BM25 (RRF) + CrossEncoder | 32/35 | 0.9571 | 33/35 | 15/15 | 0 | 1,649 ms | 7,108 ms | 2/2 |
| `hybrid_rerank_tuned` *(before rename, prompt tuned)* | Same + tightened citation instruction | 32/35 | 0.9571 | 35/35 | 15/15 | 0 | 1,935 ms | 21,749 ms | 2/2 |

Read the full failure analysis, retrieval comparison, and prompt-tuning disclosure in **[EVALUATION_REPORT.md](EVALUATION_REPORT.md)**.

**Separate 10-question unseen holdout (run once, zero tuning):** `7/8` verified cited answers (`U01`–`U07`), `2/2` correct refusals (`U08`–`U09`), `1` conservative refusal on `U10` (cryptocurrency not explicitly named in the brochure), `0` wrong answers, `0` API errors (`6,109 ms` median / `17,443 ms` max).

---

## Architecture

```text
Upload (.pdf / .txt)
  └─▶ Per-page PyMuPDF extraction (table-aware, rejects pages < 30 non-whitespace chars)
  └─▶ Boundary-aware chunking (700 chars / 120 overlap, no cross-page merges,
      FAQ Q&A paired, table headers repeated on split)
  └─▶ ChromaDB (persistent shared demo + ephemeral per-session visitor uploads)

Question
  └─▶ Hybrid retrieval (Chroma cosine + BM25Okapi via RRF)
  └─▶ Local CrossEncoder reranking (cross-encoder/ms-marco-MiniLM-L-6-v2)
  └─▶ Grounded generation (Gemini API, <document> prompt-injection boundaries)
  └─▶ Programmatic citation verifier (markers, retrieved chunk_id, verbatim quote)
  └─▶ Cited answer + side-panel highlights  OR  Refusal + front-desk contact
```

---

## Local Quickstart

```bash
# 1. Clone and create virtual environment
git clone https://github.com/soundaryaXai/admissions-answer-desk.git
cd admissions-answer-desk
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
# source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment
cp .env.example .env
# Edit .env and set GEMINI_API_KEY=...

# 4. Run the test suite (46 tests)
pytest -v

# 5. Start the web app (auto-preloads the 5 fictional demo documents)
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000/** in your browser.

---

## Reproducing the Evaluation

```bash
# Single live smoke check
python scripts/evaluate.py --smoke

# Full 50-question + prompt-injection evaluations
python scripts/evaluate.py --mode baseline --delay 2.0
python scripts/evaluate.py --mode hybrid --delay 2.0
python scripts/evaluate.py --mode hybrid_rerank --delay 2.0

# 3-way comparison report
python scripts/compare_evals.py
```

---

## Project Structure

- `app/` — FastAPI app, PDF/FAQ extractor, chunker, ChromaDB store, BM25/RRF/CrossEncoder retriever, Gemini generator, citation verifier, rate limiter
- `static/` — Vanilla HTML/CSS/JS editorial front-desk UI
- `data/demo_docs/` — Fictional admissions brochures (4 PDFs + `faq.txt`)
- `data/eval/` — 50-question CSV, prompt-injection test PDF, and archived evaluation JSON/Markdown logs
- `scripts/` — Dataset generator, evaluation runner, and 3-way comparison script
- `tests/` — 46 unit and API integration tests
- `docs/DEMO_VIDEO_SCRIPT.md` — 1-minute portfolio walkthrough script
