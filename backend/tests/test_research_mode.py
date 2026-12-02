"""Research Mode (Compare Chapters / Theme Investigator) execution-pipeline tests.

These cover the paths that previously failed silently or as an HTTP 500:
* an unparseable LLM reply must degrade to labelled retrieval output, never a 500;
* the no-evidence branches must use the keys the UI actually reads;
* the happy path must carry verified citations and PDF page references through to the response.

They stub the LLM and the retriever, so they run without network access or model loads.
"""
from __future__ import annotations

import pytest

from app.rag.llm import LLMUnavailableError


def _chunk(cid: str, chapter_id: str, number: int, page: int, text: str) -> dict:
    return {
        "chunk_id": cid,
        "chapter_id": chapter_id,
        "chapter_number": number,
        "chapter_title": f"Chapter {number}",
        "section": f"{number}.1 Section",
        "pdf_page": page,
        "book_page": str(page - 11),
        "text": text,
        "rerank_score": 1.5,
    }


PASSAGE = (
    "The objective lens provides the final, and largest, demagnification step. It is the "
    "aberrations of this lens that dominate the optical system."
)


class _StubRetriever:
    """Returns one fixed passage per chapter, enough to exercise the service."""

    def __init__(self, hits_per_call: int = 1, empty: bool = False):
        self.empty = empty
        self.hits_per_call = hits_per_call
        self.manifest = {
            "chapters": [
                {"id": f"ch-{n}", "number": n, "title": f"Chapter {n}"} for n in range(1, 19)
            ]
        }
        self.page_map = {102: {"text": PASSAGE}, 120: {"text": PASSAGE}}
        self.calls: list[dict] = []

    def retrieve(self, query, chapter_id=None, top_k=6, **kwargs):
        self.calls.append({"query": query, "chapter_id": chapter_id, "top_k": top_k})
        if self.empty:
            return []
        if chapter_id is None:
            return [
                _chunk(f"chunk_{n:05d}", f"ch-{n}", n, 100 + n, PASSAGE)
                for n in range(1, self.hits_per_call + 1)
            ]
        n = int(chapter_id.split("-")[1])
        return [_chunk(f"chunk_{n:05d}", chapter_id, n, 102 if n == 2 else 100 + n, PASSAGE)]


@pytest.fixture
def service(monkeypatch):
    import app.services.intelligence_service as mod

    svc = mod.IntelligenceService()
    return svc, mod


def _patch(mod, monkeypatch, retriever, llm):
    monkeypatch.setattr(mod, "get_retriever", lambda: retriever)
    monkeypatch.setattr(mod, "call_gemini_json", llm)


# ---------------- Compare Chapters ---------------- #
def test_compare_happy_path_returns_verified_citations(service, monkeypatch):
    svc, mod = service
    retriever = _StubRetriever()

    def fake_llm(sys_p, user_p, temperature=0.1):
        return (
            {
                "has_sufficient_evidence": True,
                "synthesis": "Probe formation is limited by objective-lens aberrations (Ch. 2, PDF p.102).",
                "chapter_perspectives": [
                    {
                        "chapter_id": "ch-2",
                        "focus": "Wave optics of probe formation",
                        "key_findings": ["The objective lens dominates the optical system."],
                        "chunk_id": "chunk_00002",
                        "pdf_page": 102,
                        "verbatim_quote": "It is the aberrations of this lens that dominate the optical system.",
                    }
                ],
                "agreements": ["Aberrations limit resolution."],
                "differences_or_tensions": ["Ch.1 is historical, Ch.2 is analytical."],
                "claims": [
                    {
                        "statement": "The objective lens aberrations dominate.",
                        "chunk_id": "chunk_00002",
                        "pdf_page": 102,
                        "verbatim_quote": "It is the aberrations of this lens that dominate the optical system.",
                    }
                ],
            },
            "stub-model",
        )

    _patch(mod, monkeypatch, retriever, fake_llm)
    out = svc.compare_chapters("probe formation and aberrations", ["ch-1", "ch-2"])

    assert out["has_sufficient_evidence"] is True
    # One retrieval per selected chapter, each filtered to that chapter.
    assert [c["chapter_id"] for c in retriever.calls] == ["ch-1", "ch-2"]
    assert out["chapter_perspectives"][0]["quote_verified"] is True
    assert out["chapter_perspectives"][0]["evidence_verified"] is True
    assert out["chapter_perspectives"][0]["pdf_page"] == 102
    assert out["citations"] and out["citations"][0]["pdf_page"] == 102
    assert len(out["evidence_passages"]) == 2


def test_compare_unparseable_llm_json_degrades_instead_of_500(service, monkeypatch):
    """call_gemini_json raises RuntimeError after three unparseable replies. That used to escape
    the route as an HTTP 500 and the UI showed only "Internal Server Error"."""
    svc, mod = service

    def boom(sys_p, user_p, temperature=0.1):
        raise RuntimeError("Failed to parse Gemini JSON after 3 attempts: Expecting value")

    _patch(mod, monkeypatch, _StubRetriever(), boom)
    out = svc.compare_chapters("probe formation", ["ch-1", "ch-2"])

    assert out["llm_unavailable"] is True
    assert out["has_sufficient_evidence"] is False
    assert "could not be parsed" in out["synthesis"]
    assert out["model_used"] == "extractive_fallback"
    # The retrieved textbook evidence is still returned.
    assert len(out["evidence_passages"]) == 2


def test_compare_llm_unavailable_degrades(service, monkeypatch):
    svc, mod = service

    def boom(sys_p, user_p, temperature=0.1):
        raise LLMUnavailableError("no keys")

    _patch(mod, monkeypatch, _StubRetriever(), boom)
    out = svc.compare_chapters("probe formation", ["ch-1", "ch-2"])
    assert out["llm_unavailable"] is True
    assert "currently unavailable" in out["synthesis"]
    assert len(out["evidence_passages"]) == 2


def test_compare_no_evidence_uses_the_keys_the_ui_reads(service, monkeypatch):
    """The old branch returned summary/comparisons/tensions_or_differences, which the UI does not
    read, so an empty retrieval rendered as a blank result card."""
    svc, mod = service

    def never(sys_p, user_p, temperature=0.1):  # pragma: no cover - must not be reached
        raise AssertionError("the LLM must not be called when there is no evidence")

    _patch(mod, monkeypatch, _StubRetriever(empty=True), never)
    out = svc.compare_chapters("unrelated topic", ["ch-1", "ch-2"])

    assert out["has_sufficient_evidence"] is False
    assert "synthesis" in out and out["synthesis"]
    assert out["chapter_perspectives"] == []
    assert out["differences_or_tensions"] == []


def test_compare_rejects_too_few_valid_chapters(service, monkeypatch):
    svc, mod = service
    _patch(mod, monkeypatch, _StubRetriever(), lambda *a, **k: ({}, "x"))
    with pytest.raises(ValueError):
        svc.compare_chapters("topic", ["ch-1", "ch-999"])


def test_compare_coerces_object_list_items_to_strings(service, monkeypatch):
    """Observed live: the model returned key_findings as [{"statement": ...}]. React cannot render
    an object as a child, so the exception tore down the whole page and the app went blank after a
    successful request. Every list the UI renders as text must contain strings only."""
    svc, mod = service

    def fake_llm(sys_p, user_p, temperature=0.1):
        return (
            {
                "has_sufficient_evidence": True,
                "synthesis": "Synthesis text.",
                "chapter_perspectives": [
                    {
                        "chapter_id": "ch-2",
                        "focus": "Probe formation",
                        "key_findings": [
                            {"statement": "The objective lens dominates."},
                            "A plain string finding.",
                            {"text": "Another shape."},
                            None,
                        ],
                        "chunk_id": "chunk_00002",
                        "pdf_page": 102,
                        "verbatim_quote": "It is the aberrations of this lens that dominate the optical system.",
                    }
                ],
                "agreements": [{"statement": "Agreement as an object."}],
                "differences_or_tensions": [{"statement": "Difference as an object."}],
                "claims": [],
            },
            "stub-model",
        )

    _patch(mod, monkeypatch, _StubRetriever(), fake_llm)
    out = svc.compare_chapters("probe formation", ["ch-1", "ch-2"])

    findings = out["chapter_perspectives"][0]["key_findings"]
    assert findings == [
        "The objective lens dominates.",
        "A plain string finding.",
        "Another shape.",
    ]
    assert all(isinstance(x, str) for x in out["agreements"])
    assert all(isinstance(x, str) for x in out["differences_or_tensions"])
    assert out["agreements"] == ["Agreement as an object."]


def test_compare_sanitizes_page_refs_inside_bullet_lists(service, monkeypatch):
    """Page refs were only checked in the synthesis, so a bullet could cite a page that was never
    retrieved (in practice the printed book page written as a PDF page)."""
    svc, mod = service

    def fake_llm(sys_p, user_p, temperature=0.1):
        return (
            {
                "has_sufficient_evidence": True,
                "synthesis": "Synthesis.",
                "chapter_perspectives": [
                    {
                        "chapter_id": "ch-2",
                        "focus": "Probe formation",
                        "key_findings": ["Aberrations dominate (Ch. 2, PDF p.102; PDF p.700)"],
                        "chunk_id": "chunk_00002",
                        "pdf_page": 102,
                        "verbatim_quote": "It is the aberrations of this lens that dominate the optical system.",
                    }
                ],
                "agreements": ["Shared point (PDF p.655)"],
                "differences_or_tensions": [],
                "claims": [],
            },
            "stub-model",
        )

    _patch(mod, monkeypatch, _StubRetriever(), fake_llm)
    out = svc.compare_chapters("probe formation", ["ch-1", "ch-2"])

    finding = out["chapter_perspectives"][0]["key_findings"][0]
    assert "102" in finding
    assert "9999" not in finding or "unverified" in finding
    assert 700 in out["unsupported_inline_page_refs"]
    assert 655 in out["unsupported_inline_page_refs"]


# ---------------- Theme Investigator ---------------- #
def test_theme_happy_path_distribution_and_citations(service, monkeypatch):
    svc, mod = service
    retriever = _StubRetriever(hits_per_call=4)

    def fake_llm(sys_p, user_p, temperature=0.1):
        return (
            {
                "has_sufficient_evidence": True,
                "executive_finding": "Aberration correction improves resolution (Ch. 2, PDF p.102).",
                "recurring_threads": ["Larger apertures (Ch. 2, PDF p.102)"],
                "contradictions_or_limits": ["Instabilities limited early correctors."],
                "claims": [
                    {
                        "statement": "The objective lens aberrations dominate.",
                        "chunk_id": "chunk_00002",
                        "pdf_page": 102,
                        "verbatim_quote": "It is the aberrations of this lens that dominate the optical system.",
                    }
                ],
            },
            "stub-model",
        )

    _patch(mod, monkeypatch, retriever, fake_llm)
    out = svc.investigate_theme("aberration correction and resolution")

    # One cross-chapter retrieval, unfiltered, with diversity requested.
    assert len(retriever.calls) == 1
    assert retriever.calls[0]["chapter_id"] is None
    assert out["has_sufficient_evidence"] is True
    assert len(out["chapter_distribution"]) == 4
    assert all(d["hits"] >= 1 and d["pages"] for d in out["chapter_distribution"])
    assert out["recurring_threads"]
    assert out["contradictions_or_limits"]
    assert out["citations"] and out["citations"][0]["pdf_page"] == 102


def test_theme_coerces_object_list_items_to_strings(service, monkeypatch):
    svc, mod = service

    def fake_llm(sys_p, user_p, temperature=0.1):
        return (
            {
                "has_sufficient_evidence": True,
                "executive_finding": "Finding.",
                "recurring_threads": [{"statement": "Thread as an object."}, "Thread as a string."],
                "contradictions_or_limits": [{"description": "Limit as an object."}],
                "claims": [],
            },
            "stub-model",
        )

    _patch(mod, monkeypatch, _StubRetriever(hits_per_call=2), fake_llm)
    out = svc.investigate_theme("aberration correction")

    assert out["recurring_threads"] == ["Thread as an object.", "Thread as a string."]
    assert out["contradictions_or_limits"] == ["Limit as an object."]


def test_theme_unparseable_llm_json_degrades_with_distribution(service, monkeypatch):
    svc, mod = service

    def boom(sys_p, user_p, temperature=0.1):
        raise RuntimeError("Failed to parse Gemini JSON after 3 attempts: Expecting value")

    _patch(mod, monkeypatch, _StubRetriever(hits_per_call=3), boom)
    out = svc.investigate_theme("aberration correction")

    assert out["llm_unavailable"] is True
    assert "could not be parsed" in out["executive_finding"]
    # Retrieval output survives, so the chart and the evidence panel still have data.
    assert len(out["chapter_distribution"]) == 3
    assert len(out["evidence_passages"]) == 3


def test_theme_no_evidence_uses_the_keys_the_ui_reads(service, monkeypatch):
    svc, mod = service

    def never(sys_p, user_p, temperature=0.1):  # pragma: no cover
        raise AssertionError("the LLM must not be called when there is no evidence")

    _patch(mod, monkeypatch, _StubRetriever(empty=True), never)
    out = svc.investigate_theme("nothing in this book")

    assert out["has_sufficient_evidence"] is False
    assert out["executive_finding"]
    assert out["recurring_threads"] == []
    assert out["chapter_distribution"] == []


# ---------------- Route-level ---------------- #
def test_research_routes_are_registered_with_expected_payloads(client):
    from app.main import app

    paths = set(app.openapi()["paths"])
    assert "/api/research/compare" in paths
    assert "/api/research/investigate" in paths

    # The frontend sends {topic, chapter_ids} and {theme}; a mismatched schema would 422 here.
    assert client.post("/api/research/compare", json={"topic": "EELS", "chapter_ids": ["ch-1", "ch-2"]}).status_code != 422
    assert client.post("/api/research/investigate", json={"theme": "EELS"}).status_code != 422
    assert client.post("/api/research/investigate", json={"query": "EELS"}).status_code == 422


def test_compare_route_maps_invalid_chapters_to_400(client):
    r = client.post("/api/research/compare", json={"topic": "EELS", "chapter_ids": ["ch-99", "ch-1"]})
    assert r.status_code == 400
    assert "two valid chapters" in r.json()["detail"]
