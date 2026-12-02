from __future__ import annotations

import json
import logging
import time
from functools import lru_cache
from typing import Any

from ..config import EVAL_DIR, PROCESSED_DIR
from ..rag.llm import LLMUnavailableError, call_gemini_json
from ..rag.retriever import get_retriever
from ..rag.pipeline import sanitize_inline_page_refs
from ..rag.verifier import verify_claims_and_citations, verify_verbatim_quote

# Research Mode had no instrumentation at all: a failure anywhere between the request arriving
# and the answer rendering looked identical from the outside ("nothing happens"). These log
# lines mark every stage so a failure can be located from backend_*.log alone.
logger = logging.getLogger("living_book.research")


def _as_text_list(value: Any) -> list[str]:
    """Coerce a model-returned list into a list of plain strings.

    The schema asks for lists of strings, but the model sometimes returns objects
    (``[{"statement": "..."}]``). Those were passed straight through to the UI, where React
    refused to render an object as a child and tore down the whole page — a successful request
    ended in a blank screen. Normalise here so the contract the UI relies on always holds.
    """
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if isinstance(item, str):
            text = item
        elif isinstance(item, dict):
            # Take the first plausible text field, else a readable rendering of the object.
            text = next(
                (
                    str(item[k])
                    for k in ("statement", "text", "finding", "description", "content", "value")
                    if isinstance(item.get(k), str) and item[k].strip()
                ),
                "; ".join(f"{k}: {v}" for k, v in item.items() if isinstance(v, (str, int, float))),
            )
        elif item is None:
            continue
        else:
            text = str(item)
        text = text.strip()
        if text:
            out.append(text)
    return out


class IntelligenceService:
    def _load_json(self, filename: str, default: Any) -> Any:
        p = PROCESSED_DIR / filename
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
        return default

    def get_all_chapter_intelligence(self) -> list[dict[str, Any]]:
        return self._load_json("chapter_intelligence.json", [])

    def get_chapter_intelligence(self, chapter_id: str) -> dict[str, Any] | None:
        items = self.get_all_chapter_intelligence()
        return next((x for x in items if x["chapter_id"] == chapter_id), None)

    def get_knowledge_graph(self) -> dict[str, Any]:
        return self._load_json("knowledge_graph.json", {"nodes": [], "edges": [], "topics": []})

    def get_visual_studio(self) -> dict[str, Any]:
        return self._load_json("visual_studio.json", {"diagrams": []})

    def get_latest_evaluation(self) -> dict[str, Any]:
        """Return the independent gold-page evaluation (scripts/rag_eval.py).

        The legacy eval_results.json is no longer surfaced: its "citation accuracy" only checked
        that a cited page number existed in the book, which inflated the figure shown on the
        dashboard (see AUDIT_REPORT.md)."""
        p = EVAL_DIR / "rag_eval_results.json"
        if not p.exists():
            return {"status": "not_run_yet"}
        data = json.loads(p.read_text(encoding="utf-8"))
        return {
            "status": "ok",
            "source": "data/eval/rag_eval_results.json",
            "generated_at": data.get("generated_at"),
            "n_answerable": data.get("n_answerable"),
            "n_unanswerable": data.get("n_unanswerable"),
            "retrieval": (data.get("retrieval_summary") or {}).get("hybrid", {}),
            "e2e": data.get("e2e_summary"),
        }

    def compare_chapters(self, topic: str, chapter_ids: list[str]) -> dict[str, Any]:
        from .book_service import get_book_service

        t0 = time.monotonic()
        logger.info("compare_chapters: request received topic=%r chapter_ids=%s", topic[:120], chapter_ids)
        valid_ids = {c["id"] for c in get_book_service().manifest["chapters"] if c["number"] is not None}
        chapter_ids = [c for c in dict.fromkeys(chapter_ids) if c in valid_ids]
        if len(chapter_ids) < 2:
            logger.warning("compare_chapters: rejected, fewer than two valid chapter ids")
            raise ValueError("Select at least two valid chapters (ch-1 … ch-18) to compare.")
        retriever = get_retriever()
        logger.info("compare_chapters: retrieval started for %d chapters", len(chapter_ids[:4]))

        chapter_evidence: list[dict[str, Any]] = []
        all_chunks: list[dict[str, Any]] = []
        for cid in chapter_ids[:4]:
            hits = retriever.retrieve(query=topic, chapter_id=cid, top_k=4)
            all_chunks.extend(hits)
            ch_meta = next((c for c in retriever.manifest["chapters"] if c["id"] == cid), None)
            chapter_evidence.append(
                {
                    "chapter_id": cid,
                    "chapter_title": ch_meta["title"] if ch_meta else cid,
                    "chapter_number": ch_meta["number"] if ch_meta else None,
                    "passages": hits,
                }
            )

        logger.info(
            "compare_chapters: retrieval complete, %d passages in %.2fs",
            len(all_chunks),
            time.monotonic() - t0,
        )

        if not all_chunks:
            # The UI reads synthesis / chapter_perspectives / differences_or_tensions. The old keys
            # here (summary / comparisons / tensions_or_differences) matched nothing, so this branch
            # rendered as a blank result card with no explanation.
            logger.warning("compare_chapters: no passages retrieved for topic=%r", topic[:120])
            return {
                "topic": topic,
                "has_sufficient_evidence": False,
                "synthesis": "I could not find sufficient evidence for this comparison in the selected chapters.",
                "chapter_perspectives": [],
                "agreements": [],
                "differences_or_tensions": [],
                "citations": [],
                "evidence_passages": [],
                "model_used": "none",
            }

        prompt_parts = []
        for ce in chapter_evidence:
            label = f"Chapter {ce['chapter_number']}: {ce['chapter_title']}"
            prompt_parts.append(f"=== {label} ===")
            for p in ce["passages"]:
                prompt_parts.append(
                    f"[{p['chunk_id']} | PDF p.{p['pdf_page']} (Book p.{p['book_page']})]\n{p['text']}"
                )

        sys_p = """You are a rigorous scientific research assistant analyzing "Scanning Transmission Electron Microscopy: Imaging and Analysis" (Pennycook & Nellist, 2011).
Compare how the selected chapters treat the requested topic using ONLY the provided passages.
Never invent facts, page numbers, or quotes. If a chapter lacks relevant content, state that explicitly.
Return valid JSON:
{
  "has_sufficient_evidence": true | false,
  "synthesis": "Concise cross-chapter synthesis citing (Ch. X, PDF p.Y)",
  "chapter_perspectives": [
    {
      "chapter_id": "ch-2",
      "focus": "How this chapter approaches the topic",
      "key_findings": ["finding 1", "finding 2"],
      "chunk_id": "chunk_...",
      "pdf_page": 104,
      "verbatim_quote": "Exact verbatim sentence from the chunk"
    }
  ],
  "agreements": ["Shared principles or findings"],
  "differences_or_tensions": ["Distinct regimes, assumptions, limitations, or methodological differences"],
  "claims": [
    {
      "statement": "Claim from synthesis",
      "chunk_id": "chunk_...",
      "pdf_page": 104,
      "verbatim_quote": "Exact verbatim quote"
    }
  ]
}"""

        user_p = f"Investigation Topic: {topic}\n\n" + "\n\n".join(prompt_parts)
        try:
            logger.info("compare_chapters: LLM synthesis started (%d chars of evidence)", len(user_p))
            parsed, model_used = call_gemini_json(sys_p, user_p, temperature=0.1)
            logger.info("compare_chapters: LLM synthesis complete on %s", model_used)
            v_res = verify_claims_and_citations(parsed.get("claims") or [], all_chunks, retriever.page_map)
            # Verify each chapter perspective against the retrieved evidence. Previously these were
            # passed through unchecked, so a hallucinated chunk_id / pdf_page / quote was displayed.
            perspectives = []
            chunk_map = {c["chunk_id"]: c for c in all_chunks}
            for cp in parsed.get("chapter_perspectives") or []:
                if not isinstance(cp, dict):
                    continue
                # key_findings is rendered as list items. The model sometimes returns
                # [{"statement": "..."}] here, which crashed the whole React tree.
                cp["key_findings"] = _as_text_list(cp.get("key_findings"))
                cp["focus"] = str(cp.get("focus") or "")
                cobj = chunk_map.get(str(cp.get("chunk_id", "")))
                if cobj is None and isinstance(cp.get("pdf_page"), int):
                    cobj = next((c for c in all_chunks if c["pdf_page"] == cp["pdf_page"]), None)
                if cobj is None:
                    cp["evidence_verified"] = False
                    cp["pdf_page"] = None
                    cp["book_page"] = None
                    cp["verbatim_quote"] = ""
                    perspectives.append(cp)
                    continue
                ok_q, exact = verify_verbatim_quote(str(cp.get("verbatim_quote", "")), cobj["text"])
                if not ok_q:
                    ok_q, exact = verify_verbatim_quote(
                        str(cp.get("verbatim_quote", "")), retriever.page_map.get(cobj["pdf_page"], {}).get("text", "")
                    )
                cp.update(
                    {
                        "chunk_id": cobj["chunk_id"],
                        "pdf_page": cobj["pdf_page"],
                        "book_page": cobj["book_page"],
                        "chapter_id": cobj["chapter_id"],
                        "chapter_title": cobj["chapter_title"],
                        "chapter_number": cobj["chapter_number"],
                        "verbatim_quote": exact if ok_q else "",
                        "quote_verified": ok_q,
                        "evidence_verified": True,
                    }
                )
                perspectives.append(cp)

            allowed = {c["pdf_page"] for c in all_chunks}
            synthesis, bad_refs = sanitize_inline_page_refs(str(parsed.get("synthesis", "")), allowed)

            # Page references inside the bullet lists were never checked, only the ones in the
            # synthesis. The model routinely cites the printed book page as a PDF page there.
            def _sanitize_list(values: Any) -> list[str]:
                cleaned: list[str] = []
                for item in _as_text_list(values):
                    text, bad = sanitize_inline_page_refs(item, allowed)
                    bad_refs.extend(bad)
                    cleaned.append(text)
                return cleaned

            for cp in perspectives:
                cp["key_findings"] = _sanitize_list(cp.get("key_findings"))
            agreements = _sanitize_list(parsed.get("agreements"))
            differences = _sanitize_list(parsed.get("differences_or_tensions"))

            logger.info(
                "compare_chapters: done in %.2fs (%d perspectives, %d verified citations)",
                time.monotonic() - t0,
                len(perspectives),
                len(v_res["verified_citations"]),
            )
            return {
                "topic": topic,
                "has_sufficient_evidence": bool(parsed.get("has_sufficient_evidence", True)),
                "synthesis": synthesis,
                "unsupported_inline_page_refs": sorted(set(bad_refs)),
                "chapter_perspectives": perspectives,
                "agreements": agreements,
                "differences_or_tensions": differences,
                "citations": v_res["verified_citations"],
                "evidence_passages": [
                    {
                        "chunk_id": c["chunk_id"],
                        "chapter_id": c["chapter_id"],
                        "chapter_number": c["chapter_number"],
                        "chapter_title": c["chapter_title"],
                        "section": c["section"],
                        "pdf_page": c["pdf_page"],
                        "book_page": c["book_page"],
                        "text": c["text"],
                    }
                    for c in all_chunks
                ],
                "model_used": model_used,
            }
        except (LLMUnavailableError, RuntimeError) as exc:
            # RuntimeError is what call_gemini_json raises when three replies in a row cannot be
            # parsed as JSON. It used to escape the route as an HTTP 500, which the UI showed as
            # "Comparison failed: Internal Server Error" and nothing else. Degrade to the retrieved
            # passages instead, clearly labelled, so the user still gets textbook evidence.
            logger.error("compare_chapters: synthesis failed (%s: %s)", type(exc).__name__, exc)
            unavailable = isinstance(exc, LLMUnavailableError)
            return {
                "topic": topic,
                "has_sufficient_evidence": False,
                "llm_unavailable": True,
                "synthesis": (
                    "The AI synthesis model is currently unavailable. The passages below were "
                    "retrieved verbatim from each selected chapter; no comparison was generated."
                    if unavailable
                    else "The AI synthesis model returned a reply that could not be parsed three "
                    "times, so no comparison was generated. The passages below were retrieved "
                    "verbatim from each selected chapter. Running the comparison again usually "
                    "succeeds, because the retry switches to a different model."
                ),
                "chapter_perspectives": [],
                "agreements": [],
                "differences_or_tensions": [],
                "citations": [],
                "evidence_passages": [
                    {
                        "chunk_id": c["chunk_id"],
                        "chapter_id": c["chapter_id"],
                        "chapter_number": c["chapter_number"],
                        "chapter_title": c["chapter_title"],
                        "section": c["section"],
                        "pdf_page": c["pdf_page"],
                        "book_page": c["book_page"],
                        "text": c["text"],
                    }
                    for c in all_chunks
                ],
                "model_used": "extractive_fallback",
            }

    def investigate_theme(self, theme: str) -> dict[str, Any]:
        t0 = time.monotonic()
        logger.info("investigate_theme: request received theme=%r", theme[:120])
        retriever = get_retriever()
        logger.info("investigate_theme: retrieval started (top_k=12, cross-chapter)")
        hits = retriever.retrieve(query=theme, top_k=12, diverse_chapters=True)
        logger.info(
            "investigate_theme: retrieval complete, %d passages in %.2fs", len(hits), time.monotonic() - t0
        )
        if not hits:
            # The UI reads executive_finding / recurring_threads; the old "summary"/"structured_notes"
            # keys matched nothing, so this branch rendered as a blank result card.
            logger.warning("investigate_theme: no passages retrieved for theme=%r", theme[:120])
            return {
                "theme": theme,
                "has_sufficient_evidence": False,
                "executive_finding": "I could not find sufficient evidence for this theme in the book.",
                "recurring_threads": [],
                "contradictions_or_limits": [],
                "chapter_distribution": [],
                "citations": [],
                "evidence_passages": [],
                "model_used": "none",
            }

        ch_counts: dict[str, dict[str, Any]] = {}
        for h in hits:
            cid = h["chapter_id"]
            if cid not in ch_counts:
                ch_counts[cid] = {
                    "chapter_id": cid,
                    "chapter_number": h["chapter_number"],
                    "chapter_title": h["chapter_title"],
                    "hits": 0,
                    "pages": [],
                }
            ch_counts[cid]["hits"] += 1
            if h["pdf_page"] not in ch_counts[cid]["pages"]:
                ch_counts[cid]["pages"].append(h["pdf_page"])

        passages_text = "\n\n".join(
            f"[{h['chunk_id']} | Ch.{h['chapter_number']} {h['chapter_title']} | PDF p.{h['pdf_page']} (Book p.{h['book_page']})]\n{h['text']}"
            for h in hits[:10]
        )
        sys_p = """Synthesize a structured research note investigating the recurring theme across the provided STEM book passages.
Use ONLY the provided passages. Cite exact PDF pages and chapters.
Return valid JSON:
{
  "has_sufficient_evidence": true | false,
  "executive_finding": "Concise synthesis",
  "recurring_threads": ["Thread 1 with (Ch. X, PDF p.Y)", "Thread 2"],
  "contradictions_or_limits": ["Any methodological limitations or contrasting regimes noted in the passages"],
  "claims": [
    {"statement": "...", "chunk_id": "chunk_...", "pdf_page": 104, "verbatim_quote": "..."}
  ]
}"""
        try:
            logger.info("investigate_theme: LLM synthesis started (%d chars of evidence)", len(passages_text))
            parsed, model_used = call_gemini_json(sys_p, f"Theme: {theme}\n\n{passages_text}", temperature=0.1)
            logger.info("investigate_theme: LLM synthesis complete on %s", model_used)
            v_res = verify_claims_and_citations(parsed.get("claims") or [], hits, retriever.page_map)
            allowed = {h["pdf_page"] for h in hits[:10]}
            finding, bad1 = sanitize_inline_page_refs(str(parsed.get("executive_finding", "")), allowed)
            threads = []
            bad_refs = list(bad1)
            for t in _as_text_list(parsed.get("recurring_threads")):
                t2, b2 = sanitize_inline_page_refs(str(t), allowed)
                threads.append(t2)
                bad_refs.extend(b2)
            limits = []
            for c in _as_text_list(parsed.get("contradictions_or_limits")):
                c2, b3 = sanitize_inline_page_refs(c, allowed)
                limits.append(c2)
                bad_refs.extend(b3)
            logger.info(
                "investigate_theme: done in %.2fs (%d threads, %d verified citations)",
                time.monotonic() - t0,
                len(threads),
                len(v_res["verified_citations"]),
            )
            return {
                "theme": theme,
                "has_sufficient_evidence": bool(parsed.get("has_sufficient_evidence", True)),
                "executive_finding": finding,
                "recurring_threads": threads,
                "unsupported_inline_page_refs": sorted(set(bad_refs)),
                "contradictions_or_limits": limits,
                "chapter_distribution": sorted(ch_counts.values(), key=lambda x: x["hits"], reverse=True),
                "citations": v_res["verified_citations"],
                "evidence_passages": [
                    {
                        "chunk_id": h["chunk_id"],
                        "chapter_id": h["chapter_id"],
                        "chapter_number": h["chapter_number"],
                        "chapter_title": h["chapter_title"],
                        "section": h["section"],
                        "pdf_page": h["pdf_page"],
                        "book_page": h["book_page"],
                        "text": h["text"],
                    }
                    for h in hits
                ],
                "model_used": model_used,
            }
        except (LLMUnavailableError, RuntimeError) as exc:
            # See compare_chapters: an unparseable reply used to surface as an HTTP 500.
            logger.error("investigate_theme: synthesis failed (%s: %s)", type(exc).__name__, exc)
            unavailable = isinstance(exc, LLMUnavailableError)
            return {
                "theme": theme,
                "has_sufficient_evidence": False,
                "llm_unavailable": True,
                "executive_finding": (
                    "The AI synthesis model is currently unavailable. The chapter distribution and "
                    "passages below come directly from retrieval; no synthesis was generated."
                    if unavailable
                    else "The AI synthesis model returned a reply that could not be parsed three "
                    "times, so no synthesis was generated. The chapter distribution and passages "
                    "below come directly from retrieval. Running the investigation again usually "
                    "succeeds, because the retry switches to a different model."
                ),
                "recurring_threads": [],
                "contradictions_or_limits": [],
                "chapter_distribution": sorted(ch_counts.values(), key=lambda x: x["hits"], reverse=True),
                "citations": [],
                "evidence_passages": [
                    {
                        "chunk_id": h["chunk_id"],
                        "chapter_id": h["chapter_id"],
                        "chapter_number": h["chapter_number"],
                        "chapter_title": h["chapter_title"],
                        "section": h["section"],
                        "pdf_page": h["pdf_page"],
                        "book_page": h["book_page"],
                        "text": h["text"],
                    }
                    for h in hits
                ],
                "model_used": "extractive_fallback",
            }


@lru_cache(maxsize=1)
def get_intelligence_service() -> IntelligenceService:
    return IntelligenceService()
