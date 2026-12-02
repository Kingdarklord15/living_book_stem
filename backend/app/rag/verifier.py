"""Claim and citation verification.

A claim produced by the model is kept only if it can be tied to retrieved book text:

1. Its cited chunk must be one of the retrieved passages (else its PDF page must be).
2. Its quote is matched EXACTLY (whitespace/typography-insensitive) against the cited chunk, the
   cited page, and finally every other retrieved passage. If the quote is found in a different
   passage than the one cited, the citation is moved to where the text actually is.
3. The quote is confirmed against the ORIGINAL PDF text layer of that page (`pdf_verified`).
4. Scientific specifics in the statement (numbers with units, years, formulas, acronyms) must
   occur in the cited page or, failing that, somewhere in the evidence.
5. Statement-to-quote support is measured lexically and (if an embedder is supplied)
   semantically.

support_level:
  "verified"    exact quote + no unsupported specifics + adequate statement support
  "partial"     grounded in the cited passage but with a weaker signal (non-verbatim quote,
                weak paraphrase support, or a specific found only elsewhere in the evidence)
  "unsupported" none of the above; the claim and its citation are REMOVED and reported.
"""
from __future__ import annotations

import re
from typing import Any, Callable

from rapidfuzz import fuzz

from .evidence_check import (
    PdfText,
    extract_specifics,
    lexical_overlap,
    locate_exact_quote,
    specifics_support,
)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def verify_verbatim_quote(quote: str, source_text: str) -> tuple[bool, str]:
    """(True, exact_span) only if the quote occurs verbatim in source_text.

    Previously a ≥92 % fuzzy match was also returned as verified, together with a *different*
    sentence from the page. Near matches are now reported separately via `near_match`."""
    if not quote or len(quote.strip()) < 15:
        return False, ""
    span = locate_exact_quote(quote, source_text)
    return (True, span) if span else (False, "")


def near_match(quote: str, source_text: str, threshold: float = 92.0) -> str:
    """The source sentence that a non-verbatim quote most likely paraphrases (or '')."""
    if not quote or len(quote.strip()) < 15:
        return ""
    q = _norm(quote)
    best, best_score = "", 0.0
    for sent in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", source_text)):
        if len(sent) < 20:
            continue
        sc = fuzz.partial_ratio(q, sent.lower())
        if sc > best_score:
            best, best_score = sent, sc
    return best if best_score >= threshold else ""


def find_supporting_sentence(claim: str, chunk_text: str) -> str:
    """Return the exact verbatim sentence from chunk_text most relevant to claim."""
    s_clean = re.sub(r"\s+", " ", chunk_text).strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", s_clean) if len(s.strip()) > 20]
    if not sentences:
        return s_clean[:240]
    claim_tokens = set(re.findall(r"[a-zA-Z0-9]{3,}", claim.lower()))
    best = sentences[0]
    best_overlap = -1.0
    for sent in sentences:
        sent_tokens = set(re.findall(r"[a-zA-Z0-9]{3,}", sent.lower()))
        if not sent_tokens:
            continue
        overlap = len(claim_tokens & sent_tokens) / (len(claim_tokens) + 1e-6)
        fuzzy = fuzz.token_set_ratio(claim.lower(), sent.lower()) / 100.0
        score = 0.6 * overlap + 0.4 * fuzzy
        if score > best_overlap:
            best_overlap = score
            best = sent
    return best


def _cite_record(chunk: dict[str, Any]) -> dict[str, Any]:
    return {
        "chunk_id": chunk["chunk_id"],
        "chapter_id": chunk["chapter_id"],
        "chapter_number": chunk["chapter_number"],
        "chapter_title": chunk["chapter_title"],
        "section": chunk["section"],
        "pdf_page": chunk["pdf_page"],
        "book_page": chunk["book_page"],
    }


def verify_claims_and_citations(
    claims: list[dict[str, Any]],
    retrieved_chunks: list[dict[str, Any]],
    page_map: dict[int, dict[str, Any]],
    embed: Callable[[list[str]], Any] | None = None,
) -> dict[str, Any]:
    chunk_by_id = {c["chunk_id"]: c for c in retrieved_chunks}
    chunk_by_page: dict[int, list[dict[str, Any]]] = {}
    for c in retrieved_chunks:
        chunk_by_page.setdefault(c["pdf_page"], []).append(c)
    evidence_text = "\n".join(c["text"] for c in retrieved_chunks)

    kept: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []
    seen_cite_keys: set[tuple[int, str]] = set()

    for item in claims:
        if not isinstance(item, dict):
            continue
        statement = str(item.get("statement", "")).strip()
        if not statement:
            continue
        raw_quote = str(item.get("verbatim_quote", "")).strip()
        cid = str(item.get("chunk_id", "")).strip()
        claimed_page = item.get("pdf_page")
        notes: list[str] = []

        chunk = chunk_by_id.get(cid)
        if chunk is None and isinstance(claimed_page, int) and claimed_page in chunk_by_page:
            chunk = chunk_by_page[claimed_page][0]
            notes.append("chunk_id not among retrieved passages; matched by page")

        # --- exact quote: cited chunk → cited page → any retrieved passage -----------------
        span, where = None, None
        if chunk is not None:
            span = locate_exact_quote(raw_quote, chunk["text"]) if raw_quote else None
            where = "cited_passage" if span else None
            if not span and raw_quote:
                span = locate_exact_quote(raw_quote, page_map.get(chunk["pdf_page"], {}).get("text", ""))
                where = "cited_page" if span else None
        if not span and raw_quote:
            for other in retrieved_chunks:
                if other is chunk:
                    continue
                s2 = locate_exact_quote(raw_quote, other["text"])
                if s2:
                    if chunk is not None:
                        notes.append(f"citation moved from PDF p.{chunk['pdf_page']} to PDF p.{other['pdf_page']} where the quote is")
                    chunk, span, where = other, s2, "other_passage_reanchored"
                    break
        if chunk is None:
            removed.append({"statement": statement, "claimed_pdf_page": claimed_page, "reason": "cites a passage/page that was not retrieved"})
            continue
        if isinstance(claimed_page, int) and claimed_page != chunk["pdf_page"] and "citation moved" not in " ".join(notes):
            notes.append(f"model cited PDF p.{claimed_page}; passage is on PDF p.{chunk['pdf_page']}")

        page_text = page_map.get(chunk["pdf_page"], {}).get("text", "") or chunk["text"]
        quote_verified = bool(span)
        pdf_verified = PdfText.contains(chunk["pdf_page"], span) if span else False
        if quote_verified:
            shown_quote, support_type = span, "verbatim_quote"
        else:
            near = near_match(raw_quote, page_text)
            if near:
                shown_quote, support_type = near, "near_verbatim_quote"
            else:
                shown_quote, support_type = find_supporting_sentence(statement, chunk["text"]), "nearest_sentence_unverified_quote"

        # --- statement support -------------------------------------------------------------
        overlap = lexical_overlap(statement, page_text)
        quote_overlap = lexical_overlap(statement, shown_quote)
        sem = None
        if embed is not None:
            try:
                v = embed([statement, shown_quote])
                sem = float(v[0] @ v[1])
            except Exception:
                sem = None
        spec = specifics_support(extract_specifics(statement), page_text + " " + page_map.get(chunk["pdf_page"] + 1, {}).get("text", "")[:600], evidence_text)

        strong_support = quote_overlap >= 0.35 or (sem is not None and sem >= 0.6)
        weak_support = overlap >= 0.25 or (sem is not None and sem >= 0.45)
        if spec["unsupported"] and not quote_verified:
            level = "unsupported"
        elif quote_verified and not spec["unsupported"] and strong_support and not spec["in_other_evidence"]:
            level = "verified"
        elif (quote_verified or support_type == "near_verbatim_quote" or weak_support) and not (spec["unsupported"] and overlap < 0.25):
            level = "partial"
        else:
            level = "unsupported"

        record = {
            "statement": statement,
            **_cite_record(chunk),
            "verbatim_quote": shown_quote,
            "quote_verified": quote_verified,
            "pdf_verified": pdf_verified,
            "quote_location": where,
            "support_type": support_type,
            "support_level": level,
            "lexical_overlap": round(overlap, 3),
            "semantic_similarity": round(sem, 3) if sem is not None else None,
            "unsupported_specifics": spec["unsupported"],
            "specifics_only_in_other_passages": spec["in_other_evidence"],
            "notes": notes,
        }
        if level == "unsupported":
            removed.append({"statement": statement, "claimed_pdf_page": claimed_page, "reason": "not supported by the cited passage", "details": record})
            continue
        kept.append(record)

        ckey = (chunk["pdf_page"], chunk["chunk_id"])
        if ckey not in seen_cite_keys:
            seen_cite_keys.add(ckey)
            citations.append({
                **_cite_record(chunk),
                "supporting_passage": shown_quote,
                "quote_verified": quote_verified,
                "pdf_verified": pdf_verified,
                "support_level": level,
                "rerank_score": chunk.get("rerank_score", 0.0),
            })
        else:
            for vc in citations:
                if (vc["pdf_page"], vc["chunk_id"]) == ckey:
                    if quote_verified and not vc.get("quote_verified"):
                        vc.update({"quote_verified": True, "pdf_verified": pdf_verified, "supporting_passage": shown_quote})
                    if level == "verified":
                        vc["support_level"] = "verified"

    return {
        "verified_claims": kept,
        "verified_citations": citations,
        "removed_claims": removed,
        "quotes_verified_count": sum(1 for k in kept if k["quote_verified"]),
        "quotes_unverified_count": len(kept) - sum(1 for k in kept if k["quote_verified"]),
        "dropped_claims": max(0, len([c for c in claims if isinstance(c, dict) and str(c.get("statement", "")).strip()]) - len(kept)),
        "supported_claims_count": sum(1 for k in kept if k["support_level"] == "verified"),
    }
