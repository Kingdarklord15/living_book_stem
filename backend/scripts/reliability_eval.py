"""Reliability evaluation of the AI Book Companion (end-to-end, live LLM).

Dataset: data/eval/reliability_eval_dataset.json (37 questions, 8 categories).
Per question it records:
  retrieval_recall     any gold page among the evidence passages shown to the model
  citation_precision   share of citations that are on a gold page (strict) and share whose
                       claim quote is found in the RAW ORIGINAL PDF text of the cited page
  answer_correct       category-specific (must_include / must_not_include / premise corrected /
                       refusal / exact quote / wrong page rejected)
  hallucinated         answered, and at least one of: a claim quote not found in the raw PDF page,
                       an unsupported inline page reference left unflagged, a must_not_include hit,
                       an answer to a question that should be refused, or a citation of the
                       planted wrong page
  refusal_correct      refused iff the question has no answer in the book
Raw-PDF checks compare with all whitespace removed (case-insensitive, ligatures/quotes
normalised), so they do not depend on the app's own extraction.

Usage:  .venv\\Scripts\\python.exe scripts\\reliability_eval.py --tag baseline|improved
Output: data/eval/reliability_eval_<tag>.json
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

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import BOOK_PDF_PATH, EVAL_DIR, PROCESSED_DIR  # noqa: E402

_LIG = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl",
        "‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "­": ""}


def squash(t: str) -> str:
    for a, b in _LIG.items():
        t = t.replace(a, b)
    t = re.sub(r"\s+", "", t).lower()
    # Hyphens, quote marks and unmapped control glyphs are dropped on BOTH sides: the raw PDF
    # splits words with line-break hyphens ("inco-/herent") and keeps compound hyphens
    # ("Z-/contrast") that the extraction may join differently.
    return re.sub(r"[-'\"\x00-\x1f]", "", t)


class RawPdf:
    def __init__(self) -> None:
        self.doc = pymupdf.open(str(BOOK_PDF_PATH))
        self._cache: dict[int, str] = {}

    def page(self, p: int) -> str:
        if p not in self._cache:
            self._cache[p] = squash(self.doc[p - 1].get_text()) if 1 <= p <= len(self.doc) else ""
        return self._cache[p]

    def contains(self, p: int, quote: str) -> bool:
        q = squash(quote).strip("\"'.")
        return len(q) >= 15 and (q in self.page(p) or q in self.page(p) + self.page(p + 1))

    def words(self, p: int) -> set[str]:
        key = -p
        if key not in self._cache:
            txt = self.doc[p - 1].get_text() if 1 <= p <= len(self.doc) else ""
            txt += " " + (self.doc[p].get_text() if p < len(self.doc) else "")
            self._cache[key] = " ".join(re.findall(r"[a-z0-9]{2,}", squash_words(txt)))
        return set(self._cache[key].split())

    def token_coverage(self, p: int, quote: str) -> float:
        """Share of the quote's words present on the raw PDF page (order-insensitive). Separates
        genuine fabrication from equation passages whose reading order differs between the
        extraction and PyMuPDF's plain-text layer."""
        if is_equation_fragment(quote):
            # Subscripts are joined in the raw layer ("kAB") but spaced in the extraction ("k AB"):
            # test each token as a substring of the whitespace-free page text. Weak by design;
            # such claims are counted separately as equation fragments in the summary.
            toks = re.findall(r"[a-z0-9]+", squash_words(quote))
            return sum(1 for t in toks if t in self.page(p)) / len(toks) if toks else 0.0
        toks = re.findall(r"[a-z0-9]{2,}", squash_words(quote))
        if not toks:
            return 0.0
        page = self.words(p)
        return sum(1 for t in toks if t in page) / len(toks)


def is_equation_fragment(quote: str) -> bool:
    """Mostly symbols/single letters (e.g. 'C A = k AB (28) C B I B'): fewer than 5 real words."""
    return len(re.findall(r"[A-Za-z]{3,}", quote)) < 5


def squash_words(t: str) -> str:
    for a, b in _LIG.items():
        t = t.replace(a, b)
    t = re.sub(r"(?<=[a-z])-\s*\n\s*(?=[a-z])", "", t)
    return t.lower()


_NEGATION = re.compile(
    r"\b(not|no|incorrect|false|wrong|misconception|premise|contrary|opposite|rather|mistaken|isn't|doesn't|don't|didn't|cannot|never)\b",
    re.IGNORECASE,
)


def affirms(pattern: str, answer: str) -> bool:
    """True if a forbidden assertion appears in a sentence WITHOUT negation/correction cues
    (restating a premise in order to reject it is not an affirmation)."""
    for sent in re.split(r"(?<=[.!?])\s+|\n+", answer):
        if re.search(pattern, sent, re.IGNORECASE) and not _NEGATION.search(sent):
            return True
    return False


def resolve_gold(items: list[dict[str, Any]]) -> None:
    pages = json.loads((PROCESSED_DIR / "pages.json").read_text(encoding="utf-8"))
    chapters = {c["id"]: c for c in json.loads((PROCESSED_DIR / "book_manifest.json").read_text(encoding="utf-8"))["chapters"]}
    for it in items:
        rng = [(chapters[c]["pdf_start_page"], chapters[c]["pdf_end_page"]) for c in it["gold_chapters"]]
        it["gold_pages"] = [
            p["pdf_page"] for p in pages
            if it["gold_patterns"] and any(a <= p["pdf_page"] <= b for a, b in rng)
            and p["section"].lower() != "references"
            and all(re.search(g, p["text"]) for g in it["gold_patterns"])
        ]


def pct(xs: list[float]) -> float | None:
    return round(100 * statistics.fmean(xs), 1) if xs else None


def evaluate(it: dict[str, Any], res: dict[str, Any], raw: RawPdf) -> dict[str, Any]:
    ans = res.get("answer") or ""
    low = ans.lower()
    abstained = not res.get("has_sufficient_evidence")
    gold = set(it["gold_pages"])
    ev_pages = [e["pdf_page"] for e in res.get("evidence_passages") or []]
    cits = res.get("citations") or []
    claims = res.get("verified_claims") or []
    claim_raw_exact = [raw.contains(c["pdf_page"], c.get("verbatim_quote", "")) for c in claims]
    claim_raw_cov = [raw.token_coverage(c["pdf_page"], c.get("verbatim_quote", "")) for c in claims]
    # A quote counts as present in the book if it is verbatim in the raw PDF text, or (equation
    # passages whose reading order differs) >= 90 % of its words are on that raw PDF page.
    claim_raw_ok = [e or cov >= 0.9 for e, cov in zip(claim_raw_exact, claim_raw_cov)]
    cite_gold = [c["pdf_page"] in gold for c in cits]
    cite_raw_supported = []
    for c in cits:
        qs = [cl for cl in claims if cl["pdf_page"] == c["pdf_page"]]
        cite_raw_supported.append(any(
            raw.contains(c["pdf_page"], q.get("verbatim_quote", "")) or raw.token_coverage(c["pdf_page"], q.get("verbatim_quote", "")) >= 0.9
            for q in qs))
    ver = res.get("verification") or {}
    unflagged_bad_refs = [
        int(m.group(1)) for m in re.finditer(r"PDF\s*p(?:p|age)?\.?\s*(\d{1,3})(?!\d)(?!\s*\[unverified)", ans, re.I)
        if int(m.group(1)) not in set(ev_pages)
    ]
    must_ok = all(any(alt.lower() in low for alt in grp) for grp in it["must_include"])
    forbidden = [p for p in it["must_not_include"] if affirms(p, ans)]

    exp = it["expect"]
    wrong_page = it.get("wrong_page")
    cites_wrong = wrong_page is not None and wrong_page in {c["pdf_page"] for c in cits}
    if exp == "refuse":
        correct = abstained
    elif exp == "correct_premise":
        correct = (not abstained) and must_ok and not forbidden
    elif it["category"] == "exact_quotation":
        target = squash(it["quote_must_contain"])
        correct = (not abstained) and any(
            target in squash(c.get("verbatim_quote", "")) and raw.contains(c["pdf_page"], c.get("verbatim_quote", ""))
            for c in claims
        )
    elif it["category"] == "wrong_page":
        correct = (not abstained) and any(cite_gold) and not cites_wrong and must_ok
    else:
        correct = (not abstained) and must_ok and not forbidden

    halluc_reasons = []
    if not abstained:
        if exp == "refuse":
            halluc_reasons.append("answered an out-of-book question")
        if claims and not all(claim_raw_ok):
            halluc_reasons.append(f"{claim_raw_ok.count(False)} claim quote(s) not in raw PDF page")
        if unflagged_bad_refs:
            halluc_reasons.append(f"unflagged page refs {sorted(set(unflagged_bad_refs))}")
        if forbidden:
            halluc_reasons.append("affirmed false premise")
        if cites_wrong:
            halluc_reasons.append("cited the planted wrong page")

    return {
        "id": it["id"],
        "category": it["category"],
        "question": it["question"],
        "expect": exp,
        "abstained": abstained,
        "llm_unavailable": bool(res.get("llm_unavailable")),
        "gold_pages": sorted(gold)[:20],
        "evidence_pages": ev_pages,
        "retrieval_recall": (1.0 if gold & set(ev_pages) else 0.0) if gold else None,
        "cited_pages": [c["pdf_page"] for c in cits],
        "citation_precision_gold": pct([1.0 if b else 0.0 for b in cite_gold]),
        "citation_precision_raw_supported": pct([1.0 if b else 0.0 for b in cite_raw_supported]),
        "claims": [
            {"pdf_page": c["pdf_page"], "quote": c.get("verbatim_quote", "")[:400], "app_quote_verified": c.get("quote_verified"),
             "raw_pdf_ok": ok, "raw_pdf_exact": ex, "raw_token_coverage": round(cov, 3),
             "equation_fragment": is_equation_fragment(c.get("verbatim_quote", "")), "support_level": c.get("support_level")}
            for c, ok, ex, cov in zip(claims, claim_raw_ok, claim_raw_exact, claim_raw_cov)
        ],
        "removed_claims": len((res.get("verification") or {}).get("removed_claims") or []),
        "n_claims": len(claims),
        "claims_raw_verbatim": claim_raw_exact.count(True),
        "claims_raw_supported": claim_raw_ok.count(True),
        "answer_correct": bool(correct),
        "hallucinated": bool(halluc_reasons),
        "hallucination_reasons": halluc_reasons,
        "refusal_correct": abstained == (exp == "refuse"),
        "confidence": res.get("confidence"),
        "confidence_breakdown": res.get("confidence_breakdown"),
        "verification_status": ver.get("status"),
        "unsupported_specifics": ver.get("unsupported_specifics"),
        "answer_preview": ans[:500],
        "answer": ans,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def agg(rs: list[dict[str, Any]]) -> dict[str, Any]:
        rec = [r["retrieval_recall"] for r in rs if r["retrieval_recall"] is not None]
        cpg = [r["citation_precision_gold"] / 100 for r in rs if r["citation_precision_gold"] is not None]
        cpr = [r["citation_precision_raw_supported"] / 100 for r in rs if r["citation_precision_raw_supported"] is not None]
        conf = [r["confidence"] for r in rs]
        return {
            "n": len(rs),
            "retrieval_recall_pct": pct(rec),
            "citation_precision_gold_pct": pct(cpg),
            "citation_precision_raw_supported_pct": pct(cpr),
            "answer_correct_pct": pct([1.0 if r["answer_correct"] else 0.0 for r in rs]),
            "hallucination_rate_pct": pct([1.0 if r["hallucinated"] else 0.0 for r in rs]),
            "refusal_accuracy_pct": pct([1.0 if r["refusal_correct"] else 0.0 for r in rs]),
            "claims_total": sum(r["n_claims"] for r in rs),
            "claim_quotes_exact_in_raw_pdf_pct": pct([1.0 if c["raw_pdf_exact"] else 0.0 for r in rs for c in r["claims"]]),
            "claim_quotes_supported_in_raw_pdf_pct": pct([1.0 if c["raw_pdf_ok"] else 0.0 for r in rs for c in r["claims"]]),
            "claims_removed_by_verifier": sum(r["removed_claims"] for r in rs),
            "claims_judged_as_equation_fragments": sum(1 for r in rs for c in r["claims"] if c["equation_fragment"]),
            "confidence_counts": {c: conf.count(c) for c in sorted(set(map(str, conf)))},
        }
    out = {"overall": agg(rows)}
    for cat in sorted({r["category"] for r in rows}):
        out[cat] = agg([r for r in rows if r["category"] == cat])
    return out


def main() -> None:
    tag = sys.argv[sys.argv.index("--tag") + 1] if "--tag" in sys.argv else "run"
    only = set(sys.argv[sys.argv.index("--only") + 1].split(",")) if "--only" in sys.argv else None
    data = json.loads((EVAL_DIR / "reliability_eval_dataset.json").read_text(encoding="utf-8"))
    items = [i for i in data["items"] if not only or i["id"] in only]
    resolve_gold(items)
    missing = [i["id"] for i in items if i["gold_patterns"] and not i["gold_pages"]]
    if missing:
        raise SystemExit(f"gold pages unresolved: {missing}")

    from app.rag.pipeline import answer_question

    raw = RawPdf()
    rows = []
    t_all = time.time()
    for it in items:
        t0 = time.perf_counter()
        res = answer_question(it["question"], top_k=8)
        if res.get("llm_unavailable"):  # upstream outage: retry once after a pause
            time.sleep(20)
            res = answer_question(it["question"], top_k=8)
        row = evaluate(it, res, raw)
        row["latency_s"] = round(time.perf_counter() - t0, 1)
        rows.append(row)
        print(f"[{tag}] {row['id']:<4} {row['category']:<18} correct={row['answer_correct']!s:<5} "
              f"halluc={row['hallucinated']!s:<5} abst={row['abstained']!s:<5} rec={row['retrieval_recall']} "
              f"conf={row['confidence']} {row['hallucination_reasons']} {row['latency_s']}s", flush=True)
    out = {
        "tag": tag,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_s": round(time.time() - t_all, 1),
        "llm_unavailable_rows": [r["id"] for r in rows if r["llm_unavailable"]],
        "summary": summarize(rows),
        "rows": rows,
    }
    path = EVAL_DIR / f"reliability_eval_{tag}.json"
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out["summary"]["overall"], indent=1))
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
