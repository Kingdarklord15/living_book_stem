"""AI Book Companion answer pipeline.

Stages
  1. Retrieval: hybrid dense+BM25 → RRF → cross-encoder rerank (retriever.py), plus direct
     figure evidence (caption + discussing passages) when the question names a figure.
  2. Relevance gate. If evidence looks irrelevant, a WIDENED retrieval (no chapter filter,
     keyword query, book-mined term expansion, cross-chapter diversity, larger k) is tried before
     refusing. The same widening is tried once if the model reports insufficient evidence.
  3. Generation (Gemini, JSON with claims + verbatim quotes). The model writes only PDF page
     numbers; printed book pages are attached afterwards from the PDF's own page labels.
  4. Post-generation verification (verifier.py, evidence_check.py): exact quotes (+ raw PDF
     confirmation), claim support incl. numbers/units/formulas, sentence-level support of the
     prose, equation symbols, page-reference validation. Unsupported claims are removed.
  5. Confidence from evidence relevance, quote verification and claim/sentence support.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from .evidence_check import (
    PdfText,
    calibrate_confidence,
    enrich_acronym_variants,
    equation_symbol_support,
    extract_specifics,
    lexical_overlap,
    sentence_support,
    specifics_support,
    split_sentences,
    validate_page_refs,
)
from .llm import LLMUnavailableError, call_gemini_json
from .retriever import get_retriever, parse_figure_refs
from .verifier import verify_claims_and_citations

logger = logging.getLogger("living_book.pipeline")

INSUFFICIENT_EVIDENCE_MSG = "I could not find sufficient evidence for this answer in the book."
LLM_UNAVAILABLE_MSG = (
    "The AI answer generator is currently unavailable, so no synthesized answer was produced. "
    "Below are the most relevant passages retrieved verbatim from the book; read them directly "
    "via the page links."
)

# Inline references the model writes into prose, e.g. "(Ch. 2, PDF p.104)".
_INLINE_PDF_REF = re.compile(r"PDF\s*p(?:p|age)?\.?\s*(\d{1,3})", re.IGNORECASE)


def sanitize_inline_page_refs(text: str, allowed_pdf_pages: set[int]) -> tuple[str, list[int]]:
    """Flag inline 'PDF p.N' references that do not point at a page whose text was actually
    retrieved and shown to the model. Returns (text, unsupported_pages).
    (Kept for the Research Lab; the Ask-AI pipeline uses evidence_check.validate_page_refs.)"""
    bad: list[int] = []

    def _repl(m: re.Match[str]) -> str:
        page = int(m.group(1))
        if page in allowed_pdf_pages:
            return m.group(0)
        bad.append(page)
        return f"{m.group(0)} [unverified page]"

    return _INLINE_PDF_REF.sub(_repl, text), bad


SYSTEM_PROMPT = """You are the AI Book Companion for the authoritative textbook "Scanning Transmission Electron Microscopy: Imaging and Analysis" edited by Stephen J. Pennycook and Peter D. Nellist (Springer, 2011).

STRICT EVIDENCE GROUNDING RULES:
1. Answer ONLY using the provided Book Evidence Passages. Do NOT add facts, numbers, dates, equations or explanations from outside knowledge. If you use an analogy in "intuitive_explanation", it must not introduce any new factual content.
2. If the passages do NOT contain sufficient evidence to answer, or the topic is not covered in this book, set "has_sufficient_evidence": false and answer: "I could not find sufficient evidence for this answer in the book.".
   If the passages answer only PART of a multi-part question, set "has_sufficient_evidence": true, answer ONLY the supported part, and state in "uncertainty_note" exactly which part is not covered. Never fill the gap from outside knowledge.
3. FALSE PREMISES: if the question asserts something the passages contradict (e.g. that HAADF is a coherent phase-contrast technique, or that Scherzer proved round lenses can have negative Cs), set "has_sufficient_evidence": true when the passages contain the correct information, state the correction FIRST in "direct_answer", and repeat it in "misconception_correction". Never answer as if the false premise were true. If the question names a page number, check it against the passage headers and say if it is wrong.
4. PAGE NUMBERS: refer to pages ONLY as "PDF p.N" using a PDF page number that appears in a passage header. Never write printed "Book p." numbers (they are added automatically) and never invent a page.
5. FIGURES: passages marked [FIGURE CAPTION] / [FIGURE DISCUSSION] give the figure's caption and the text that discusses it. You cannot see the image itself. In "figure_explanation", separate what the caption states, what the surrounding text states, and anything you infer that is NOT explicitly stated.
6. Structure:
   - "direct_answer": immediate answer to the core question.
   - "intuitive_explanation": plain-language meaning grounded in the passages.
   - "detailed_explanation": technical mechanisms and reasoning from the passages with inline references like (Ch. 2, PDF p.104).
   - "equations_and_definitions": formulas exactly as they appear in the passages, every symbol defined; empty string if none.
7. Every factual claim in "claims" MUST cite a chunk_id and pdf_page from the passage headers, and "verbatim_quote" MUST be copied character-for-character from that passage (a full sentence or clause, not a paraphrase).

Return valid JSON:
{
  "has_sufficient_evidence": true | false,
  "confidence": "high" | "medium" | "low" | "insufficient",
  "direct_answer": "...",
  "intuitive_explanation": "...",
  "detailed_explanation": "... (Ch. 2, PDF p.104) ...",
  "equations_and_definitions": "",
  "misconception_correction": "",
  "figure_explanation": [
    {"figure_id": "Figure 8-6", "pdf_page": 367, "from_caption": "...", "from_text": "...", "inferred": "..."}
  ],
  "claims": [
    {"statement": "...", "chunk_id": "chunk_00123", "pdf_page": 104, "verbatim_quote": "exact sentence copied from that passage"}
  ],
  "uncertainty_note": ""
}"""

_QUESTION_WORDS = {
    "what", "how", "why", "when", "where", "which", "who", "whom", "does", "did", "do", "is", "are", "was", "were",
    "the", "a", "an", "and", "or", "of", "for", "with", "this", "that", "from", "explain", "describe", "compare",
    "between", "book", "chapter", "according", "please", "give", "tell", "me", "about", "in", "on", "to", "by",
    "can", "could", "would", "should", "it", "its", "be", "as", "at", "nellist", "pennycook", "exactly", "quote",
}


def _check_pre_generation_abstention(query: str, chunks: list[dict[str, Any]]) -> bool:
    """Return True if retrieved chunks are clearly irrelevant so we abstain immediately."""
    if not chunks:
        return True
    top_ce = max(c.get("cross_encoder_logit", -10.0) for c in chunks)
    top_dense = max(c.get("dense_similarity", 0.0) for c in chunks)
    q_terms = {w for w in re.findall(r"[a-zA-Z0-9]{3,}", query.lower()) if w not in _QUESTION_WORDS}
    combined_text = " ".join(c["text"].lower() for c in chunks[:5])
    term_hits = sum(1 for t in q_terms if t in combined_text)
    if top_ce < -6.0 and top_dense < 0.25 and term_hits == 0:
        return True
    if top_ce < -7.5 and term_hits <= 1:
        return True
    return False


def _keyword_query(question: str) -> str:
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-–,.()/]*", question)
    kept = [w.strip(".,()") for w in words if w.lower().strip(".,()?") not in _QUESTION_WORDS]
    return " ".join(w for w in kept if w)


def _merge(primary: list[dict[str, Any]], *others: list[dict[str, Any]], cap: int = 14) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for group in (primary, *others):
        for c in group:
            if c["chunk_id"] not in seen:
                seen.add(c["chunk_id"])
                out.append(c)
    return out[:cap]


def _widened_retrieval(retriever: Any, question: str, retrieval_query: str) -> list[dict[str, Any]]:
    """Second retrieval pass before giving up: no chapter filter, keyword-only query plus
    book-grounded term expansion, cross-chapter diversity and a larger candidate set."""
    kw = _keyword_query(retrieval_query) or retrieval_query
    expanded = f"{kw} {' '.join(retriever.expand_terms(question)[:6])}".strip()
    return retriever.retrieve(query=expanded, chapter_id=None, top_k=12, diverse_chapters=True)


def _extract_relevant_figures(
    chunks: list[dict[str, Any]],
    manifest: dict[str, Any],
    cited_pages: list[int] | None = None,
    requested: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Explicitly requested figures first, then figures printed on the pages the answer cites
    (or, with no citations, on the three best-ranked evidence pages)."""
    figs_all = manifest.get("figures", [])
    out = [f for fid in (requested or []) for f in figs_all if f["figure_id"] == fid]
    pages = list(dict.fromkeys(cited_pages or [c["pdf_page"] for c in chunks[:3]]))
    out += [f for p in pages for f in figs_all if f["pdf_page"] == p and f not in out]
    return out[:4]


def _passage_header(c: dict[str, Any]) -> str:
    ch_label = f"Chapter {c['chapter_number']}: {c['chapter_title']}" if c["chapter_number"] is not None else c["chapter_title"]
    role = ""
    if c.get("figure_role") == "caption":
        role = f" | [FIGURE CAPTION for {c['figure_id']}]"
    elif c.get("figure_role") == "discussion":
        role = f" | [FIGURE DISCUSSION of {c['figure_id']} (caption on PDF p.{c['figure_pdf_page']})]"
    return f"--- PASSAGE {c['chunk_id']} | {ch_label} | Section: {c['section']} | PDF p.{c['pdf_page']}{role} ---"


def _abstain(status: str, chunks: list[dict[str, Any]], model: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "answer": INSUFFICIENT_EVIDENCE_MSG,
        "intuitive_summary": "",
        "technical_answer": INSUFFICIENT_EVIDENCE_MSG,
        "has_sufficient_evidence": False,
        "confidence": "insufficient",
        "citations": [],
        "verified_claims": [],
        "evidence_passages": _format_evidence(chunks),
        "related_figures": [],
        "verification": {"status": status, "verified_claims": 0, "dropped_claims": 0, "quotes_verified": 0, **(extra or {})},
        "model_used": model,
    }


def _generate(question: str, mode: str, chunks: list[dict[str, Any]], history_block: str, selected_block: str) -> tuple[dict[str, Any], str]:
    passages = "\n\n".join(f"{_passage_header(c)}\n{c['text']}" for c in chunks)
    user_prompt = (
        f"{history_block}{selected_block}Mode: {mode}\nUser Question: {question}\n\nBook Evidence Passages:\n{passages}"
    )
    return call_gemini_json(SYSTEM_PROMPT, user_prompt, temperature=0.1)


def _attach_book_labels(text: str, label_of: Any) -> str:
    """'PDF p.N' → 'PDF p.N / Book p.L' using the PDF's own page label (only for verified refs)."""
    def repl(m: re.Match[str]) -> str:
        lbl = label_of(int(m.group(2)))
        return f"{m.group(0)} / Book p.{lbl}" if lbl and not lbl.startswith("fm-") else m.group(0)

    return re.sub(r"(PDF\s*p(?:p|age)?\.?\s*)(\d{1,3})(?!\d)(?!\s*(?:/\s*Book|\[unverified))", repl, text, flags=re.IGNORECASE)


def answer_question(
    question: str,
    chapter_id: str | None = None,
    mode: str = "intuitive_and_technical",
    history: list[dict[str, str]] | None = None,
    top_k: int = 8,
    selected_passage: str | None = None,
) -> dict[str, Any]:
    retriever = get_retriever()

    # ---- Stage 1: retrieval ------------------------------------------------------------
    retrieval_query = question.strip()
    if selected_passage:
        retrieval_query = f"{question.strip()} {selected_passage[:250]}"
    elif history:
        # Only anaphoric questions ("why does it ...", "elaborate on that") are follow-ups.
        q_words = set(re.findall(r"[a-z']+", question.lower()))
        is_followup = bool(q_words & {
            "this", "that", "these", "those", "it", "its", "they", "them", "their", "above",
            "previous", "same", "mentioned", "discussed", "elaborate", "continue", "further",
            "more", "else", "why", "how",
        }) and not (len(question.split()) > 6 and not q_words & {"this", "that", "it", "its", "they", "them", "these", "those", "above", "elaborate"})
        if is_followup:
            recent_user = [h["content"] for h in history if h.get("role") == "user"]
            if recent_user:
                retrieval_query = f"{recent_user[-1][:300]} {question}"

    diverse = bool(re.search(r"\b(compare|comparison|contrast|difference|across chapters|both|versus|vs)\b", question.lower()))
    fig_refs = parse_figure_refs(question)
    chunks = retriever.retrieve(query=retrieval_query, chapter_id=chapter_id, top_k=top_k, diverse_chapters=diverse)
    if fig_refs:
        chunks = _merge(retriever.figure_evidence(fig_refs, retrieval_query), chunks, cap=top_k + 4)
    passes = ["primary" + ("+figure_lookup" if fig_refs else "")]

    # ---- Stage 2: relevance gate, widening before refusal ------------------------------
    if _check_pre_generation_abstention(retrieval_query, chunks):
        wider = _widened_retrieval(retriever, question, retrieval_query)
        if wider and not _check_pre_generation_abstention(retrieval_query, wider):
            chunks = wider
            passes.append("widened_before_generation")
        else:
            return _abstain("abstained_low_relevance", (wider or chunks)[:4], "abstention_gate", {"retrieval_passes": passes + ["widened_no_relevant_evidence"]})

    history_block = ""
    if history:
        history_block = "Conversation History:\n" + "\n".join(f"{h['role'].upper()}: {h['content'][:400]}" for h in history[-4:]) + "\n\n"
    selected_block = f"User Highlighted Passage from Reader:\n\"\"\"{selected_passage[:1200]}\"\"\"\n\n" if selected_passage else ""

    # ---- Stage 3: generation -----------------------------------------------------------
    try:
        parsed, model_used = _generate(question, mode, chunks, history_block, selected_block)
        if not parsed.get("has_sufficient_evidence", False) and not any(p.startswith("widened") for p in passes):
            wider = _widened_retrieval(retriever, question, retrieval_query)
            known = {c["chunk_id"] for c in chunks}
            new = [c for c in wider if c["chunk_id"] not in known and c.get("cross_encoder_logit", -10.0) > 0.0]
            if len(new) >= 2:
                chunks = _merge(chunks[: max(4, top_k - len(new))], new, cap=14)
                passes.append("widened_after_model_refusal")
                parsed, model_used = _generate(question, mode, chunks, history_block, selected_block)
    except LLMUnavailableError as exc:
        logger.warning("LLM unavailable, returning extractive fallback: %s", exc)
        top_lines = []
        for c in chunks[:3]:
            ch_lbl = f"Ch. {c['chapter_number']}" if c["chapter_number"] is not None else c["chapter_title"]
            top_lines.append(f"> {c['text'][:600]}\n\n— {ch_lbl}, PDF p.{c['pdf_page']} / Book p.{c['book_page']}")
        return {
            "answer": LLM_UNAVAILABLE_MSG + "\n\n" + "\n\n".join(top_lines),
            "intuitive_summary": "",
            "technical_answer": "",
            "has_sufficient_evidence": False,
            "llm_unavailable": True,
            "confidence": "low",
            "citations": _format_citations_from_chunks(chunks[:3]),
            "verified_claims": [],
            "evidence_passages": _format_evidence(chunks),
            "related_figures": _extract_relevant_figures(chunks, retriever.manifest, requested=fig_refs),
            "verification": {"status": "extractive_fallback", "verified_claims": 0, "dropped_claims": 0, "quotes_verified": 0, "retrieval_passes": passes},
            "model_used": "extractive_fallback",
        }
    except Exception as exc:
        logger.exception("Malformed LLM response")
        return _abstain(f"parse_error:{type(exc).__name__}", chunks, "error")

    if not parsed.get("has_sufficient_evidence", False):
        return _abstain("abstained_by_llm", chunks, model_used, {"retrieval_passes": passes})

    # ---- Stage 4: post-generation verification -----------------------------------------
    v_res = verify_claims_and_citations(parsed.get("claims") or [], chunks, retriever.page_map, embed=retriever.embed)
    verified_claims, verified_citations = v_res["verified_claims"], v_res["verified_citations"]
    if not verified_claims:
        return _abstain("abstained_failed_verification", chunks, model_used, {
            "dropped_claims": v_res["dropped_claims"], "removed_claims": v_res["removed_claims"], "retrieval_passes": passes,
        })

    direct_ans = str(parsed.get("direct_answer", "")).strip()
    intuitive = str(parsed.get("intuitive_explanation") or parsed.get("intuitive_summary", "")).strip()
    technical = str(parsed.get("detailed_explanation") or parsed.get("technical_answer", "")).strip()
    equations = str(parsed.get("equations_and_definitions", "")).strip()
    if equations.lower() in {"none", "n/a", "empty"} or equations.lower().startswith("no specific mathematical formula"):
        equations = ""
    misconception = str(parsed.get("misconception_correction", "")).strip()
    uncertainty = str(parsed.get("uncertainty_note", "")).strip()

    evidence_texts = [c["text"] for c in chunks]
    evidence_all = "\n".join(evidence_texts)

    # Figure explanation: keep caption/text/inferred separate; check caption attribution
    figure_sections: list[str] = []
    fig_checks: list[dict[str, Any]] = []
    for fe in parsed.get("figure_explanation") or []:
        if not isinstance(fe, dict):
            continue
        fid = str(fe.get("figure_id", "")).replace("–", "-").strip()
        fig = retriever.figure_map.get(fid)
        if not fig:
            continue
        cap_ov = lexical_overlap(str(fe.get("from_caption", "")), fig["caption"]) if fe.get("from_caption") else None
        fig_checks.append({
            "figure_id": fid,
            "pdf_page": fig["pdf_page"],
            "book_page": fig["book_page"],
            "image_filename": fig.get("image_filename"),
            "caption": fig["caption"],
            "from_caption": str(fe.get("from_caption", "")).strip(),
            "caption_confirmed": (cap_ov or 0) >= 0.4 if fe.get("from_caption") else None,
            "from_text": str(fe.get("from_text", "")).strip(),
            "inferred": str(fe.get("inferred", "")).strip(),
            "caption_overlap": None if cap_ov is None else round(cap_ov, 3),
        })
        lines = [f"### {fid.replace('-', '–')} (PDF p.{fig['pdf_page']})"]
        if fe.get("from_caption"):
            flag = "" if (cap_ov or 0) >= 0.4 else " *(not confirmed by the caption text)*"
            lines.append(f"**Stated in the caption:** {fe['from_caption']}{flag}")
        if fe.get("from_text"):
            lines.append(f"**Stated in the surrounding text:** {fe['from_text']}")
        if fe.get("inferred"):
            lines.append(f"**Inferred, not stated in the book (the image itself is not analysed):** {fe['inferred']}")
        figure_sections.append("\n\n".join(lines))

    # Sentence-level support of the prose (general knowledge vs. textbook-supported)
    audited_sentences = split_sentences(" ".join([direct_ans, technical, misconception]))
    sent_support = sentence_support(audited_sentences, evidence_texts, retriever.embed)
    unsupported_sentences = [s["sentence"] for s in sent_support if not s["supported"]]

    # Scientific specifics (numbers, units, years, formulas, acronyms) in the prose
    prose_specifics = enrich_acronym_variants(
        extract_specifics(" ".join([direct_ans, technical, misconception, equations])), getattr(retriever, "acronyms", {})
    )
    spec_res = specifics_support(prose_specifics, "", evidence_all)
    unsupported_specifics = spec_res["unsupported"]
    eq_check = equation_symbol_support(equations, evidence_all) if equations else {"symbols": [], "missing": [], "ratio": None}

    parts = []
    if direct_ans:
        parts.append(f"### Direct Answer\n{direct_ans}")
    elif technical and not intuitive:
        parts.append(f"### Direct Answer\n{technical}")
    if misconception:
        parts.append(f"### Clarification on Premise / Misconceptions\n{misconception}")
    if intuitive:
        parts.append(f"### Intuitive Explanation\n{intuitive}")
    if technical and direct_ans:
        parts.append(f"### Detailed Technical Explanation\n{technical}")
    parts.extend(figure_sections)
    if equations:
        parts.append(f"### Equations & Definitions\n{equations}")
    if uncertainty:
        parts.append(f"### Note on Evidence Coverage\n{uncertainty}")
    notes = []
    if unsupported_sentences:
        notes.append("These statements could not be matched to the retrieved book passages and may reflect general knowledge rather than the textbook: "
                     + " ".join(f"“{s}”" for s in unsupported_sentences[:4]))
    if unsupported_specifics:
        notes.append("Values or terms not found in the retrieved passages: " + ", ".join(unsupported_specifics[:8]) + ".")
    if eq_check["missing"]:
        notes.append("Equation symbols not found in the retrieved text (check the Original PDF view): " + ", ".join(eq_check["missing"]) + ".")
    if v_res["removed_claims"]:
        notes.append(f"{len(v_res['removed_claims'])} claim(s) were removed because their citation could not be verified.")
    if notes:
        parts.append("### Verification Notes\n" + "\n".join(f"- {n}" for n in notes))
    combined_answer = "\n\n".join(parts) if parts else technical

    # Page references: validate model refs, correct printed pages, attach labels deterministically
    allowed_pages = {c["pdf_page"] for c in chunks}

    def label_of(p: int) -> str | None:
        return PdfText.label(p) or retriever.page_map.get(p, {}).get("book_page")

    combined_answer, page_report = validate_page_refs(combined_answer, allowed_pages, label_of, retriever.label_to_pdf)
    def fix_refs(t: str) -> str:
        return _attach_book_labels(validate_page_refs(t, allowed_pages, label_of, retriever.label_to_pdf)[0], label_of) if t else t

    technical, intuitive, direct_ans, misconception, equations = (
        fix_refs(technical), fix_refs(intuitive), fix_refs(direct_ans), fix_refs(misconception), fix_refs(equations)
    )
    for fc in fig_checks:
        fc["from_text"], fc["inferred"] = fix_refs(fc["from_text"]), fix_refs(fc["inferred"])
    verification_notes = [fix_refs(n) for n in notes]
    combined_answer = _attach_book_labels(combined_answer, label_of)
    # A page the USER named (e.g. "is it on page 50?") may be mentioned while rejecting it; it is
    # still marked [unverified page] in the text but is not counted as a fabricated reference.
    question_pages = {int(x) for x in re.findall(r"\b(?:page|p\.)\s*(\d{1,3})\b", question, re.IGNORECASE)}
    page_report["question_named_pages"] = sorted(question_pages)
    bad_ref_count = len([p for p in page_report["unsupported_pdf_pages"] if p not in question_pages]) + len(
        [b for b in page_report["unsupported_book_pages"] if not b.isdigit() or int(b) not in question_pages]
    )
    if bad_ref_count:
        logger.warning("Answer had unverifiable page refs: %s", page_report)

    # ---- Stage 5: confidence from evidence ---------------------------------------------
    cited_ids = {c["chunk_id"] for c in verified_citations}
    cited_chunks = [c for c in chunks if c["chunk_id"] in cited_ids]
    cited_logits = [c.get("cross_encoder_logit", -10.0) for c in cited_chunks]
    # Phrasing such as "Quote exactly the sentence in which…" depresses cross-encoder scores; also
    # score the cited passages against the keyword form of the question and keep the better one.
    kw = _keyword_query(question)
    if cited_chunks and kw and kw != question:
        try:
            kw_scores = retriever.reranker.predict([(kw, c["embed_text"]) for c in cited_chunks], show_progress_bar=False)
            cited_logits += [float(x) for x in kw_scores]
        except Exception:
            pass
    conf, conf_breakdown = calibrate_confidence(
        top_relevance_logit=max(cited_logits) if cited_logits else -10.0,
        n_claims=len(verified_claims),
        n_verbatim=v_res["quotes_verified_count"],
        n_supported_claims=v_res["supported_claims_count"],
        unsupported_specifics=len(unsupported_specifics) + sum(len(c["unsupported_specifics"]) for c in verified_claims),
        unsupported_sentences=len(unsupported_sentences),
        total_sentences=len(audited_sentences),
        bad_page_refs=bad_ref_count,
        partial_answer=bool(uncertainty),
        model_confidence=str(parsed.get("confidence", "medium")).lower(),
    )

    return {
        "answer": combined_answer,
        "direct_answer": direct_ans,
        "intuitive_summary": intuitive,
        "technical_answer": technical,
        "equations_and_definitions": equations,
        "misconception_correction": misconception,
        "uncertainty_note": uncertainty,
        "figure_explanations": fig_checks,
        "verification_notes": verification_notes,
        "has_sufficient_evidence": True,
        "confidence": conf,
        "confidence_breakdown": conf_breakdown,
        "citations": verified_citations,
        "verified_claims": verified_claims,
        "evidence_passages": _format_evidence(chunks),
        "related_figures": _extract_relevant_figures(
            chunks, retriever.manifest, [c["pdf_page"] for c in verified_citations], requested=fig_refs
        ),
        "verification": {
            "status": "verified",
            "verified_claims": len(verified_claims),
            "supported_claims": v_res["supported_claims_count"],
            "dropped_claims": v_res["dropped_claims"],
            "removed_claims": v_res["removed_claims"],
            "quotes_verified": v_res["quotes_verified_count"],
            "quotes_unverified": v_res["quotes_unverified_count"],
            "quotes_pdf_verified": sum(1 for c in verified_claims if c.get("pdf_verified")),
            "unsupported_inline_page_refs": page_report["unsupported_pdf_pages"],
            "page_reference_report": page_report,
            "unsupported_specifics": unsupported_specifics,
            "unsupported_sentences": unsupported_sentences,
            "sentence_support": sent_support,
            "equation_check": eq_check,
            "figure_checks": fig_checks,
            "figure_refs": fig_refs,
            "retrieval_passes": passes,
        },
        "model_used": model_used,
    }


def _format_evidence(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "chunk_id": c["chunk_id"],
            "chapter_id": c["chapter_id"],
            "chapter_number": c["chapter_number"],
            "chapter_title": c["chapter_title"],
            "section": c["section"],
            "pdf_page": c["pdf_page"],
            "book_page": c["book_page"],
            "text": c["text"],
            "rerank_score": c.get("rerank_score", 0.0),
            "cross_encoder_logit": c.get("cross_encoder_logit", 0.0),
            "dense_rank": c.get("dense_rank"),
            "bm25_rank": c.get("bm25_rank"),
            "figure_id": c.get("figure_id"),
            "figure_role": c.get("figure_role"),
        }
        for c in chunks
    ]


def _format_citations_from_chunks(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "chunk_id": c["chunk_id"],
            "chapter_id": c["chapter_id"],
            "chapter_number": c["chapter_number"],
            "chapter_title": c["chapter_title"],
            "section": c["section"],
            "pdf_page": c["pdf_page"],
            "book_page": c["book_page"],
            "supporting_passage": c["text"][:280],
            "rerank_score": c.get("rerank_score", 0.0),
        }
        for c in chunks
    ]
