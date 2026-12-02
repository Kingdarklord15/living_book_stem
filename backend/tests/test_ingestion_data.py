"""Validates the processed book data against the original PDF (ingestion regression tests)."""
from __future__ import annotations

import json
import re
from functools import lru_cache

import pymupdf
import pytest

from app.config import BOOK_PDF_PATH, PROCESSED_DIR


@lru_cache(maxsize=None)
def load(name: str):
    return json.loads((PROCESSED_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def doc():
    if not BOOK_PDF_PATH.exists():
        pytest.skip("source PDF not present")
    d = pymupdf.open(str(BOOK_PDF_PATH))
    yield d
    d.close()


def test_every_pdf_page_extracted_in_order(doc):
    pages = load("pages.json")
    assert len(pages) == len(doc) == 764
    assert [p["pdf_page"] for p in pages] == list(range(1, 765))


def test_book_page_numbers_match_pdf_page_labels(doc):
    """Regression for B-01: printed page numbers were computed as pdf_page-11 and drifted by up
    to 9 pages because the PDF omits blank pages between chapters."""
    pages = load("pages.json")
    wrong = [
        (p["pdf_page"], p["book_page"], doc[p["pdf_page"] - 1].get_label())
        for p in pages
        if p["pdf_page"] > 1 and p["book_page"] != doc[p["pdf_page"] - 1].get_label()
    ]
    assert wrong == []


def test_toc_sections_and_chapter_ranges_use_labels(doc):
    man = load("book_manifest.json")
    for ch in man["chapters"]:
        assert ch["book_start_page"] == doc[ch["pdf_start_page"] - 1].get_label() or ch["pdf_start_page"] == 1
        for sec in ch["sections"]:
            assert sec["book_page"] == doc[sec["pdf_page"] - 1].get_label(), sec
    # Spot checks against the printed book
    by_id = {c["id"]: c for c in man["chapters"]}
    assert (by_id["ch-3"]["pdf_start_page"], by_id["ch-3"]["book_start_page"]) == (127, "117")
    assert (by_id["ch-18"]["pdf_start_page"], by_id["ch-18"]["book_start_page"]) == (727, "725")


def test_all_18_chapters_present_and_contiguous():
    man = load("book_manifest.json")
    chs = [c for c in man["chapters"] if c["number"] is not None]
    assert [c["number"] for c in chs] == list(range(1, 19))
    for a, b in zip(chs, chs[1:]):
        assert a["pdf_end_page"] + 1 == b["pdf_start_page"]
    assert man["stats"]["total_chapters"] == 18


def test_chunks_are_on_their_cited_page():
    pages = {p["pdf_page"]: p for p in load("pages.json")}
    chunks = load("chunks.json")
    assert len(chunks) > 1500
    ids = [c["chunk_id"] for c in chunks]
    assert len(ids) == len(set(ids))
    for c in chunks:
        assert c["text"][:120] in pages[c["pdf_page"]]["text"], c["chunk_id"]
        assert c["book_page"] == pages[c["pdf_page"]]["book_page"]
        assert c["chapter_id"] == pages[c["pdf_page"]]["chapter_id"]


def test_chunk_overlap_is_bounded():
    chunks = load("chunks.json")
    by_page: dict[int, list[str]] = {}
    for c in chunks:
        by_page.setdefault(c["pdf_page"], []).append(c["text"])
    # Exact duplicate chunks on the same page would indicate a chunker bug
    for texts in by_page.values():
        assert len(texts) == len(set(texts))


def test_figures_are_on_their_page_and_in_their_chapter(doc):
    man = load("book_manifest.json")
    figs = man["figures"]
    assert len(figs) >= 418  # 408 before the caption-regex fix (B-02)
    assert len({f["figure_id"] for f in figs}) == len(figs)
    for f in figs:
        txt = doc[f["pdf_page"] - 1].get_text()
        assert f["figure_id"].replace("-", "–") in txt or f["figure_id"] in txt
        assert f["figure_id"].startswith(f"Figure {f['chapter_number']}-")
    ids = {f["figure_id"] for f in figs}
    for recovered in ("Figure 4-13", "Figure 7-22", "Figure 16-3", "Figure 13-21"):
        assert recovered in ids


def test_figure_images_exist():
    from app.config import FIGURES_DIR

    for f in load("book_manifest.json")["figures"]:
        if f.get("image_filename"):
            assert (FIGURES_DIR / f["image_filename"]).exists(), f["image_filename"]


def test_no_glyph_corruption():
    for p in load("pages.json"):
        assert "�" not in p["text"]
        assert not re.search(r"[-]", p["text"])
        assert "ﬁ" not in p["text"]  # 'fi' ligature should be normalized
