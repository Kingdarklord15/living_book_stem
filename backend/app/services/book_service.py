from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

from ..config import PROCESSED_DIR


class BookService:
    def __init__(self) -> None:
        self.manifest: dict[str, Any] = json.loads(
            (PROCESSED_DIR / "book_manifest.json").read_text(encoding="utf-8")
        )
        self.pages: list[dict[str, Any]] = json.loads(
            (PROCESSED_DIR / "pages.json").read_text(encoding="utf-8")
        )
        self.page_map: dict[int, dict[str, Any]] = {p["pdf_page"]: p for p in self.pages}
        self.chapter_map: dict[str, dict[str, Any]] = {
            c["id"]: c for c in self.manifest.get("chapters", [])
        }

    def get_manifest(self) -> dict[str, Any]:
        return self.manifest

    def get_chapter(self, chapter_id: str) -> dict[str, Any] | None:
        ch = self.chapter_map.get(chapter_id)
        if not ch:
            return None
        ch_pages = [
            p
            for p in self.pages
            if ch["pdf_start_page"] <= p["pdf_page"] <= ch["pdf_end_page"]
        ]
        figs = [f for f in self.manifest.get("figures", []) if f["chapter_id"] == chapter_id]
        tables = [t for t in self.manifest.get("tables", []) if t["chapter_id"] == chapter_id]
        return {
            "chapter": ch,
            "pages": ch_pages,
            "figures": figs,
            "tables": tables,
        }

    def get_page(self, pdf_page: int) -> dict[str, Any] | None:
        page = self.page_map.get(pdf_page)
        if not page:
            return None
        figs = [f for f in self.manifest.get("figures", []) if f["pdf_page"] == pdf_page]
        tables = [t for t in self.manifest.get("tables", []) if t["pdf_page"] == pdf_page]
        return {
            **page,
            "figures": figs,
            "tables": tables,
        }

    def search_text(self, query: str, chapter_id: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        q = query.strip()
        if not q:
            return []
        pattern = re.compile(re.escape(q), re.IGNORECASE)
        results: list[dict[str, Any]] = []
        for p in self.pages:
            if chapter_id and p["chapter_id"] != chapter_id:
                continue
            if p["pdf_page"] <= 2:
                continue
            text = p.get("text", "")
            m = pattern.search(text)
            if m:
                start = max(0, m.start() - 110)
                end = min(len(text), m.end() + 180)
                snippet = text[start:end].replace("\n", " ")
                if start > 0:
                    snippet = "..." + snippet
                if end < len(text):
                    snippet = snippet + "..."
                count = len(pattern.findall(text))
                results.append(
                    {
                        "pdf_page": p["pdf_page"],
                        "book_page": p["book_page"],
                        "chapter_id": p["chapter_id"],
                        "chapter_number": p["chapter_number"],
                        "chapter_title": p["chapter_title"],
                        "section": p["section"],
                        "match_count": count,
                        "snippet": snippet,
                    }
                )
        results.sort(key=lambda r: r["match_count"], reverse=True)
        return results[:limit]

    def get_figures(self, chapter_id: str | None = None) -> list[dict[str, Any]]:
        figs = self.manifest.get("figures", [])
        if chapter_id:
            figs = [f for f in figs if f["chapter_id"] == chapter_id]
        return figs

    def get_tables(self, chapter_id: str | None = None) -> list[dict[str, Any]]:
        tables = self.manifest.get("tables", [])
        if chapter_id:
            tables = [t for t in tables if t["chapter_id"] == chapter_id]
        return tables


@lru_cache(maxsize=1)
def get_book_service() -> BookService:
    return BookService()
