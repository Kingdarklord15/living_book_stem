from __future__ import annotations

import json
import threading
from typing import Any, Literal

import pymupdf
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..config import BOOK_METADATA, BOOK_PDF_PATH
from ..db import get_conn, get_reading_progress, now_iso, update_reading_progress
from ..rag.pipeline import answer_question
from ..services.book_service import get_book_service
from ..services.intelligence_service import get_intelligence_service
from ..services.learn_service import get_learn_service

router = APIRouter(prefix="/api")

TOTAL_PDF_PAGES: int = int(BOOK_METADATA["total_pdf_pages"])
PdfPage = Field(..., ge=1, le=TOTAL_PDF_PAGES)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    chapter_id: str | None = Field(None, max_length=40)
    mode: str = Field("intuitive_and_technical", max_length=40)
    history: list[dict[str, str]] = Field(default_factory=list, max_length=40)
    top_k: int = Field(8, ge=1, le=14)
    selected_passage: str | None = Field(None, max_length=6000)


class PassageActionRequest(BaseModel):
    passage: str = Field(..., min_length=10, max_length=6000)
    pdf_page: int = PdfPage
    chapter_id: str | None = Field(None, max_length=40)
    action: Literal["explain", "summarize", "simplify"] = "explain"


class ProgressUpdateRequest(BaseModel):
    pdf_page: int = PdfPage
    chapter_id: str = Field(..., max_length=40)


class BookmarkCreateRequest(BaseModel):
    pdf_page: int = PdfPage
    book_page: str = Field(..., max_length=20)
    chapter_id: str = Field(..., max_length=40)
    chapter_title: str = Field(..., max_length=300)
    label: str = Field("", max_length=300)


class HighlightCreateRequest(BaseModel):
    pdf_page: int = PdfPage
    book_page: str = Field(..., max_length=20)
    chapter_id: str = Field(..., max_length=40)
    paragraph_index: int = Field(0, ge=0, le=500)
    text_excerpt: str = Field(..., min_length=1, max_length=4000)
    color: str = Field("gold", max_length=20)
    note: str = Field("", max_length=4000)


class NoteCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=300)
    content: str = Field(..., min_length=1, max_length=50000)
    chapter_id: str = Field("", max_length=40)
    pdf_page: int | None = Field(None, ge=1, le=TOTAL_PDF_PAGES)
    book_page: str = Field("", max_length=20)
    tags: list[str] = Field(default_factory=list, max_length=30)
    note_type: str = Field("personal", max_length=40)


class NoteUpdateRequest(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=300)
    content: str | None = Field(None, min_length=1, max_length=50000)
    tags: list[str] | None = Field(None, max_length=30)


class InsightSaveRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    answer: str = Field(..., min_length=1, max_length=100000)
    citations: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    confidence: str = Field("high", max_length=20)


class GenerateLearnRequest(BaseModel):
    kind: Literal["flashcard", "mcq"]
    pdf_page: int | None = Field(None, ge=1, le=TOTAL_PDF_PAGES)
    topic: str | None = Field(None, max_length=300)
    chapter_id: str | None = Field(None, max_length=40)
    difficulty: Literal["foundational", "intermediate", "advanced"] = "intermediate"
    count: int = Field(2, ge=1, le=5)


class FlashcardReviewRequest(BaseModel):
    quality: int = Field(..., ge=0, le=5)


class QuizSubmitRequest(BaseModel):
    question_id: str
    selected_index: int


class CompareChaptersRequest(BaseModel):
    topic: str = Field(..., min_length=2, max_length=500)
    chapter_ids: list[str] = Field(..., min_length=2, max_length=4)


class InvestigateThemeRequest(BaseModel):
    theme: str = Field(..., min_length=2, max_length=500)


@router.get("/health")
def health() -> dict[str, Any]:
    svc = get_book_service()
    return {
        "status": "ok",
        "book_title": svc.manifest["book"]["title"],
        "total_pages": svc.manifest["stats"]["total_pdf_pages"],
        "total_chapters": svc.manifest["stats"]["total_chapters"],
    }


# ---------------- Book & Reader ---------------- #
@router.get("/book/manifest")
def get_manifest() -> dict[str, Any]:
    return get_book_service().get_manifest()


@router.get("/book/chapters/{chapter_id}")
def get_chapter(chapter_id: str) -> dict[str, Any]:
    data = get_book_service().get_chapter(chapter_id)
    if not data:
        raise HTTPException(status_code=404, detail="Chapter not found")
    return data


@router.get("/book/pages/{pdf_page}")
def get_page(pdf_page: int) -> dict[str, Any]:
    data = get_book_service().get_page(pdf_page)
    if not data:
        raise HTTPException(status_code=404, detail="Page not found")
    return data


_pdf_lock = threading.Lock()
_pdf_doc: pymupdf.Document | None = None


def _get_pdf() -> pymupdf.Document:
    """Open the source PDF once (it was re-opened on every page-image request)."""
    global _pdf_doc
    if _pdf_doc is None:
        if not BOOK_PDF_PATH.exists():
            raise HTTPException(status_code=503, detail="Source PDF is missing on the server (data/source).")
        _pdf_doc = pymupdf.open(str(BOOK_PDF_PATH))
    return _pdf_doc


@router.get("/book/page-image/{pdf_page}")
def get_page_image(pdf_page: int, zoom: float = Query(1.0, ge=0.5, le=3.0)) -> Response:
    with _pdf_lock:  # PyMuPDF documents are not thread-safe
        doc = _get_pdf()
        if pdf_page < 1 or pdf_page > len(doc):
            raise HTTPException(status_code=404, detail="Page out of range")
        pix = doc[pdf_page - 1].get_pixmap(dpi=int(130 * zoom), alpha=False)
        img_bytes = pix.tobytes("png")
    return Response(content=img_bytes, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@router.get("/book/search")
def search_book(q: str = Query(..., min_length=2, max_length=200), chapter_id: str | None = None) -> dict[str, Any]:
    results = get_book_service().search_text(q, chapter_id=chapter_id)
    return {"query": q, "count": len(results), "results": results}


@router.get("/book/figures")
def get_figures(chapter_id: str | None = None) -> list[dict[str, Any]]:
    return get_book_service().get_figures(chapter_id=chapter_id)


@router.get("/book/tables")
def get_tables(chapter_id: str | None = None) -> list[dict[str, Any]]:
    return get_book_service().get_tables(chapter_id=chapter_id)


# ---------------- AI Book Companion (RAG) ---------------- #
@router.post("/ai/ask")
def ai_ask(req: AskRequest) -> dict[str, Any]:
    return answer_question(
        question=req.question,
        chapter_id=req.chapter_id,
        mode=req.mode,
        history=req.history,
        top_k=req.top_k,
        selected_passage=req.selected_passage,
    )


@router.post("/ai/passage-action")
def ai_passage_action(req: PassageActionRequest) -> dict[str, Any]:
    prompt_map = {
        "explain": f"Explain the core meaning and physical intuition of this passage from PDF page {req.pdf_page}, grounding every point in the book.",
        "summarize": f"Provide a concise, accurate summary of this passage from PDF page {req.pdf_page} with exact page citations.",
        "simplify": f"Explain the concepts in this passage from PDF page {req.pdf_page} in simple, intuitive language first, followed by technical precision grounded in the book.",
    }
    q = prompt_map.get(req.action, prompt_map["explain"])
    return answer_question(
        question=q,
        chapter_id=req.chapter_id,
        mode="intuitive_and_technical",
        selected_passage=req.passage,
        top_k=6,
    )


# ---------------- Intelligence: Chapters, Graph, Visual Studio ---------------- #
@router.get("/intelligence/chapters")
def list_chapter_intelligence() -> list[dict[str, Any]]:
    return get_intelligence_service().get_all_chapter_intelligence()


@router.get("/intelligence/chapters/{chapter_id}")
def get_chapter_intelligence(chapter_id: str) -> dict[str, Any]:
    item = get_intelligence_service().get_chapter_intelligence(chapter_id)
    if not item:
        raise HTTPException(status_code=404, detail="Chapter intelligence not found")
    return item


@router.get("/intelligence/knowledge-graph")
def get_knowledge_graph() -> dict[str, Any]:
    return get_intelligence_service().get_knowledge_graph()


@router.get("/intelligence/visual-studio")
def get_visual_studio() -> dict[str, Any]:
    return get_intelligence_service().get_visual_studio()


# ---------------- Research Mode ---------------- #
@router.post("/research/compare")
def research_compare(req: CompareChaptersRequest) -> dict[str, Any]:
    try:
        return get_intelligence_service().compare_chapters(req.topic, req.chapter_ids)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/research/investigate")
def research_investigate(req: InvestigateThemeRequest) -> dict[str, Any]:
    return get_intelligence_service().investigate_theme(req.theme)


# ---------------- Learn Mode ---------------- #
@router.get("/learn/flashcards")
def get_flashcards(
    chapter_id: str | None = None,
    difficulty: str | None = None,
    due_only: bool = False,
) -> list[dict[str, Any]]:
    return get_learn_service().get_flashcards(chapter_id=chapter_id, difficulty=difficulty, due_only=due_only)


@router.post("/learn/flashcards/{card_id}/review")
def review_flashcard(card_id: str, req: FlashcardReviewRequest) -> dict[str, Any]:
    try:
        return get_learn_service().review_flashcard(card_id, req.quality)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/learn/quizzes")
def get_quizzes(
    chapter_id: str | None = None,
    difficulty: str | None = None,
    qtype: str | None = None,
) -> list[dict[str, Any]]:
    return get_learn_service().get_quizzes(chapter_id=chapter_id, difficulty=difficulty, qtype=qtype)


@router.post("/learn/quizzes/submit")
def submit_quiz(req: QuizSubmitRequest) -> dict[str, Any]:
    try:
        return get_learn_service().submit_quiz_answer(req.question_id, req.selected_index)
    except IndexError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/learn/generate")
def generate_learn_items(req: GenerateLearnRequest) -> dict[str, Any]:
    try:
        return get_learn_service().generate_items(
            kind=req.kind,
            chapter_id=req.chapter_id,
            pdf_page=req.pdf_page,
            topic=req.topic,
            difficulty=req.difficulty,
            count=req.count,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))


@router.get("/learn/analytics")
def learn_analytics() -> dict[str, Any]:
    return get_learn_service().get_analytics()


# ---------------- My Library (Persistent SQLite) ---------------- #
@router.get("/library/progress")
def library_get_progress() -> dict[str, Any]:
    return get_reading_progress()


@router.post("/library/progress")
def library_update_progress(req: ProgressUpdateRequest) -> dict[str, Any]:
    return update_reading_progress(req.pdf_page, req.chapter_id)


@router.get("/library/bookmarks")
def list_bookmarks() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM bookmarks ORDER BY pdf_page ASC").fetchall()
        return [dict(r) for r in rows]


@router.post("/library/bookmarks")
def add_bookmark(req: BookmarkCreateRequest) -> dict[str, Any]:
    ts = now_iso()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO bookmarks (pdf_page, book_page, chapter_id, chapter_title, label, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(pdf_page) DO UPDATE SET label=excluded.label
            """,
            (req.pdf_page, req.book_page, req.chapter_id, req.chapter_title, req.label, ts),
        )
        row = conn.execute("SELECT * FROM bookmarks WHERE pdf_page = ?", (req.pdf_page,)).fetchone()
        return dict(row)


@router.delete("/library/bookmarks/{pdf_page}")
def delete_bookmark(pdf_page: int) -> dict[str, Any]:
    with get_conn() as conn:
        conn.execute("DELETE FROM bookmarks WHERE pdf_page = ?", (pdf_page,))
    return {"deleted_pdf_page": pdf_page}


@router.get("/library/highlights")
def list_highlights(pdf_page: int | None = None) -> list[dict[str, Any]]:
    with get_conn() as conn:
        if pdf_page is not None:
            rows = conn.execute("SELECT * FROM highlights WHERE pdf_page = ? ORDER BY id DESC", (pdf_page,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM highlights ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


@router.post("/library/highlights")
def create_highlight(req: HighlightCreateRequest) -> dict[str, Any]:
    ts = now_iso()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO highlights (pdf_page, book_page, chapter_id, paragraph_index, text_excerpt, color, note, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (req.pdf_page, req.book_page, req.chapter_id, req.paragraph_index, req.text_excerpt, req.color, req.note, ts),
        )
        row = conn.execute("SELECT * FROM highlights WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


@router.delete("/library/highlights/{highlight_id}")
def delete_highlight(highlight_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        conn.execute("DELETE FROM highlights WHERE id = ?", (highlight_id,))
    return {"deleted_id": highlight_id}


@router.get("/library/notes")
def list_notes() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM notes ORDER BY updated_at DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["tags"] = json.loads(d.pop("tags_json", "[]"))
            out.append(d)
        return out


@router.post("/library/notes")
def create_note(req: NoteCreateRequest) -> dict[str, Any]:
    ts = now_iso()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO notes (title, content, chapter_id, pdf_page, book_page, tags_json, note_type, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (req.title, req.content, req.chapter_id, req.pdf_page, req.book_page, json.dumps(req.tags), req.note_type, ts, ts),
        )
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (cur.lastrowid,)).fetchone()
        d = dict(row)
        d["tags"] = json.loads(d.pop("tags_json", "[]"))
        return d


@router.put("/library/notes/{note_id}")
def update_note(note_id: int, req: NoteUpdateRequest) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Note not found")
        title = req.title if req.title is not None else row["title"]
        content = req.content if req.content is not None else row["content"]
        tags_json = json.dumps(req.tags) if req.tags is not None else row["tags_json"]
        conn.execute(
            "UPDATE notes SET title = ?, content = ?, tags_json = ?, updated_at = ? WHERE id = ?",
            (title, content, tags_json, now_iso(), note_id),
        )
        d = dict(conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone())
        d["tags"] = json.loads(d.pop("tags_json", "[]"))
        return d


@router.delete("/library/notes/{note_id}")
def delete_note(note_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
    return {"deleted_id": note_id}


@router.get("/library/insights")
def list_insights() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM saved_insights ORDER BY id DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["citations"] = json.loads(d.pop("citations_json", "[]"))
            out.append(d)
        return out


@router.post("/library/insights")
def save_insight(req: InsightSaveRequest) -> dict[str, Any]:
    ts = now_iso()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO saved_insights (question, answer, citations_json, confidence, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (req.question, req.answer, json.dumps(req.citations), req.confidence, ts),
        )
        row = conn.execute("SELECT * FROM saved_insights WHERE id = ?", (cur.lastrowid,)).fetchone()
        d = dict(row)
        d["citations"] = json.loads(d.pop("citations_json", "[]"))
        return d


@router.delete("/library/insights/{insight_id}")
def delete_insight(insight_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        conn.execute("DELETE FROM saved_insights WHERE id = ?", (insight_id,))
    return {"deleted_id": insight_id}


# ---------------- Evaluation ---------------- #
@router.get("/evaluation/latest")
def latest_evaluation() -> dict[str, Any]:
    return get_intelligence_service().get_latest_evaluation()
