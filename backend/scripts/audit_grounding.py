"""Grounding audit for the pre-generated (LLM-written) study content.

Checks every item in chapter_intelligence.json, learn_bank.json, knowledge_graph.json and
visual_studio.json that carries a pdf_page:
  * is the page inside the claimed chapter?
  * do the item's distinctive terms actually occur on the cited page (or the page after,
    since a concept often continues across a page break)?
  * for quotations: is the quote verbatim on the cited page?

With --apply it writes a truthful `grounding` record onto every item, fixes quotation
`verified` flags, and re-anchors an item's page ONLY when the cited page has no support and a
page in the same chapter has clearly stronger support (the original page is preserved in
`grounding.original_pdf_page`). Nothing is deleted.

Usage:
  .venv\\Scripts\\python.exe scripts\\audit_grounding.py            # report only
  .venv\\Scripts\\python.exe scripts\\audit_grounding.py --apply    # annotate files
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import EVAL_DIR, PROCESSED_DIR  # noqa: E402
from app.rag.verifier import verify_verbatim_quote  # noqa: E402

STOP = set(
    """about above after again against also among because been before being below between both could
    does doing during each from further have having here into itself more most other over same should
    some such than that their them then there these they this those through under until very were what
    when where which while with would your using used book chapter which within shows shown show allows
    allow given gives provide provides based different important example examples between method
    methods approach technique techniques result results data image images figure""".split()
)

TEXT_FIELDS = ("name", "term", "title", "label", "argument", "front", "question", "topic", "modality")
DETAIL_FIELDS = ("explanation", "definition", "detail", "back", "summary", "grounded_answer", "explanation", "key_takeaway", "relationship", "signal_mechanism")


def tokens(text: str) -> list[str]:
    toks = re.findall(r"[a-zA-Z][a-zA-Z0-9\-]{3,}", text.lower())
    return [t for t in toks if t not in STOP]


def support_score(item: dict[str, Any], page_text_low: str) -> float:
    """Fraction of the item's distinctive terms (title-ish fields weighted x2) present on the page."""
    head = " ".join(str(item.get(f, "")) for f in TEXT_FIELDS)
    body = " ".join(str(item.get(f, "")) for f in DETAIL_FIELDS)
    ht = set(tokens(head))
    bt = set(tokens(body)) - ht
    if not ht and not bt:
        return 0.0
    hit_h = sum(1 for t in ht if t in page_text_low)
    hit_b = sum(1 for t in bt if t in page_text_low)
    return (2 * hit_h + hit_b) / (2 * len(ht) + len(bt))


class Auditor:
    def __init__(self) -> None:
        self.pages = {p["pdf_page"]: p for p in json.loads((PROCESSED_DIR / "pages.json").read_text(encoding="utf-8"))}
        man = json.loads((PROCESSED_DIR / "book_manifest.json").read_text(encoding="utf-8"))
        self.chapters = {c["id"]: c for c in man["chapters"]}
        self.by_number = {c["number"]: c for c in man["chapters"] if c["number"] is not None}
        self.low = {n: p["text"].lower() for n, p in self.pages.items()}
        self.rows: list[dict[str, Any]] = []

    def window(self, p: int) -> str:
        return self.low.get(p, "") + " " + self.low.get(p + 1, "")

    def check(self, source: str, item: dict[str, Any], ch: dict[str, Any] | None, apply: bool) -> None:
        p = item.get("pdf_page")
        if not isinstance(p, int) or p not in self.pages:
            row = {"source": source, "pdf_page": p, "in_chapter": False, "score": 0.0, "supported": False}
            self.rows.append(row)
            if apply:
                item["grounding"] = {"page_supported": False, "reason": "invalid page"}
            return
        in_ch = ch is None or ch["pdf_start_page"] <= p <= ch["pdf_end_page"]
        score = support_score(item, self.window(p))
        supported = in_ch and score >= 0.5
        best_p, best_s = p, score
        if not supported and ch is not None:
            for q in range(ch["pdf_start_page"], ch["pdf_end_page"] + 1):
                if self.pages[q]["section"].lower() == "references":
                    continue
                s = support_score(item, self.window(q))
                if s > best_s:
                    best_p, best_s = q, s
        reanchor = (not supported) and best_p != p and best_s >= 0.6 and best_s - score >= 0.2
        row = {
            "source": source,
            "pdf_page": p,
            "in_chapter": in_ch,
            "is_chapter_start": ch is not None and p == ch["pdf_start_page"],
            "score": round(score, 3),
            "supported": supported,
            "reanchor_to": best_p if reanchor else None,
            "reanchor_score": round(best_s, 3) if reanchor else None,
        }
        self.rows.append(row)
        if apply:
            g = {"page_supported": supported or reanchor, "term_support": round(best_s if reanchor else score, 3), "method": "term-overlap audit"}
            if reanchor:
                g.update({"original_pdf_page": p, "reanchored": True})
                item["pdf_page"] = best_p
                item["book_page"] = self.pages[best_p]["book_page"]
            item["grounding"] = g

    def check_quote(self, source: str, q: dict[str, Any], ch: dict[str, Any], apply: bool) -> None:
        quote = str(q.get("quote", ""))
        p = q.get("pdf_page")
        ok, exact = verify_verbatim_quote(quote, self.pages.get(p, {}).get("text", ""))
        found_p = p if ok else None
        if not ok:
            for alt in range(ch["pdf_start_page"], ch["pdf_end_page"] + 1):
                ok2, ex2 = verify_verbatim_quote(quote, self.pages[alt]["text"])
                if ok2:
                    found_p, exact, ok = alt, ex2, True
                    break
        self.rows.append({"source": source, "pdf_page": p, "quote_verbatim": ok, "found_on": found_p, "supported": ok and found_p == p})
        if apply:
            q["verified"] = bool(ok)
            if ok and found_p != p:
                q["grounding"] = {"original_pdf_page": p, "reanchored": True}
                q["pdf_page"] = found_p
                q["book_page"] = self.pages[found_p]["book_page"]
                q["quote"] = exact


def main() -> None:
    apply = "--apply" in sys.argv
    a = Auditor()

    ci_path = PROCESSED_DIR / "chapter_intelligence.json"
    ci = json.loads(ci_path.read_text(encoding="utf-8"))
    for c in ci:
        ch = a.chapters[c["chapter_id"]]
        for key in ("important_concepts", "key_arguments", "important_definitions", "examples_and_applications", "study_questions", "flashcards", "mcqs"):
            for it in c.get(key) or []:
                a.check(f"chapter_intelligence.{key}", it, ch, apply)
        for it in c.get("connections_to_other_chapters") or []:
            a.check("chapter_intelligence.connections_to_other_chapters", it, ch, apply)
        for q in c.get("important_quotations") or []:
            a.check_quote("chapter_intelligence.important_quotations", q, ch, apply)

    lb_path = PROCESSED_DIR / "learn_bank.json"
    lb = json.loads(lb_path.read_text(encoding="utf-8"))
    for key in ("flashcards", "quizzes"):
        for it in lb.get(key) or []:
            a.check(f"learn_bank.{key}", it, a.chapters.get(it["chapter_id"]), apply)

    kg_path = PROCESSED_DIR / "knowledge_graph.json"
    kg = json.loads(kg_path.read_text(encoding="utf-8"))
    for n in kg.get("nodes") or []:
        a.check("knowledge_graph.nodes", n, a.chapters.get(n.get("chapter_id")), apply)

    vs_path = PROCESSED_DIR / "visual_studio.json"
    vs = json.loads(vs_path.read_text(encoding="utf-8"))
    for d in vs.get("diagrams") or []:
        for st in d.get("steps") or []:
            a.check(f"visual_studio.{d.get('type')}.steps", st, a.by_number.get(st.get("chapter_number")), apply)
        for r in d.get("comparison_rows") or []:
            a.check("visual_studio.comparison_rows", r, a.by_number.get(r.get("chapter_number")), apply)

    # Summary
    summary: dict[str, Any] = {}
    for src in sorted({r["source"] for r in a.rows}):
        rs = [r for r in a.rows if r["source"] == src]
        summary[src] = {
            "items": len(rs),
            "page_supported": sum(1 for r in rs if r.get("supported")),
            "reanchorable": sum(1 for r in rs if r.get("reanchor_to")),
            "on_chapter_start_page": sum(1 for r in rs if r.get("is_chapter_start")),
            "outside_chapter": sum(1 for r in rs if r.get("in_chapter") is False),
            "quotes_not_verbatim": sum(1 for r in rs if r.get("quote_verbatim") is False),
        }
    tot = len(a.rows)
    sup = sum(1 for r in a.rows if r.get("supported"))
    print(json.dumps(summary, indent=1))
    print(f"TOTAL items {tot}; page-supported as cited {sup} ({100 * sup / tot:.1f}%); "
          f"re-anchorable {sum(1 for r in a.rows if r.get('reanchor_to'))}")
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    (EVAL_DIR / "grounding_audit.json").write_text(
        json.dumps({"summary": summary, "rows": a.rows, "applied": apply}, indent=1), encoding="utf-8"
    )
    if apply:
        for path, data in ((ci_path, ci), (lb_path, lb), (kg_path, kg), (vs_path, vs)):
            path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        print("Annotations written.")


if __name__ == "__main__":
    main()
