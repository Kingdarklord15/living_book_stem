from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any

from ..config import PROCESSED_DIR
from ..db import get_conn, now_iso

logger = logging.getLogger("living_book.learn")

DIFFICULTIES = ("foundational", "intermediate", "advanced")

GENERATE_SYSTEM_PROMPT = """You write study material for the textbook "Scanning Transmission Electron Microscopy: Imaging and Analysis" (Pennycook & Nellist, 2011).
Use ONLY the supplied book passages. Do not use outside knowledge. Every item must be answerable from ONE passage, and you must copy an exact supporting sentence from that passage word-for-word into "evidence_quote".
If the passages do not support a good question, return an empty list.
Return JSON:
{"items": [
  {"kind": "flashcard", "front": "question or term", "back": "answer grounded in the passage", "topic": "short topic tag",
   "difficulty": "foundational|intermediate|advanced", "chunk_id": "chunk_00123", "evidence_quote": "exact sentence"},
  {"kind": "mcq", "question": "...", "options": ["A","B","C","D"], "correct_index": 0,
   "explanation": "why the correct option is right, according to the passage", "topic": "short topic tag",
   "difficulty": "foundational|intermediate|advanced", "chunk_id": "chunk_00123", "evidence_quote": "exact sentence"}
]}
MCQ rules: exactly 4 distinct options, exactly one correct, distractors must be plausible but clearly wrong per the passage."""


class LearnService:
    def __init__(self) -> None:
        bank_path = PROCESSED_DIR / "learn_bank.json"
        if bank_path.exists():
            self.bank = json.loads(bank_path.read_text(encoding="utf-8"))
        else:
            self.bank = {"flashcards": [], "quizzes": []}

    def reload(self) -> None:
        bank_path = PROCESSED_DIR / "learn_bank.json"
        if bank_path.exists():
            self.bank = json.loads(bank_path.read_text(encoding="utf-8"))

    # ---------------- User-generated (LLM, evidence-verified) items ---------------- #
    def _generated(self, kind: str) -> list[dict[str, Any]]:
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM generated_learn_items WHERE kind = ? ORDER BY created_at DESC", (kind,)
            ).fetchall()
        return [json.loads(r["payload_json"]) for r in rows]

    def _all_flashcards(self) -> list[dict[str, Any]]:
        return self._generated("flashcard") + list(self.bank.get("flashcards", []))

    def _all_quizzes(self) -> list[dict[str, Any]]:
        return self._generated("mcq") + list(self.bank.get("quizzes", []))

    def generate_items(
        self,
        kind: str,
        chapter_id: str | None = None,
        pdf_page: int | None = None,
        topic: str | None = None,
        difficulty: str = "intermediate",
        count: int = 2,
    ) -> dict[str, Any]:
        """Generate flashcards or MCQs from real book passages, keeping only items whose
        evidence_quote is found verbatim in the cited passage."""
        from ..rag.llm import LLMUnavailableError, call_gemini_json
        from ..rag.retriever import get_retriever
        from ..rag.verifier import verify_verbatim_quote

        if kind not in ("flashcard", "mcq"):
            raise ValueError("kind must be 'flashcard' or 'mcq'")
        if difficulty not in DIFFICULTIES:
            difficulty = "intermediate"
        count = max(1, min(int(count), 5))
        retriever = get_retriever()

        if pdf_page is not None:
            chunks = [
                c for c in retriever.chunks
                if c["pdf_page"] == pdf_page and not c.get("is_reference") and not c.get("is_index")
            ]
            if not chunks:
                raise ValueError(f"No body text available on PDF page {pdf_page} to generate from.")
        elif topic and topic.strip():
            chunks = retriever.retrieve(query=topic.strip(), chapter_id=chapter_id, top_k=4)
            if not chunks:
                raise ValueError("No relevant passages found for that topic.")
        else:
            raise ValueError("Provide a pdf_page or a topic to generate from.")

        chunk_by_id = {c["chunk_id"]: c for c in chunks}
        passages = "\n\n".join(
            f"--- PASSAGE {c['chunk_id']} | Ch. {c['chapter_number']} | PDF p.{c['pdf_page']} ---\n{c['text']}"
            for c in chunks[:5]
        )
        what = "flashcards" if kind == "flashcard" else "multiple-choice questions"
        about = f" about: {topic}" if topic else ""
        user_prompt = f"Create {count} {what} at '{difficulty}' difficulty{about}.\n\nBook passages:\n{passages}"
        try:
            parsed, model_used = call_gemini_json(GENERATE_SYSTEM_PROMPT, user_prompt, temperature=0.2)
        except LLMUnavailableError as exc:
            logger.warning("Generation unavailable: %s", exc)
            raise RuntimeError("The AI generator is currently unavailable; no items were created.") from exc

        raw_items = parsed.get("items") if isinstance(parsed, dict) else parsed
        accepted: list[dict[str, Any]] = []
        rejected: list[dict[str, str]] = []
        for it in (raw_items or [])[: count * 2]:
            if not isinstance(it, dict):
                continue
            chunk = chunk_by_id.get(str(it.get("chunk_id", "")))
            if chunk is None:
                rejected.append({"reason": "cited passage was not among the supplied passages"})
                continue
            ok, exact = verify_verbatim_quote(str(it.get("evidence_quote", "")), chunk["text"])
            if not ok:
                rejected.append({"reason": "evidence quote not found verbatim in the book"})
                continue
            base = {
                "chapter_id": chunk["chapter_id"],
                "chapter_number": chunk["chapter_number"],
                "chapter_title": chunk["chapter_title"],
                "topic": str(it.get("topic") or topic or chunk["section"])[:80],
                "difficulty": it.get("difficulty") if it.get("difficulty") in DIFFICULTIES else difficulty,
                "pdf_page": chunk["pdf_page"],
                "book_page": chunk["book_page"],
                "evidence_quote": exact,
                "quote_verified": True,
                "source": "generated",
                "model_used": model_used,
            }
            if kind == "flashcard":
                front, back = str(it.get("front", "")).strip(), str(it.get("back", "")).strip()
                if not front or not back:
                    rejected.append({"reason": "empty front/back"})
                    continue
                item = {"id": f"gen-fc-{uuid.uuid4().hex[:10]}", "front": front, "back": back, **base}
            else:
                opts = [str(o).strip() for o in (it.get("options") or [])]
                ci = it.get("correct_index")
                if len(opts) != 4 or len({o.lower() for o in opts}) != 4 or not isinstance(ci, int) or not 0 <= ci < 4:
                    rejected.append({"reason": "malformed MCQ (need 4 distinct options and a valid correct_index)"})
                    continue
                item = {
                    "id": f"gen-qz-{uuid.uuid4().hex[:10]}",
                    "question": str(it.get("question", "")).strip(),
                    "options": opts,
                    "correct_index": ci,
                    "explanation": str(it.get("explanation", "")).strip(),
                    "type": "mcq",
                    **base,
                }
            accepted.append(item)
            if len(accepted) >= count:
                break

        if accepted:
            with get_conn() as conn:
                conn.executemany(
                    "INSERT INTO generated_learn_items (id, kind, payload_json, created_at) VALUES (?, ?, ?, ?)",
                    [(i["id"], kind, json.dumps(i, ensure_ascii=False), now_iso()) for i in accepted],
                )
        return {"kind": kind, "items": accepted, "rejected": rejected, "model_used": model_used}

    def get_flashcards(
        self,
        chapter_id: str | None = None,
        difficulty: str | None = None,
        due_only: bool = False,
    ) -> list[dict[str, Any]]:
        cards = self._all_flashcards()
        if chapter_id:
            cards = [c for c in cards if c["chapter_id"] == chapter_id]
        if difficulty:
            cards = [c for c in cards if c["difficulty"] == difficulty]

        with get_conn() as conn:
            rows = conn.execute("SELECT * FROM srs_cards").fetchall()
            srs_map = {r["card_id"]: dict(r) for r in rows}

        now = datetime.now(timezone.utc)
        enriched: list[dict[str, Any]] = []
        for c in cards:
            srs = srs_map.get(c["id"])
            is_due = True
            if srs and srs.get("next_review_at"):
                try:
                    due_dt = datetime.fromisoformat(srs["next_review_at"])
                    is_due = due_dt <= now
                except Exception:
                    is_due = True
            if due_only and not is_due:
                continue
            enriched.append(
                {
                    **c,
                    "srs": srs
                    or {
                        "ease_factor": 2.5,
                        "interval_days": 0,
                        "repetitions": 0,
                        "next_review_at": now.isoformat(),
                        "times_reviewed": 0,
                        "times_correct": 0,
                    },
                    "is_due": is_due,
                }
            )
        return enriched

    def review_flashcard(self, card_id: str, quality: int) -> dict[str, Any]:
        """SM-2 spaced repetition update (quality 0..5)."""
        card = next((c for c in self._all_flashcards() if c["id"] == card_id), None)
        if not card:
            raise ValueError(f"Unknown card_id: {card_id}")

        q = max(0, min(5, int(quality)))
        now = datetime.now(timezone.utc)

        with get_conn() as conn:
            row = conn.execute("SELECT * FROM srs_cards WHERE card_id = ?", (card_id,)).fetchone()
            ef = float(row["ease_factor"]) if row else 2.5
            interval = int(row["interval_days"]) if row else 0
            reps = int(row["repetitions"]) if row else 0
            reviewed = int(row["times_reviewed"]) if row else 0
            correct = int(row["times_correct"]) if row else 0

            if q < 3:
                reps = 0
                interval = 1
            else:
                if reps == 0:
                    interval = 1
                elif reps == 1:
                    interval = 6
                else:
                    interval = round(interval * ef)
                reps += 1
                correct += 1

            ef = max(1.3, ef + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)))
            next_due = (now + timedelta(days=interval)).isoformat()
            reviewed += 1

            conn.execute(
                """
                INSERT INTO srs_cards (
                    card_id, chapter_id, topic, ease_factor, interval_days,
                    repetitions, next_review_at, last_quality, times_reviewed,
                    times_correct, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(card_id) DO UPDATE SET
                    ease_factor=excluded.ease_factor,
                    interval_days=excluded.interval_days,
                    repetitions=excluded.repetitions,
                    next_review_at=excluded.next_review_at,
                    last_quality=excluded.last_quality,
                    times_reviewed=excluded.times_reviewed,
                    times_correct=excluded.times_correct,
                    updated_at=excluded.updated_at
                """,
                (
                    card_id,
                    card["chapter_id"],
                    card["topic"],
                    round(ef, 3),
                    interval,
                    reps,
                    next_due,
                    q,
                    reviewed,
                    correct,
                    now.isoformat(),
                ),
            )

        return {
            "card_id": card_id,
            "ease_factor": round(ef, 3),
            "interval_days": interval,
            "repetitions": reps,
            "next_review_at": next_due,
            "times_reviewed": reviewed,
            "times_correct": correct,
        }

    def get_quizzes(
        self,
        chapter_id: str | None = None,
        difficulty: str | None = None,
        qtype: str | None = None,
    ) -> list[dict[str, Any]]:
        qs = self._all_quizzes()
        if chapter_id:
            qs = [q for q in qs if q["chapter_id"] == chapter_id]
        if difficulty:
            qs = [q for q in qs if q["difficulty"] == difficulty]
        if qtype:
            qs = [q for q in qs if q.get("type", "mcq") == qtype]
        return qs

    def submit_quiz_answer(self, question_id: str, selected_index: int) -> dict[str, Any]:
        q = next((x for x in self._all_quizzes() if x["id"] == question_id), None)
        if not q:
            raise ValueError(f"Unknown question_id: {question_id}")
        n_opts = len(q.get("options", []))
        if not 0 <= selected_index < n_opts:
            raise IndexError(f"selected_index must be between 0 and {n_opts - 1}")
        is_correct = int(selected_index == q["correct_index"])
        with get_conn() as conn:
            conn.execute(
                """
                INSERT INTO quiz_attempts (
                    question_id, chapter_id, topic, difficulty, is_correct, selected_index, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    question_id,
                    q["chapter_id"],
                    q["topic"],
                    q["difficulty"],
                    is_correct,
                    selected_index,
                    now_iso(),
                ),
            )
        return {
            "question_id": question_id,
            "is_correct": bool(is_correct),
            "correct_index": q["correct_index"],
            "explanation": q["explanation"],
            "pdf_page": q["pdf_page"],
            "book_page": q["book_page"],
            "chapter_id": q["chapter_id"],
        }

    def get_analytics(self) -> dict[str, Any]:
        with get_conn() as conn:
            srs_rows = [dict(r) for r in conn.execute("SELECT * FROM srs_cards").fetchall()]
            quiz_rows = [dict(r) for r in conn.execute("SELECT * FROM quiz_attempts ORDER BY id DESC").fetchall()]

        total_cards = len(self._all_flashcards())
        total_quizzes = len(self._all_quizzes())
        reviewed_cards = len(srs_rows)
        total_attempts = len(quiz_rows)
        correct_attempts = sum(r["is_correct"] for r in quiz_rows)

        # Aggregate mastery & weak topics by topic/chapter
        topic_stats: dict[str, dict[str, Any]] = {}
        for r in quiz_rows:
            t = r["topic"]
            entry = topic_stats.setdefault(
                t, {"topic": t, "chapter_id": r["chapter_id"], "attempts": 0, "correct": 0, "srs_reviews": 0, "srs_correct": 0}
            )
            entry["attempts"] += 1
            entry["correct"] += r["is_correct"]

        for r in srs_rows:
            t = r["topic"]
            entry = topic_stats.setdefault(
                t, {"topic": t, "chapter_id": r["chapter_id"], "attempts": 0, "correct": 0, "srs_reviews": 0, "srs_correct": 0}
            )
            entry["srs_reviews"] += r["times_reviewed"]
            entry["srs_correct"] += r["times_correct"]

        weak_topics: list[dict[str, Any]] = []
        topic_breakdown: list[dict[str, Any]] = []
        for t, s in topic_stats.items():
            tot = s["attempts"] + s["srs_reviews"]
            ok = s["correct"] + s["srs_correct"]
            acc = round((ok / tot) * 100, 1) if tot > 0 else 0.0
            item = {**s, "accuracy_pct": acc}
            topic_breakdown.append(item)
            if tot > 0 and acc < 75.0:
                weak_topics.append(item)

        weak_topics.sort(key=lambda x: x["accuracy_pct"])
        topic_breakdown.sort(key=lambda x: x["accuracy_pct"])

        return {
            "total_flashcards": total_cards,
            "reviewed_flashcards": reviewed_cards,
            "total_quiz_questions": total_quizzes,
            "total_quiz_attempts": total_attempts,
            "quiz_accuracy_pct": round((correct_attempts / total_attempts) * 100, 1) if total_attempts else 0.0,
            "weak_topics": weak_topics[:6],
            "topic_breakdown": topic_breakdown,
        }


@lru_cache(maxsize=1)
def get_learn_service() -> LearnService:
    return LearnService()
