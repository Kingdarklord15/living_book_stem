"""Integration tests against the real ChromaDB + BM25 indexes and models (slow: ~1 min load)."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def retriever():
    from app.rag.retriever import get_retriever

    return get_retriever()


def test_index_consistency(retriever):
    assert retriever.collection.count() == len(retriever.chunks)
    assert len(retriever.bm25_chunk_ids) == len(retriever.chunks)
    sample = retriever.collection.get(ids=[retriever.chunks[500]["chunk_id"]], include=["metadatas"])
    assert sample["metadatas"][0]["book_page"] == retriever.chunks[500]["book_page"]


@pytest.mark.parametrize(
    "query,expected_chapter,expected_pages",
    [
        ("Who built the first STEM in Berlin in 1937?", "ch-1", {12}),
        ("How is source brightness defined as current per unit area per unit solid angle?", "ch-2", {111}),
        ("What is the dynamic form factor in ELNES theory?", "ch-5", {218, 219, 220, 221}),
        ("What is the missing wedge in electron tomography?", "ch-8", {365, 367, 368, 385, 386}),
        ("medium-range order in amorphous materials fluctuation microscopy", "ch-18", {727, 728}),
    ],
)
def test_retrieves_correct_chapter_and_page(retriever, query, expected_chapter, expected_pages):
    hits = retriever.retrieve(query=query, top_k=10)
    assert hits[0]["chapter_id"] == expected_chapter
    assert expected_pages & {h["pdf_page"] for h in hits[:5]}


def test_chapter_filter_is_respected(retriever):
    hits = retriever.retrieve(query="aberration correction", chapter_id="ch-15", top_k=8)
    assert hits and all(h["chapter_id"] == "ch-15" for h in hits)


def test_references_and_index_excluded_by_default(retriever):
    hits = retriever.retrieve(query="Ronchigram aberration measurement", top_k=10)
    assert not any(h.get("is_index") or h.get("is_reference") for h in hits)


def test_comparison_query_spans_chapters(retriever):
    hits = retriever.retrieve(query="Compare EELS and X-ray energy-dispersive spectrometry", top_k=8, diverse_chapters=True)
    assert len({h["chapter_id"] for h in hits}) >= 2


def test_empty_and_nonsense_queries_do_not_crash(retriever):
    assert isinstance(retriever.retrieve(query="", top_k=5), list)
    assert isinstance(retriever.retrieve(query="zzqx qqzv", top_k=5), list)
