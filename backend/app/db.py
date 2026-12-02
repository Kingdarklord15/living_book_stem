from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Generator

from .config import DATABASE_PATH


def init_db() -> None:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DATABASE_PATH) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS reading_progress (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                last_pdf_page INTEGER NOT NULL DEFAULT 12,
                last_chapter_id TEXT NOT NULL DEFAULT 'ch-1',
                pages_read_json TEXT NOT NULL DEFAULT '[]',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bookmarks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pdf_page INTEGER NOT NULL,
                book_page TEXT NOT NULL,
                chapter_id TEXT NOT NULL,
                chapter_title TEXT NOT NULL,
                label TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                UNIQUE(pdf_page)
            );

            CREATE TABLE IF NOT EXISTS highlights (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pdf_page INTEGER NOT NULL,
                book_page TEXT NOT NULL,
                chapter_id TEXT NOT NULL,
                paragraph_index INTEGER NOT NULL DEFAULT 0,
                text_excerpt TEXT NOT NULL,
                color TEXT NOT NULL DEFAULT 'gold',
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                chapter_id TEXT NOT NULL DEFAULT '',
                pdf_page INTEGER,
                book_page TEXT NOT NULL DEFAULT '',
                tags_json TEXT NOT NULL DEFAULT '[]',
                note_type TEXT NOT NULL DEFAULT 'personal',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS saved_insights (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                citations_json TEXT NOT NULL DEFAULT '[]',
                confidence TEXT NOT NULL DEFAULT 'high',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS srs_cards (
                card_id TEXT PRIMARY KEY,
                chapter_id TEXT NOT NULL,
                topic TEXT NOT NULL,
                ease_factor REAL NOT NULL DEFAULT 2.5,
                interval_days INTEGER NOT NULL DEFAULT 0,
                repetitions INTEGER NOT NULL DEFAULT 0,
                next_review_at TEXT NOT NULL,
                last_quality INTEGER,
                times_reviewed INTEGER NOT NULL DEFAULT 0,
                times_correct INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS generated_learn_items (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS quiz_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question_id TEXT NOT NULL,
                chapter_id TEXT NOT NULL,
                topic TEXT NOT NULL,
                difficulty TEXT NOT NULL,
                is_correct INTEGER NOT NULL,
                selected_index INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT OR IGNORE INTO reading_progress (id, last_pdf_page, last_chapter_id, pages_read_json, updated_at)
            VALUES (1, 12, 'ch-1', '[12]', ?)
            """,
            (now,),
        )
        conn.commit()


@contextmanager
def get_conn() -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_reading_progress() -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM reading_progress WHERE id = 1").fetchone()
        if not row:
            return {
                "last_pdf_page": 12,
                "last_chapter_id": "ch-1",
                "pages_read": [12],
                "updated_at": now_iso(),
            }
        return {
            "last_pdf_page": row["last_pdf_page"],
            "last_chapter_id": row["last_chapter_id"],
            "pages_read": json.loads(row["pages_read_json"]),
            "updated_at": row["updated_at"],
        }


def update_reading_progress(pdf_page: int, chapter_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT pages_read_json FROM reading_progress WHERE id = 1").fetchone()
        pages_read = set(json.loads(row["pages_read_json"])) if row else set()
        pages_read.add(pdf_page)
        sorted_pages = sorted(pages_read)
        ts = now_iso()
        conn.execute(
            """
            UPDATE reading_progress
            SET last_pdf_page = ?, last_chapter_id = ?, pages_read_json = ?, updated_at = ?
            WHERE id = 1
            """,
            (pdf_page, chapter_id, json.dumps(sorted_pages), ts),
        )
        return {
            "last_pdf_page": pdf_page,
            "last_chapter_id": chapter_id,
            "pages_read": sorted_pages,
            "updated_at": ts,
        }
