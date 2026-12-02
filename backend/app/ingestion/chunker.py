from __future__ import annotations

import json
import re
from typing import Any

from ..config import PROCESSED_DIR


def word_count(text: str) -> int:
    return len(text.split())


def build_chunks(pages: list[dict[str, Any]], target_words: int = 280, overlap_words: int = 55) -> list[dict[str, Any]]:
    """Build chapter-scoped, page-attributed overlapping chunks."""
    chunks: list[dict[str, Any]] = []
    chunk_counter = 0

    # Group pages by chapter_id while skipping empty cover/half-title/TOC noise if desired (keep TOC/Preface/Index lightly tagged)
    for page in pages:
        pdf_page = page["pdf_page"]
        book_page = page["book_page"]
        ch_id = page["chapter_id"]
        ch_num = page["chapter_number"]
        ch_title = page["chapter_title"]
        blocks = page.get("blocks", [])

        if not blocks or pdf_page <= 2:
            continue

        # Skip raw Contents/Index page listings from main RAG noise? Keep Preface & Contributors, tag Index separately
        is_index = ch_id == "index"
        is_toc = ch_id == "contents"
        if is_toc:
            continue

        # Accumulate blocks on this page into chunks of ~target_words
        cur_blocks: list[dict[str, Any]] = []
        cur_words = 0

        def flush_chunk(block_list: list[dict[str, Any]]) -> None:
            nonlocal chunk_counter
            if not block_list:
                return
            text = "\n\n".join(b["text"] for b in block_list).strip()
            if len(text) < 40:
                return
            chunk_counter += 1
            sections_present = []
            for b in block_list:
                s = b.get("section") or page["section"]
                if s and s not in sections_present:
                    sections_present.append(s)
            active_section = sections_present[-1] if sections_present else page["section"]
            btypes = sorted({b["type"] for b in block_list})
            is_ref = all(b["type"] == "reference" for b in block_list) or active_section.lower() == "references"

            # Rich contextual header stored for retrieval embedding (separate from verbatim display text)
            prefix = f"Chapter {ch_num}: {ch_title}" if ch_num is not None else ch_title
            embed_text = f"[{prefix} | Section: {active_section} | PDF p.{pdf_page}, Book p.{book_page}]\n{text}"

            chunks.append(
                {
                    "chunk_id": f"chunk_{chunk_counter:05d}",
                    "chapter_id": ch_id,
                    "chapter_number": ch_num,
                    "chapter_title": ch_title,
                    "section": active_section,
                    "pdf_page": pdf_page,
                    "book_page": book_page,
                    "text": text,
                    "embed_text": embed_text,
                    "word_count": word_count(text),
                    "block_types": btypes,
                    "is_reference": is_ref,
                    "is_index": is_index,
                }
            )

        for b in blocks:
            bw = word_count(b["text"])
            if cur_blocks and (cur_words + bw > target_words) and cur_words >= 120:
                flush_chunk(cur_blocks)
                # Keep trailing block(s) up to overlap_words for continuity on the same page
                overlap_blocks: list[dict[str, Any]] = []
                ow = 0
                for prev_b in reversed(cur_blocks):
                    pw = word_count(prev_b["text"])
                    if ow + pw <= overlap_words or not overlap_blocks:
                        overlap_blocks.insert(0, prev_b)
                        ow += pw
                    else:
                        break
                cur_blocks = overlap_blocks
                cur_words = ow
            cur_blocks.append(b)
            cur_words += bw

        flush_chunk(cur_blocks)

    (PROCESSED_DIR / "chunks.json").write_text(
        json.dumps(chunks, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return chunks
