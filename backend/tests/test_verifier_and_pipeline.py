"""Unit tests for citation verification and the answer pipeline (LLM and retriever stubbed)."""
from __future__ import annotations

from typing import Any

import pytest

from app.rag import pipeline
from app.rag.llm import LLMUnavailableError, _extract_json_block
from app.rag.verifier import verify_claims_and_citations, verify_verbatim_quote

PAGE_TEXT = (
    "Consider elastic scattering so that all the electron waves in the microscope have the same energy. "
    "Under these conditions, the propagation of the electrons is time reversible. "
    "The principle of reciprocity relates STEM and CTEM imaging."
)


def chunk(cid: str = "chunk_00001", page: int = 103, text: str = PAGE_TEXT, **kw: Any) -> dict[str, Any]:
    base = {
        "chunk_id": cid,
        "chapter_id": "ch-2",
        "chapter_number": 2,
        "chapter_title": "The Principles of STEM Imaging",
        "section": "2.2 The Principle of Reciprocity",
        "pdf_page": page,
        "book_page": "92",
        "text": text,
        "embed_text": text,
        "cross_encoder_logit": 5.0,
        "dense_similarity": 0.7,
        "rerank_score": 8.0,
    }
    base.update(kw)
    return base


PAGE_MAP = {103: {"text": PAGE_TEXT}}


# ---------------- verify_verbatim_quote ---------------- #
def test_quote_exact_match_ignoring_whitespace_and_case():
    ok, exact = verify_verbatim_quote("the propagation of the  electrons is time reversible", PAGE_TEXT)
    assert ok and exact.lower().startswith("the propagation")


def test_fabricated_quote_rejected():
    ok, _ = verify_verbatim_quote("HAADF imaging is a coherent phase contrast technique.", PAGE_TEXT)
    assert not ok


def test_short_quote_rejected():
    assert verify_verbatim_quote("reciprocity", PAGE_TEXT) == (False, "")


# ---------------- verify_claims_and_citations ---------------- #
def test_claim_with_real_quote_is_verified():
    claims = [{
        "statement": "Under elastic scattering the propagation of electrons is time reversible.",
        "chunk_id": "chunk_00001",
        "pdf_page": 103,
        "verbatim_quote": "Under these conditions, the propagation of the electrons is time reversible.",
    }]
    res = verify_claims_and_citations(claims, [chunk()], PAGE_MAP)
    assert res["quotes_verified_count"] == 1
    assert res["verified_claims"][0]["quote_verified"] is True
    assert res["verified_citations"][0]["pdf_page"] == 103


def test_claim_with_fabricated_quote_is_not_marked_verified():
    """Regression for B-03: quote_verified used to be hard-coded True."""
    claims = [{
        "statement": "Reciprocity relates STEM and CTEM imaging of electrons.",
        "chunk_id": "chunk_00001",
        "pdf_page": 103,
        "verbatim_quote": "Reciprocity was first proven experimentally by Crewe in 1970 using a cold FEG.",
    }]
    res = verify_claims_and_citations(claims, [chunk()], PAGE_MAP)
    assert res["quotes_verified_count"] == 0
    assert res["verified_claims"][0]["quote_verified"] is False
    assert res["verified_claims"][0]["support_type"] == "nearest_sentence_unverified_quote"
    assert res["verified_citations"][0]["quote_verified"] is False


def test_claim_citing_unretrieved_chunk_and_page_is_dropped():
    claims = [{"statement": "Something about page 999.", "chunk_id": "chunk_99999", "pdf_page": 999, "verbatim_quote": "x" * 30}]
    res = verify_claims_and_citations(claims, [chunk()], PAGE_MAP)
    assert res["verified_claims"] == [] and res["dropped_claims"] == 1


def test_off_topic_claim_is_dropped():
    claims = [{
        "statement": "Bitcoin mining difficulty adjusts every 2016 blocks according to network hashrate targets.",
        "chunk_id": "chunk_00001",
        "pdf_page": 103,
        "verbatim_quote": "",
    }]
    res = verify_claims_and_citations(claims, [chunk()], PAGE_MAP)
    assert res["verified_claims"] == []


# ---------------- inline page refs ---------------- #
def test_inline_page_refs_outside_evidence_are_flagged():
    text = "See (Ch. 2, PDF p.103 / Book p.92) and (Ch. 9, PDF p.412)."
    out, bad = pipeline.sanitize_inline_page_refs(text, {103})
    assert bad == [412]
    assert "PDF p.103 / Book" in out and "PDF p.412 [unverified page]" in out


# ---------------- JSON extraction ---------------- #
def test_extract_json_from_fenced_and_noisy_output():
    assert _extract_json_block('```json\n{"a": 1}\n```') == {"a": 1}
    assert _extract_json_block('Sure! {"a": [1,2]} trailing') == {"a": [1, 2]}
    with pytest.raises(Exception):
        _extract_json_block("no json here")


# ---------------- answer_question with stubs ---------------- #
class StubRetriever:
    embed = None  # verifier falls back to lexical support

    def __init__(self, chunks: list[dict[str, Any]]):
        self._chunks = chunks
        self.page_map = PAGE_MAP
        self.manifest = {"figures": []}
        self.figure_map: dict[str, Any] = {}
        self.label_to_pdf = {"92": 103}

    def retrieve(self, **kwargs: Any) -> list[dict[str, Any]]:
        return list(self._chunks)

    def expand_terms(self, query: str) -> list[str]:
        return []

    def figure_evidence(self, figure_ids: list[str], query: str) -> list[dict[str, Any]]:
        return []


@pytest.fixture
def stub(monkeypatch):
    def install(chunks, llm):
        monkeypatch.setattr(pipeline, "get_retriever", lambda: StubRetriever(chunks))
        monkeypatch.setattr(pipeline, "call_gemini_json", llm)

    return install


def test_abstains_when_nothing_retrieved(stub):
    stub([], lambda *a, **k: pytest.fail("LLM must not be called"))
    res = pipeline.answer_question("What is reciprocity?")
    assert res["has_sufficient_evidence"] is False
    assert res["citations"] == []
    assert res["verification"]["status"] == "abstained_low_relevance"


def test_abstains_on_irrelevant_evidence(stub):
    weak = chunk(cross_encoder_logit=-9.0, dense_similarity=0.05, text="Unrelated text about lattice fringes.")
    stub([weak], lambda *a, **k: pytest.fail("LLM must not be called"))
    res = pipeline.answer_question("Recipe for chocolate souffle?")
    assert res["has_sufficient_evidence"] is False


def test_llm_unavailable_fallback_is_honest(stub):
    def boom(*a, **k):
        raise LLMUnavailableError("All Gemini attempts failed: HTTP 503")

    stub([chunk()], boom)
    res = pipeline.answer_question("Explain reciprocity in STEM.")
    assert res["has_sufficient_evidence"] is False
    assert res["llm_unavailable"] is True
    assert res["verification"]["status"] == "extractive_fallback"
    assert "HTTP 503" not in res["answer"]  # no internal error leak
    assert "PDF p.103" in res["answer"]


def test_malformed_llm_output_abstains(stub):
    def bad(*a, **k):
        raise RuntimeError("Failed to parse Gemini JSON after 3 attempts")

    stub([chunk()], bad)
    res = pipeline.answer_question("Explain reciprocity in STEM.")
    assert res["has_sufficient_evidence"] is False
    assert res["verification"]["status"].startswith("parse_error")


def test_llm_says_insufficient_evidence(stub):
    stub([chunk()], lambda *a, **k: ({"has_sufficient_evidence": False}, "stub-model"))
    res = pipeline.answer_question("Explain reciprocity in STEM.")
    assert res["answer"] == pipeline.INSUFFICIENT_EVIDENCE_MSG


def test_all_claims_unverifiable_leads_to_abstention(stub):
    payload = {
        "has_sufficient_evidence": True,
        "confidence": "high",
        "direct_answer": "Made up.",
        "claims": [{"statement": "x", "chunk_id": "chunk_99999", "pdf_page": 500, "verbatim_quote": "nothing"}],
    }
    stub([chunk()], lambda *a, **k: (payload, "stub-model"))
    res = pipeline.answer_question("Explain reciprocity in STEM.")
    assert res["has_sufficient_evidence"] is False
    assert res["verification"]["status"] == "abstained_failed_verification"


def test_grounded_answer_with_bad_inline_ref_is_flagged_and_downgraded(stub):
    payload = {
        "has_sufficient_evidence": True,
        "confidence": "high",
        "direct_answer": "Electron propagation is time reversible (Ch. 2, PDF p.103).",
        "detailed_explanation": "This is also discussed on (Ch. 6, PDF p.270).",
        "claims": [{
            "statement": "Under elastic scattering the propagation of electrons is time reversible.",
            "chunk_id": "chunk_00001",
            "pdf_page": 103,
            "verbatim_quote": "Under these conditions, the propagation of the electrons is time reversible.",
        }],
    }
    stub([chunk()], lambda *a, **k: (payload, "stub-model"))
    res = pipeline.answer_question("Explain reciprocity in STEM.")
    assert res["has_sufficient_evidence"] is True
    assert res["verification"]["unsupported_inline_page_refs"] == [270]
    assert "PDF p.270 [unverified page]" in res["answer"]
    assert res["confidence"] == "medium"
    assert [c["pdf_page"] for c in res["citations"]] == [103]


def test_followup_detection_only_for_anaphoric_questions(stub, monkeypatch):
    seen: list[str] = []

    class Spy(StubRetriever):
        def retrieve(self, **kwargs: Any):
            if kwargs.get("top_k") != 12:  # ignore the widened second pass
                seen.append(kwargs["query"])
            return []

    monkeypatch.setattr(pipeline, "get_retriever", lambda: Spy([]))
    hist = [{"role": "user", "content": "Explain the Ronchigram"}, {"role": "assistant", "content": "..."}]
    pipeline.answer_question("What is ELNES?", history=hist)
    pipeline.answer_question("Why does it have a sweet spot?", history=hist)
    assert seen[0] == "What is ELNES?"
    assert seen[1].startswith("Explain the Ronchigram")


def test_related_figures_come_from_cited_pages():
    manifest = {"figures": [{"figure_id": "Figure 1-31", "pdf_page": 51}, {"figure_id": "Figure 15-1", "pdf_page": 618}]}
    chunks = [chunk(page=51), chunk(cid="c2", page=618)]
    figs = pipeline._extract_relevant_figures(chunks, manifest, cited_pages=[618])
    assert [f["figure_id"] for f in figs] == ["Figure 15-1"]
