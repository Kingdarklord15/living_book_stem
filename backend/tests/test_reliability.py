"""Tests for the reliability layer: exact quotes, claim support, page references, scientific
specifics, sentence support, confidence calibration, widened retrieval and figure lookup."""
from __future__ import annotations

from typing import Any

import pytest

from app.rag import pipeline
from app.rag.evidence_check import (
    PdfText,
    calibrate_confidence,
    equation_symbol_support,
    extract_specifics,
    locate_exact_quote,
    sentence_support,
    specifics_support,
    validate_page_refs,
)
from app.rag.retriever import parse_figure_refs
from app.rag.verifier import verify_claims_and_citations, verify_verbatim_quote

BRIGHT = (
    "The crucial quantity is brightness B , which is defined as the current per unit area per unit solid angle "
    "subtended by the beam. Brightness is conserved in an optical system, and so knowledge of the brightness of "
    "the electron source allows calculation of the current."
)
KNOCK = (
    "The scanning transmission electron microscope (STEM) is now able to produce electron probes as small as 1 Å "
    "at 60 keV, a primary energy that is low enough to avoid direct knock-on damage in materials made of light atoms such as graphene."
)


def ch(cid: str, page: int, text: str, chapter: int = 2, book: str = "100") -> dict[str, Any]:
    return {
        "chunk_id": cid, "chapter_id": f"ch-{chapter}", "chapter_number": chapter, "chapter_title": "T",
        "section": "S", "pdf_page": page, "book_page": book, "text": text, "embed_text": text,
        "cross_encoder_logit": 5.0, "dense_similarity": 0.7, "rerank_score": 8.0,
    }


PAGE_MAP = {111: {"text": BRIGHT}, 618: {"text": KNOCK}}
CHUNKS = [ch("c111", 111, BRIGHT), ch("c618", 618, KNOCK, chapter=15, book="615")]


# ---------------- exact quotations ----------------
def test_exact_quote_ignores_whitespace_case_and_typography():
    assert locate_exact_quote("Brightness is conserved in an  optical system", BRIGHT)
    assert locate_exact_quote("brightness is CONSERVED in an optical system", BRIGHT)


def test_near_match_is_not_accepted_as_verbatim():
    """Regression: a >=92 % fuzzy match used to be reported as a verified quote."""
    near = "Brightness is always conserved in any optical system"
    assert locate_exact_quote(near, BRIGHT) is None
    assert verify_verbatim_quote(near, BRIGHT) == (False, "")


@pytest.mark.skipif(not PdfText.available(), reason="source PDF not present")
def test_quote_confirmed_against_raw_pdf():
    assert PdfText.contains(111, "defined as the current per unit area per unit solid angle subtended by the beam")
    assert not PdfText.contains(111, "defined as the voltage per unit area per unit solid angle subtended by the beam")
    assert PdfText.label(727) == "725"


# ---------------- claim verification ----------------
def claim(statement: str, cid: str, page: int, quote: str) -> dict[str, Any]:
    return {"statement": statement, "chunk_id": cid, "pdf_page": page, "verbatim_quote": quote}


def test_verbatim_claim_is_verified_and_pdf_checked():
    res = verify_claims_and_citations(
        [claim("Brightness is the current per unit area per unit solid angle.", "c111", 111,
               "defined as the current per unit area per unit solid angle subtended by the beam")],
        CHUNKS, PAGE_MAP)
    c = res["verified_claims"][0]
    assert c["quote_verified"] and c["support_level"] == "verified"
    assert res["supported_claims_count"] == 1


def test_quote_found_in_other_passage_moves_citation():
    res = verify_claims_and_citations(
        [claim("Probes of 1 Å are possible at 60 keV.", "c111", 111,
               "able to produce electron probes as small as 1 Å at 60 keV")],
        CHUNKS, PAGE_MAP)
    c = res["verified_claims"][0]
    assert c["pdf_page"] == 618 and c["quote_verified"]
    assert any("citation moved" in n for n in c["notes"])


def test_unsupported_number_with_fake_quote_is_removed():
    res = verify_claims_and_citations(
        [claim("The knock-on threshold of graphene is 86 keV.", "c618", 618,
               "The displacement threshold of carbon in graphene is 86 keV.")],
        CHUNKS, PAGE_MAP)
    assert res["verified_claims"] == []
    assert res["removed_claims"] and "86 keV" in res["removed_claims"][0]["details"]["unsupported_specifics"]


def test_claim_citing_unretrieved_page_is_removed():
    res = verify_claims_and_citations([claim("x is y and z.", "c999", 50, "something not in the book at all")], CHUNKS, PAGE_MAP)
    assert res["verified_claims"] == [] and res["removed_claims"][0]["reason"].startswith("cites a passage")


def test_paraphrased_quote_is_kept_only_as_partial_and_flagged():
    res = verify_claims_and_citations(
        [claim("Brightness is conserved in optical systems.", "c111", 111,
               "Brightness is always conserved in every optical system")],
        CHUNKS, PAGE_MAP)
    c = res["verified_claims"][0]
    assert c["quote_verified"] is False and c["support_level"] == "partial"
    assert c["support_type"] in {"near_verbatim_quote", "nearest_sentence_unverified_quote"}


# ---------------- scientific specifics & equations ----------------
def test_extract_specifics_ignores_page_and_figure_refs():
    sp = [s["text"] for s in extract_specifics("At 60 keV (Ch. 15, PDF p.618 / Book p.615), see Figure 15-1; SrTiO3 gave 30% in 1938 via HAADF.")]
    assert "60 keV" in sp and "SrTiO3" in sp and "30%" in sp and "1938" in sp and "HAADF" in sp
    assert not any(x in sp for x in ("618", "615", "15-1"))


def test_specifics_support_with_unit_aliases():
    res = specifics_support(extract_specifics("60 kV and 86 keV and 50-60 mrad"), KNOCK, KNOCK + " lower cut-off of 50–60 mr")
    assert "60 kV" in res["in_cited"]
    assert "86 keV" in res["unsupported"]
    assert any(s.startswith("50") for s in res["in_other_evidence"])


def test_acronym_matched_by_its_book_defined_long_form():
    """An answer writing "TDS" must not be flagged unsupported when the passage spells it out."""
    from app.rag.evidence_check import enrich_acronym_variants

    acronyms = {"TDS": ["thermal diffuse scattering"]}
    sp = enrich_acronym_variants(extract_specifics("The signal is dominated by TDS."), acronyms)
    res = specifics_support(sp, "", "the intensity is dominated by thermal diffuse scattering at high angles")
    assert res["unsupported"] == [] and "TDS" in res["in_other_evidence"]
    plain = specifics_support(extract_specifics("The signal is dominated by XYZQ."), "", "thermal diffuse scattering")
    assert plain["unsupported"] == ["XYZQ"]


def test_equation_symbols_missing_from_evidence_are_reported():
    r = equation_symbol_support("J = B π² α² d² / 4, with ψ the wavefunction", "the probe angle α and π appear here")
    assert r["missing"] == ["ψ"]


# ---------------- page references ----------------
LABELS = {104: "93", 111: "100", 618: "615"}


def test_fabricated_pdf_page_is_flagged():
    out, rep = validate_page_refs("As shown (Ch. 2, PDF p.999).", {104, 111}, LABELS.get, {"93": 104})
    assert "PDF p.999 [unverified page]" in out and rep["unsupported_pdf_pages"] == [999]


def test_wrong_printed_page_is_corrected_from_pdf_label():
    out, rep = validate_page_refs("(Ch. 2, PDF p.104 / Book p.92)", {104}, LABELS.get, {"93": 104})
    assert "PDF p.104 / Book p.93" in out and rep["corrected_book_pages"][0]["claimed_book_page"] == "92"


def test_book_only_reference_is_checked():
    out, rep = validate_page_refs("see Book p.700 and Book p.93", {104}, LABELS.get, {"93": 104})
    assert rep["unsupported_book_pages"] == ["700"] and "Book p.93 [unverified" not in out


def test_book_labels_are_attached_deterministically():
    txt = pipeline._attach_book_labels("(Ch. 15, PDF p.618) and PDF p.999 [unverified page]", LABELS.get)
    assert "PDF p.618 / Book p.615" in txt and "PDF p.999 [unverified page]" in txt


# ---------------- sentence support ----------------
def test_sentence_support_separates_book_from_general_knowledge():
    res = sentence_support(
        ["Brightness is defined as current per unit area per unit solid angle subtended by the beam.",
         "AlphaFold won the 2024 Nobel Prize in Chemistry for protein structure prediction."],
        [BRIGHT, KNOCK], embed=None)
    assert res[0]["supported"] is True and res[1]["supported"] is False


# ---------------- confidence ----------------
def _conf(**kw: Any) -> str:
    base = dict(top_relevance_logit=6.0, n_claims=4, n_verbatim=4, n_supported_claims=4, unsupported_specifics=0,
                unsupported_sentences=0, total_sentences=5, bad_page_refs=0, partial_answer=False, model_confidence="high")
    base.update(kw)
    return calibrate_confidence(**base)[0]


def test_confidence_high_only_with_full_verification():
    assert _conf() == "high"
    assert _conf(n_verbatim=3) != "high"
    assert _conf(unsupported_specifics=1) != "high"
    assert _conf(bad_page_refs=1) != "high"
    assert _conf(partial_answer=True) != "high"
    assert _conf(n_claims=1, n_verbatim=1, n_supported_claims=1) != "high"


def test_confidence_low_when_evidence_weak_and_model_cannot_raise_it():
    assert _conf(n_verbatim=0, n_supported_claims=0, unsupported_sentences=4, top_relevance_logit=-5) == "low"
    assert _conf(model_confidence="low") == "low"
    assert _conf(n_verbatim=0, n_supported_claims=0, unsupported_sentences=4, top_relevance_logit=-5, model_confidence="high") == "low"


# ---------------- figure refs ----------------
def test_parse_figure_refs():
    assert parse_figure_refs("Explain fig. 8.6 and Figure 16–3, also Fig 7-24") == ["Figure 8-6", "Figure 16-3", "Figure 7-24"]
    assert parse_figure_refs("No figure here, page 7-24 maybe") == []


# ---------------- pipeline: widen before refusing ----------------
class TwoPassRetriever:
    embed = None
    figure_map: dict[str, Any] = {}
    label_to_pdf = {"100": 111}
    manifest = {"figures": []}
    page_map = PAGE_MAP

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def retrieve(self, **kw: Any) -> list[dict[str, Any]]:
        self.calls.append(kw)
        if kw.get("top_k") == 12:  # widened pass finds the relevant passage
            return [CHUNKS[0]]
        weak = dict(CHUNKS[1], cross_encoder_logit=-9.0, dense_similarity=0.05, text="unrelated lattice fringes text")
        return [weak]

    def expand_terms(self, q: str) -> list[str]:
        return []

    def figure_evidence(self, ids: list[str], q: str) -> list[dict[str, Any]]:
        return []


def test_widened_retrieval_runs_before_refusing(monkeypatch):
    r = TwoPassRetriever()
    monkeypatch.setattr(pipeline, "get_retriever", lambda: r)
    payload = {
        "has_sufficient_evidence": True, "confidence": "high",
        "direct_answer": "Brightness is the current per unit area per unit solid angle (Ch. 2, PDF p.111).",
        "claims": [claim("Brightness is the current per unit area per unit solid angle.", "c111", 111,
                         "defined as the current per unit area per unit solid angle subtended by the beam")],
    }
    monkeypatch.setattr(pipeline, "call_gemini_json", lambda *a, **k: (payload, "stub"))
    res = pipeline.answer_question("Define brightness of the gun")
    assert res["has_sufficient_evidence"] is True
    assert "widened_before_generation" in res["verification"]["retrieval_passes"]
    assert "PDF p.111 / Book p.100" in res["answer"]


def test_page_named_in_question_is_not_penalised_as_fabrication(monkeypatch):
    r = TwoPassRetriever()
    monkeypatch.setattr(r, "retrieve", lambda **kw: list(CHUNKS))
    monkeypatch.setattr(pipeline, "get_retriever", lambda: r)
    payload = {
        "has_sufficient_evidence": True, "confidence": "high",
        "direct_answer": "No, it is not on PDF p.50; brightness is defined on PDF p.111.",
        "claims": [claim("Brightness is the current per unit area per unit solid angle.", "c111", 111,
                         "defined as the current per unit area per unit solid angle subtended by the beam")],
    }
    monkeypatch.setattr(pipeline, "call_gemini_json", lambda *a, **k: (payload, "stub"))
    res = pipeline.answer_question("Is brightness defined on page 50?")
    rep = res["verification"]["page_reference_report"]
    assert rep["unsupported_pdf_pages"] == [50] and rep["question_named_pages"] == [50]
    assert "PDF p.50 [unverified page]" in res["answer"]
    assert res["confidence_breakdown"]["bad_page_refs"] == 0


def test_unsupported_prose_is_reported_in_verification_notes(monkeypatch):
    r = TwoPassRetriever()
    monkeypatch.setattr(r, "retrieve", lambda **kw: list(CHUNKS))
    monkeypatch.setattr(pipeline, "get_retriever", lambda: r)
    payload = {
        "has_sufficient_evidence": True, "confidence": "high",
        "direct_answer": "Brightness is the current per unit area per unit solid angle subtended by the beam.",
        "detailed_explanation": "Modern cold field emission guns reach 10^9 A/cm2/sr and were invented by Crewe in 1968 at Chicago.",
        "claims": [claim("Brightness is the current per unit area per unit solid angle.", "c111", 111,
                         "defined as the current per unit area per unit solid angle subtended by the beam")],
    }
    monkeypatch.setattr(pipeline, "call_gemini_json", lambda *a, **k: (payload, "stub"))
    res = pipeline.answer_question("What is brightness?")
    v = res["verification"]
    assert v["unsupported_sentences"] and "1968" in v["unsupported_specifics"]
    assert "### Verification Notes" in res["answer"]
    assert res["confidence"] != "high"


# ---------------- real retriever (slow) ----------------
@pytest.mark.slow
def test_book_mined_acronyms_and_figure_lookup():
    from app.rag.retriever import get_retriever

    r = get_retriever()
    assert "thermal diffuse scattering" in r.acronyms.get("TDS", [])
    assert "principal component analysis" in r.acronyms.get("PCA", [])
    terms = r.expand_terms("How does TDS affect channelling in HAADF?")
    assert "thermal diffuse scattering" in terms and "channeling" in terms
    ev = r.figure_evidence(["Figure 7-24"], "What does Figure 7-24 illustrate?")
    assert ev and ev[0]["figure_role"] == "caption" and ev[0]["pdf_page"] == 328
    ev2 = r.figure_evidence(["Figure 1-1"], "What does Figure 1-1 show?")
    assert ev2[0]["pdf_page"] == 13


# ---------------- LLM JSON retry robustness ----------------
def test_json_retry_rotates_model_and_asks_for_repair(monkeypatch):
    import app.rag.llm as llm_mod

    seen: list[tuple[int, bool]] = []

    def fake_call(system_prompt, user_prompt, temperature=None, expect_json=False, model_offset=0):
        seen.append((model_offset, "could not be parsed as JSON" in user_prompt))
        if model_offset == 0:
            return "Sure! here you go: not json at all", "model-a"
        return '{"ok": true}', "model-b"

    monkeypatch.setattr(llm_mod, "call_gemini", fake_call)
    parsed, model = llm_mod.call_gemini_json("sys", "user")
    assert parsed == {"ok": True} and model == "model-b"
    assert seen[0] == (0, False) and seen[1] == (1, True)


def test_model_offset_rotates_the_fallback_chain(monkeypatch):
    import app.rag.llm as llm_mod

    tried: list[str] = []

    class Resp:
        status_code = 200

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}

    def fake_post(url, **kw):
        tried.append(url.rsplit("/", 1)[-1].split(":")[0])
        return Resp()

    monkeypatch.setattr(llm_mod, "GEMINI_MODELS", ["m1", "m2", "m3"])
    monkeypatch.setattr(llm_mod, "get_gemini_keys", lambda: ["k"])
    monkeypatch.setattr(llm_mod.httpx, "post", fake_post)
    llm_mod.call_gemini("s", "u", model_offset=1)
    assert tried[0] == "m2"
