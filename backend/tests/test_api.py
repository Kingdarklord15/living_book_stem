"""API integration tests (FastAPI TestClient + throw-away SQLite DB; no LLM calls)."""
from __future__ import annotations

import json
from typing import Any

import pytest


# ---------------- Book & reader ---------------- #
def test_health_and_manifest(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["total_pages"] == 764 and h["total_chapters"] == 18
    m = client.get("/api/book/manifest").json()
    assert m["book"]["editors"] == ["Stephen J. Pennycook", "Peter D. Nellist"]
    assert m["stats"]["total_figures"] == len(m["figures"])


def test_page_endpoint_and_bounds(client):
    p = client.get("/api/book/pages/127").json()
    assert p["pdf_page"] == 127 and p["book_page"] == "117" and p["chapter_id"] == "ch-3"
    assert client.get("/api/book/pages/0").status_code == 404
    assert client.get("/api/book/pages/765").status_code == 404
    assert client.get("/api/book/pages/abc").status_code == 422


def test_page_image(client):
    r = client.get("/api/book/page-image/12")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content[:4] == b"\x89PNG"
    assert client.get("/api/book/page-image/0").status_code == 404
    assert client.get("/api/book/page-image/765").status_code == 404
    assert client.get("/api/book/page-image/12?zoom=10").status_code == 422


def test_search(client):
    r = client.get("/api/book/search", params={"q": "Ronchigram"}).json()
    assert r["count"] > 0 and all("Ronchigram".lower() in x["snippet"].lower() for x in r["results"][:5])
    assert client.get("/api/book/search", params={"q": ""}).status_code == 422
    assert client.get("/api/book/search", params={"q": "x"}).status_code == 422
    # Regex metacharacters are treated literally (no 500)
    assert client.get("/api/book/search", params={"q": "C3,0 (["}).status_code == 200
    r2 = client.get("/api/book/search", params={"q": "zzqqxxnotaword"}).json()
    assert r2["count"] == 0


def test_figures_are_served_and_traversal_blocked(client):
    figs = client.get("/api/book/figures", params={"chapter_id": "ch-2"}).json()
    with_img = [f for f in figs if f.get("image_filename")]
    assert with_img
    assert client.get(f"/figures/{with_img[0]['image_filename']}").status_code == 200
    for bad in ("/figures/../pages.json", "/figures/..%2Fpages.json", "/figures/..%2F..%2Fdb%2Fliving_book.db"):
        assert client.get(bad).status_code == 404


# ---------------- Library persistence ---------------- #
def test_notes_crud_and_persistence(client):
    created = client.post("/api/library/notes", json={"title": "Reciprocity", "content": "STEM BF ~ CTEM", "pdf_page": 103, "book_page": "92"}).json()
    nid = created["id"]
    upd = client.put(f"/api/library/notes/{nid}", json={"content": "Edited <script>alert(1)</script>"}).json()
    assert upd["title"] == "Reciprocity" and upd["content"].startswith("Edited")
    notes = client.get("/api/library/notes").json()
    assert any(n["id"] == nid and n["content"] == upd["content"] for n in notes)  # stored verbatim, rendered as text by React
    assert client.put("/api/library/notes/999999", json={"title": "x"}).status_code == 404
    assert client.post("/api/library/notes", json={"title": "", "content": "x"}).status_code == 422
    assert client.post("/api/library/notes", json={"title": "t", "content": "x", "pdf_page": 9999}).status_code == 422
    assert client.delete(f"/api/library/notes/{nid}").status_code == 200
    assert all(n["id"] != nid for n in client.get("/api/library/notes").json())


def test_notes_sql_injection_is_inert(client):
    evil = "x'); DROP TABLE notes; --"
    client.post("/api/library/notes", json={"title": evil, "content": evil})
    titles = [n["title"] for n in client.get("/api/library/notes").json()]
    assert evil in titles


def test_bookmarks_highlights_insights(client):
    bm = {"pdf_page": 200, "book_page": "190", "chapter_id": "ch-4", "chapter_title": "EELS", "label": "x"}
    assert client.post("/api/library/bookmarks", json=bm).status_code == 200
    assert client.post("/api/library/bookmarks", json={**bm, "label": "y"}).json()["label"] == "y"  # upsert
    assert client.post("/api/library/bookmarks", json={**bm, "pdf_page": 0}).status_code == 422
    assert any(b["pdf_page"] == 200 for b in client.get("/api/library/bookmarks").json())
    client.delete("/api/library/bookmarks/200")
    assert all(b["pdf_page"] != 200 for b in client.get("/api/library/bookmarks").json())

    h = client.post("/api/library/highlights", json={"pdf_page": 103, "book_page": "92", "chapter_id": "ch-2", "text_excerpt": "time reversible"}).json()
    assert client.get("/api/library/highlights", params={"pdf_page": 103}).json()[0]["id"] == h["id"]

    ins = client.post("/api/library/insights", json={"question": "q", "answer": "a", "citations": [{"pdf_page": 103}], "confidence": "medium"}).json()
    assert ins["citations"] == [{"pdf_page": 103}]


def test_reading_progress_validation(client):
    assert client.post("/api/library/progress", json={"pdf_page": 150, "chapter_id": "ch-3"}).json()["last_pdf_page"] == 150
    assert 150 in client.get("/api/library/progress").json()["pages_read"]
    assert client.post("/api/library/progress", json={"pdf_page": 0, "chapter_id": "ch-1"}).status_code == 422
    assert client.post("/api/library/progress", json={"pdf_page": 10000, "chapter_id": "ch-1"}).status_code == 422


# ---------------- Learn ---------------- #
def test_quiz_submit_correct_wrong_and_invalid(client):
    q = client.get("/api/learn/quizzes").json()[0]
    ok = client.post("/api/learn/quizzes/submit", json={"question_id": q["id"], "selected_index": q["correct_index"]}).json()
    assert ok["is_correct"] is True
    wrong_idx = (q["correct_index"] + 1) % len(q["options"])
    assert client.post("/api/learn/quizzes/submit", json={"question_id": q["id"], "selected_index": wrong_idx}).json()["is_correct"] is False
    assert client.post("/api/learn/quizzes/submit", json={"question_id": q["id"], "selected_index": 7}).status_code == 400
    assert client.post("/api/learn/quizzes/submit", json={"question_id": "nope", "selected_index": 0}).status_code == 404


def test_sm2_scheduling(client):
    card = client.get("/api/learn/flashcards").json()[0]
    r1 = client.post(f"/api/learn/flashcards/{card['id']}/review", json={"quality": 5}).json()
    r2 = client.post(f"/api/learn/flashcards/{card['id']}/review", json={"quality": 5}).json()
    r3 = client.post(f"/api/learn/flashcards/{card['id']}/review", json={"quality": 4}).json()
    assert (r1["interval_days"], r2["interval_days"]) == (1, 6)
    assert r3["interval_days"] == round(6 * r2["ease_factor"])
    lapse = client.post(f"/api/learn/flashcards/{card['id']}/review", json={"quality": 1}).json()
    assert lapse["repetitions"] == 0 and lapse["interval_days"] == 1 and lapse["ease_factor"] >= 1.3
    assert client.post(f"/api/learn/flashcards/{card['id']}/review", json={"quality": 6}).status_code == 422
    due = client.get("/api/learn/flashcards", params={"due_only": True}).json()
    assert card["id"] not in {c["id"] for c in due}  # just reviewed -> not due


def test_weak_topic_detection(client):
    qs = client.get("/api/learn/quizzes").json()
    target = qs[-1]
    for _ in range(3):
        wrong = (target["correct_index"] + 1) % 4
        client.post("/api/learn/quizzes/submit", json={"question_id": target["id"], "selected_index": wrong})
    an = client.get("/api/learn/analytics").json()
    assert any(w["topic"] == target["topic"] and w["accuracy_pct"] < 75 for w in an["weak_topics"] + an["topic_breakdown"])


class _StubRetriever:
    def __init__(self, chunks):
        self.chunks = chunks

    def retrieve(self, **kw):
        return self.chunks


def test_generate_learn_items_keeps_only_verified(client, monkeypatch):
    import app.rag.llm as llm_mod
    import app.rag.retriever as retr_mod
    from app.config import PROCESSED_DIR

    chunks = [c for c in json.loads((PROCESSED_DIR / "chunks.json").read_text(encoding="utf-8")) if c["pdf_page"] == 103]
    real_sentence = "Under these conditions, the propagation of the electrons is time reversible."
    assert real_sentence in chunks[0]["text"].replace("\n", " ") or any(real_sentence in c["text"] for c in chunks)
    cid = next(c["chunk_id"] for c in chunks if real_sentence in c["text"])
    payload = {"items": [
        {"kind": "mcq", "question": "Under elastic scattering, electron propagation is…", "options": ["time reversible", "irreversible", "random", "inelastic"],
         "correct_index": 0, "explanation": "The book states it is time reversible.", "topic": "Reciprocity", "difficulty": "foundational",
         "chunk_id": cid, "evidence_quote": real_sentence},
        {"kind": "mcq", "question": "Fake?", "options": ["a", "b", "c", "d"], "correct_index": 1, "explanation": "x", "topic": "Fake",
         "chunk_id": cid, "evidence_quote": "HAADF was invented in 1999 by a committee of quantum electrodynamicists."},
        {"kind": "mcq", "question": "Bad options", "options": ["a", "a", "b", "c"], "correct_index": 9, "chunk_id": cid, "evidence_quote": real_sentence},
    ]}
    monkeypatch.setattr(retr_mod, "get_retriever", lambda: _StubRetriever(chunks))
    monkeypatch.setattr(llm_mod, "call_gemini_json", lambda *a, **k: (payload, "stub-model"))
    res = client.post("/api/learn/generate", json={"kind": "mcq", "pdf_page": 103, "count": 3}).json()
    assert len(res["items"]) == 1 and len(res["rejected"]) == 2
    item = res["items"][0]
    assert item["pdf_page"] == 103 and item["quote_verified"] and item["source"] == "generated"
    # Generated item is now part of the quiz pool and can be answered
    assert any(q["id"] == item["id"] for q in client.get("/api/learn/quizzes").json())
    assert client.post("/api/learn/quizzes/submit", json={"question_id": item["id"], "selected_index": 0}).json()["is_correct"]


def test_generate_validation_and_llm_outage(client, monkeypatch):
    import app.rag.llm as llm_mod
    import app.rag.retriever as retr_mod

    assert client.post("/api/learn/generate", json={"kind": "essay", "topic": "x"}).status_code == 422
    assert client.post("/api/learn/generate", json={"kind": "mcq"}).status_code == 400
    monkeypatch.setattr(retr_mod, "get_retriever", lambda: _StubRetriever([{"chunk_id": "c", "pdf_page": 5, "text": "t", "chapter_id": "preface", "chapter_number": None, "chapter_title": "Preface", "section": "", "book_page": "v"}]))

    def boom(*a, **k):
        raise llm_mod.LLMUnavailableError("down")

    monkeypatch.setattr(llm_mod, "call_gemini_json", boom)
    assert client.post("/api/learn/generate", json={"kind": "flashcard", "pdf_page": 5}).status_code == 503


# ---------------- Research / AI validation (no model load) ---------------- #
def test_compare_rejects_invalid_chapters(client):
    assert client.post("/api/research/compare", json={"topic": "EELS", "chapter_ids": ["ch-99", "ch-1"]}).status_code == 400
    assert client.post("/api/research/compare", json={"topic": "EELS", "chapter_ids": ["ch-1"]}).status_code == 422


def test_ask_validation(client):
    assert client.post("/api/ai/ask", json={"question": "x"}).status_code == 422
    assert client.post("/api/ai/ask", json={"question": "q" * 2001}).status_code == 422
    assert client.post("/api/ai/passage-action", json={"passage": "short", "pdf_page": 1}).status_code == 422
    assert client.post("/api/ai/passage-action", json={"passage": "long enough passage", "pdf_page": 1, "action": "rm -rf"}).status_code == 422


# ---------------- Security ---------------- #
def test_cors_does_not_allow_arbitrary_origins(client):
    r = client.get("/api/library/notes", headers={"Origin": "https://evil.example"})
    assert r.headers.get("access-control-allow-origin") is None
    r2 = client.get("/api/library/notes", headers={"Origin": "http://127.0.0.1:5175"})
    assert r2.headers.get("access-control-allow-origin") == "http://127.0.0.1:5175"


def test_no_api_key_in_llm_request_url(monkeypatch):
    import app.rag.llm as llm_mod

    captured: dict[str, Any] = {}

    class Resp:
        status_code = 200

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}

    def fake_post(url, **kw):
        captured["url"] = url
        captured["headers"] = kw.get("headers", {})
        return Resp()

    monkeypatch.setattr(llm_mod, "get_gemini_keys", lambda: ["SECRET-KEY-123"])
    monkeypatch.setattr(llm_mod.httpx, "post", fake_post)
    llm_mod.call_gemini("sys", "user")
    assert "SECRET-KEY-123" not in captured["url"]
    assert captured["headers"].get("x-goog-api-key") == "SECRET-KEY-123"


def test_missing_api_key_raises_unavailable(monkeypatch):
    import app.rag.llm as llm_mod

    monkeypatch.setattr(llm_mod, "get_gemini_keys", lambda: [])
    with pytest.raises(llm_mod.LLMUnavailableError):
        llm_mod.call_gemini("sys", "user")


def test_evaluation_endpoint_reports_independent_eval(client):
    ev = client.get("/api/evaluation/latest").json()
    assert ev["status"] in {"ok", "not_run_yet"}
    if ev["status"] == "ok":
        assert "recall@5_pct" in ev["retrieval"]
