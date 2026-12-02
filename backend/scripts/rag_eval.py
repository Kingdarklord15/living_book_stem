"""Independent RAG evaluation against gold page labels (audit 2026-11-25).

Replaces the optimistic metrics of run_evaluation.py, whose "citation accuracy" only checked
that a cited page number exists in the book and whose quote check re-verified sentences the
verifier itself had substituted.

Gold pages come from data/eval/gold_eval_dataset.json: every regex in `gold_patterns` must match
a (non-reference) page inside `gold_chapters`.

Stages
  retrieval  (no LLM, fast): Recall@K, Precision@K, MRR@10, chapter hit, latency — for the
             hybrid retriever and for dense-only / BM25-only ablations.
  e2e        (calls the LLM): abstention, citation page accuracy vs gold, independent
             verbatim-quote check (faithfulness proxy), unsupported inline page refs,
             answer keyword relevance, latency.

Usage
  .venv\\Scripts\\python.exe scripts\\rag_eval.py              # retrieval only
  .venv\\Scripts\\python.exe scripts\\rag_eval.py --e2e        # retrieval + end-to-end
Output: data/eval/rag_eval_results.json
"""
from __future__ import annotations

import json
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import EVAL_DIR, PROCESSED_DIR, TOP_K_DENSE  # noqa: E402
from app.ingestion.indexer import tokenize_for_bm25  # noqa: E402
from app.rag.retriever import get_retriever  # noqa: E402
from app.rag.verifier import verify_verbatim_quote  # noqa: E402

KS = (1, 3, 5, 10)


def resolve_gold(items: list[dict[str, Any]], pages: list[dict[str, Any]], chapters: dict[str, Any]) -> None:
    for it in items:
        if not it["gold_patterns"]:
            it["gold_pages"] = []
            continue
        rng = [(chapters[c]["pdf_start_page"], chapters[c]["pdf_end_page"]) for c in it["gold_chapters"]]
        it["gold_pages"] = [
            p["pdf_page"]
            for p in pages
            if any(a <= p["pdf_page"] <= b for a, b in rng)
            and p["section"].lower() != "references"
            and all(re.search(g, p["text"]) for g in it["gold_patterns"])
        ]


def rank_metrics(ranked_pages: list[int], ranked_chapters: list[str], it: dict[str, Any]) -> dict[str, Any]:
    gold = set(it["gold_pages"])
    out: dict[str, Any] = {}
    for k in KS:
        top = ranked_pages[:k]
        out[f"recall@{k}"] = 1.0 if gold & set(top) else 0.0
        out[f"precision@{k}"] = (sum(1 for p in top if p in gold) / len(top)) if top else 0.0
    rr = 0.0
    for i, p in enumerate(ranked_pages[:10], start=1):
        if p in gold:
            rr = 1.0 / i
            break
    out["mrr@10"] = rr
    out["chapter_hit@10"] = 1.0 if set(it["gold_chapters"]) & set(ranked_chapters[:10]) else 0.0
    return out


def dense_only(r: Any, q: str, k: int = 10) -> list[dict[str, Any]]:
    emb = r.embedder.encode([q], normalize_embeddings=True, show_progress_bar=False)[0].tolist()
    res = r.collection.query(query_embeddings=[emb], n_results=TOP_K_DENSE, include=["distances"])
    out = []
    for cid in res["ids"][0]:
        c = r.chunk_map[cid]
        if c.get("is_index") or c.get("is_reference"):
            continue
        out.append(c)
        if len(out) >= k:
            break
    return out


def bm25_only(r: Any, q: str, k: int = 10) -> list[dict[str, Any]]:
    scores = r.bm25.get_scores(tokenize_for_bm25(q))
    order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    out = []
    for i in order:
        c = r.chunk_map[r.bm25_chunk_ids[i]]
        if c.get("is_index") or c.get("is_reference"):
            continue
        out.append(c)
        if len(out) >= k:
            break
    return out


def mean(xs: list[float]) -> float:
    return round(100 * statistics.fmean(xs), 1) if xs else 0.0


def summarize(rows: list[dict[str, Any]], prefix: str) -> dict[str, Any]:
    keys = [f"recall@{k}" for k in KS] + [f"precision@{k}" for k in KS] + ["mrr@10", "chapter_hit@10"]
    s = {f"{prefix}{k}_pct": mean([r[k] for r in rows]) for k in keys}
    lat = [r["latency_ms"] for r in rows if "latency_ms" in r]
    if lat:
        s[f"{prefix}latency_ms_median"] = round(statistics.median(lat), 1)
        s[f"{prefix}latency_ms_p95"] = round(sorted(lat)[max(0, int(0.95 * len(lat)) - 1)], 1)
    return s


def main() -> None:
    run_e2e = "--e2e" in sys.argv
    data = json.loads((EVAL_DIR / "gold_eval_dataset.json").read_text(encoding="utf-8"))
    items = data["items"]
    pages = json.loads((PROCESSED_DIR / "pages.json").read_text(encoding="utf-8"))
    page_text = {p["pdf_page"]: p["text"] for p in pages}
    manifest = json.loads((PROCESSED_DIR / "book_manifest.json").read_text(encoding="utf-8"))
    chapters = {c["id"]: c for c in manifest["chapters"]}
    resolve_gold(items, pages, chapters)
    answerable = [it for it in items if it["category"] != "unanswerable"]
    missing_gold = [it["id"] for it in answerable if not it["gold_pages"]]
    if missing_gold:
        raise SystemExit(f"Gold pages could not be resolved for: {missing_gold}")

    r = get_retriever()
    r.retrieve("warm up", top_k=3)

    # ---------------- Retrieval stage ---------------- #
    retrieval_rows: list[dict[str, Any]] = []
    ablation = {"dense_only": [], "bm25_only": []}
    for it in answerable:
        t0 = time.perf_counter()
        hits = r.retrieve(it["question"], top_k=10)
        lat = (time.perf_counter() - t0) * 1000
        row = {
            "id": it["id"],
            "category": it["category"],
            "question": it["question"],
            "gold_pages": it["gold_pages"],
            "retrieved_pages": [h["pdf_page"] for h in hits],
            "latency_ms": round(lat, 1),
            **rank_metrics([h["pdf_page"] for h in hits], [h["chapter_id"] for h in hits], it),
        }
        retrieval_rows.append(row)
        for name, fn in (("dense_only", dense_only), ("bm25_only", bm25_only)):
            hh = fn(r, it["question"])
            ablation[name].append(rank_metrics([h["pdf_page"] for h in hh], [h["chapter_id"] for h in hh], it))
        print(f"[retrieval] {it['id']} R@5={row['recall@5']:.0f} MRR={row['mrr@10']:.2f} {lat:.0f}ms")

    results: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": "data/eval/gold_eval_dataset.json",
        "n_answerable": len(answerable),
        "n_unanswerable": len(items) - len(answerable),
        "retrieval_summary": {
            "hybrid": summarize(retrieval_rows, ""),
            "dense_only": summarize(ablation["dense_only"], ""),
            "bm25_only": summarize(ablation["bm25_only"], ""),
        },
        "retrieval_rows": retrieval_rows,
    }

    # ---------------- End-to-end stage ---------------- #
    rerun = "--rerun-unavailable" in sys.argv
    prior: dict[str, Any] | None = None
    if rerun:
        prior = json.loads((EVAL_DIR / "rag_eval_results.json").read_text(encoding="utf-8"))
        run_e2e = True
    if run_e2e:
        from app.rag.pipeline import answer_question

        e2e_rows: list[dict[str, Any]] = []
        e2e_items = items
        if prior is not None:
            redo = {r["id"] for r in prior.get("e2e_rows", []) if r.get("llm_unavailable") or "error" in r}
            e2e_items = [it for it in items if it["id"] in redo]
            print(f"Re-running {len(e2e_items)} questions that hit an LLM outage: {sorted(redo)}")
        for it in e2e_items:
            t0 = time.perf_counter()
            try:
                res = answer_question(it["question"], top_k=8)
                err = None
            except Exception as exc:  # noqa: BLE001 - record and continue
                res, err = None, f"{type(exc).__name__}: {exc}"
            lat = (time.perf_counter() - t0) * 1000
            if res is None:
                e2e_rows.append({"id": it["id"], "category": it["category"], "error": err, "latency_ms": round(lat, 1)})
                continue
            abstained = not res.get("has_sufficient_evidence")
            cits = res.get("citations") or []
            claims = res.get("verified_claims") or []
            gold = set(it["gold_pages"])
            gold_ch = set(it["gold_chapters"])
            # Independent quote check against the extracted page text (not the verifier's own flag)
            claim_quote_ok = [verify_verbatim_quote(c.get("verbatim_quote", ""), page_text.get(c["pdf_page"], ""))[0] and c.get("quote_verified", False) for c in claims]
            ans_low = (res.get("answer") or "").lower()
            row = {
                "id": it["id"],
                "category": it["category"],
                "question": it["question"],
                "model_used": res.get("model_used"),
                "abstained": abstained,
                "llm_unavailable": bool(res.get("llm_unavailable")),
                "n_citations": len(cits),
                "cited_pages": [c["pdf_page"] for c in cits],
                "gold_pages": it["gold_pages"],
                "citation_on_gold_page": [c["pdf_page"] in gold for c in cits],
                "citation_in_gold_chapter": [c["chapter_id"] in gold_ch for c in cits],
                "n_claims": len(claims),
                "claims_quote_verbatim": claim_quote_ok,
                "unsupported_inline_page_refs": (res.get("verification") or {}).get("unsupported_inline_page_refs", []),
                "keyword_hit": any(k in ans_low for k in it["answer_keywords"]) if it["answer_keywords"] else None,
                "confidence": res.get("confidence"),
                "verification_status": (res.get("verification") or {}).get("status"),
                "latency_ms": round(lat, 1),
                "answer_preview": (res.get("answer") or "")[:400],
            }
            e2e_rows.append(row)
            print(f"[e2e] {it['id']} abst={abstained} cites={len(cits)} gold_hit={sum(row['citation_on_gold_page'])} quotes={sum(claim_quote_ok)}/{len(claims)} {lat/1000:.1f}s")

        if prior is not None:
            fresh = {r["id"]: r for r in e2e_rows}
            e2e_rows = [fresh.get(r["id"], r) for r in prior["e2e_rows"]]
            results["e2e_rerun_note"] = (
                f"{len(fresh)} questions re-run on {datetime.now(timezone.utc).isoformat()} after an upstream "
                "Gemini HTTP 503 outage forced extractive fallbacks in the first pass"
            )
        ans_rows = [x for x in e2e_rows if x["category"] != "unanswerable" and "error" not in x]
        una_rows = [x for x in e2e_rows if x["category"] == "unanswerable" and "error" not in x]
        answered = [x for x in ans_rows if not x["abstained"]]
        all_cites_gold = [b for x in answered for b in x["citation_on_gold_page"]]
        all_cites_ch = [b for x in answered for b in x["citation_in_gold_chapter"]]
        all_claims = [b for x in answered for b in x["claims_quote_verbatim"]]
        lat = [x["latency_ms"] for x in e2e_rows if "latency_ms" in x]
        results["e2e_summary"] = {
            "answerable_answered_pct": mean([0.0 if x["abstained"] else 1.0 for x in ans_rows]),
            "false_abstention_pct": mean([1.0 if x["abstained"] else 0.0 for x in ans_rows]),
            "unanswerable_correctly_abstained_pct": mean([1.0 if x["abstained"] else 0.0 for x in una_rows]),
            "citation_page_accuracy_vs_gold_pct": mean([1.0 if b else 0.0 for b in all_cites_gold]),
            "citation_chapter_accuracy_vs_gold_pct": mean([1.0 if b else 0.0 for b in all_cites_ch]),
            "answers_with_at_least_one_gold_page_citation_pct": mean([1.0 if any(x["citation_on_gold_page"]) else 0.0 for x in answered]),
            "claim_quote_verbatim_pct": mean([1.0 if b else 0.0 for b in all_claims]),
            "answers_with_unsupported_inline_refs": sum(1 for x in answered if x["unsupported_inline_page_refs"]),
            "answer_keyword_relevance_pct": mean([1.0 if x["keyword_hit"] else 0.0 for x in answered]),
            "errors": sum(1 for x in e2e_rows if "error" in x),
            "llm_unavailable_responses": sum(1 for x in e2e_rows if x.get("llm_unavailable")),
            "latency_s_median": round(statistics.median(lat) / 1000, 1) if lat else None,
            "latency_s_max": round(max(lat) / 1000, 1) if lat else None,
            "n_citations_total": len(all_cites_gold),
            "n_claims_total": len(all_claims),
        }
        results["e2e_rows"] = e2e_rows

    out = EVAL_DIR / "rag_eval_results.json"
    out.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in results.items() if k.endswith("summary")}, indent=1))
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
