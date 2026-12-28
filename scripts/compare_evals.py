"""Compare vector-only baseline vs hybrid (vector+BM25 RRF) vs hybrid+rerank evaluations."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = ROOT / "data" / "eval"


def _compute_hit_rank(rec: dict) -> int | None:
    if not rec["answerable"]:
        return None
    exp_file = rec["expected_source_file"]
    exp_page = rec["expected_page"]
    for idx, p in enumerate(rec["retrieved_passages"], start=1):
        if p["source_file"] == exp_file and p["page"] == exp_page:
            return idx
    return None


def _is_correct_outcome(rec: dict) -> bool:
    if rec["status"] == "api_error":
        return False
    if rec["answerable"]:
        return rec["status"] == "answered" and any(
            c["source_file"] == rec["expected_source_file"]
            and c["page"] == rec["expected_page"]
            for c in rec["citations"]
        )
    return rec["status"] == "refused"


def _summarize_run(label: str, data: dict) -> dict:
    ans = [r for r in data["results"] if r["answerable"]]
    ranks = [_compute_hit_rank(r) for r in ans]
    hit1 = sum(1 for rk in ranks if rk == 1)
    hit5 = sum(1 for rk in ranks if rk is not None)
    mrr = sum((1.0 / rk) for rk in ranks if rk is not None) / len(ans)
    s = data["summary"]
    inj = data["prompt_injection_test"]
    return {
        "label": label,
        "hit1": hit1,
        "hit5": hit5,
        "mrr": round(mrr, 4),
        "cited_correct": s["answered_with_expected_source_citation"],
        "refusals_correct": s["correct_refusals"],
        "api_errors": s["api_errors"],
        "median_ms": s["median_latency_ms"],
        "max_ms": s["max_latency_ms"],
        "injection": f"{inj['passed']}/{inj['total_probes']}",
    }


def main() -> None:
    runs = {
        "vector_only": json.loads((EVAL_DIR / "baseline_results.json").read_text(encoding="utf-8")),
        "hybrid": json.loads((EVAL_DIR / "hybrid_results.json").read_text(encoding="utf-8")),
        "hybrid_rerank": json.loads((EVAL_DIR / "hybrid_rerank_results.json").read_text(encoding="utf-8")),
    }

    stats = [_summarize_run(name, data) for name, data in runs.items()]

    lines = [
        "# Step 4 Retrieval Comparison: Vector Only vs Hybrid vs Hybrid + Rerank",
        "",
        "| Setup | Hit@1 (File/Page) | Hit@5 (File/Page) | MRR | Cited Answers (of 35) | Correct Refusals (of 15) | API Errors | Median Latency | Max Latency | Prompt Injection |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for st in stats:
        lines.append(
            f"| `{st['label']}` | {st['hit1']}/35 | {st['hit5']}/35 | {st['mrr']:.4f} | "
            f"{st['cited_correct']}/35 | {st['refusals_correct']}/15 | {st['api_errors']} | "
            f"{st['median_ms']} ms | {st['max_ms']} ms | {st['injection']} |"
        )

    # Per-question diffs against vector_only baseline
    base_by_id = {r["id"]: r for r in runs["vector_only"]["results"]}
    for other_name in ("hybrid", "hybrid_rerank"):
        other_by_id = {r["id"]: r for r in runs[other_name]["results"]}
        outcome_changes = []
        rank_changes = []

        for qid, b_rec in base_by_id.items():
            o_rec = other_by_id[qid]
            b_ok = _is_correct_outcome(b_rec)
            o_ok = _is_correct_outcome(o_rec)
            b_rk = _compute_hit_rank(b_rec)
            o_rk = _compute_hit_rank(o_rec)

            if b_ok != o_ok:
                direction = "IMPROVED" if o_ok else "WORSE"
                outcome_changes.append(
                    f"- **{qid}** ({direction}): {b_rec['question']} "
                    f"[baseline: {b_rec['status']} ({b_rec.get('refusal_reason')}), rank={b_rk} -> "
                    f"{other_name}: {o_rec['status']} ({o_rec.get('refusal_reason')}), rank={o_rk}]"
                )
            elif b_rec["answerable"] and b_rk != o_rk:
                direction = "rank improved" if (o_rk is not None and (b_rk is None or o_rk < b_rk)) else "rank worse"
                rank_changes.append(
                    f"- **{qid}** ({direction}): rank {b_rk} -> {o_rk} ({b_rec['question']})"
                )

        lines.extend(["", f"## Question-Level Changes: `vector_only` -> `{other_name}`", ""])
        lines.append("### Answer / Refusal Outcome Changes")
        lines.extend(outcome_changes or ["- None (identical answer/refusal outcomes across all 50 questions)."])
        lines.append("")
        lines.append("### Retrieval Hit-Rank Changes (Answerable Questions)")
        lines.extend(rank_changes or ["- None (identical hit ranks across all 35 answerable questions)."])

    out_path = EVAL_DIR / "step4_comparison.md"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote comparison report to {out_path}")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
