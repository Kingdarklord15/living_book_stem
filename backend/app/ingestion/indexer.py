from __future__ import annotations

import json
import pickle
import re
from pathlib import Path
from typing import Any

import chromadb
from rank_bm25 import BM25Okapi
from sentence_transformers import SentenceTransformer

from ..config import CHROMA_PATH, EMBEDDING_MODEL, INDEX_DIR, PROCESSED_DIR

COLLECTION_NAME = "stem_book_chunks"


def tokenize_for_bm25(text: str) -> list[str]:
    # Preserve chemical formulas, hyphenated STEM terms (HAADF, Z-contrast, SrTiO3, C3,0, EELS)
    tokens = re.findall(r"[a-zA-Z0-9]+(?:[-_][a-zA-Z0-9]+)*", text.lower())
    expanded: list[str] = []
    for t in tokens:
        expanded.append(t)
        if "-" in t:
            expanded.extend(part for part in t.split("-") if part)
    return expanded


def build_indexes(chunks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    CHROMA_PATH.mkdir(parents=True, exist_ok=True)

    if chunks is None:
        chunks = json.loads((PROCESSED_DIR / "chunks.json").read_text(encoding="utf-8"))

    # 1. Build BM25 sparse index
    corpus_tokens = [tokenize_for_bm25(c["embed_text"]) for c in chunks]
    bm25 = BM25Okapi(corpus_tokens)
    bm25_payload = {
        "bm25": bm25,
        "chunk_ids": [c["chunk_id"] for c in chunks],
    }
    with open(INDEX_DIR / "bm25_index.pkl", "wb") as f:
        pickle.dump(bm25_payload, f)

    # 2. Build ChromaDB dense vector index
    embedder = SentenceTransformer(EMBEDDING_MODEL)
    client = chromadb.PersistentClient(path=str(CHROMA_PATH))
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    collection = client.create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )

    batch_size = 128
    total = len(chunks)
    for start in range(0, total, batch_size):
        batch = chunks[start : start + batch_size]
        texts = [c["embed_text"] for c in batch]
        embeddings = embedder.encode(texts, normalize_embeddings=True, show_progress_bar=False).tolist()
        ids = [c["chunk_id"] for c in batch]
        metadatas = [
            {
                "chapter_id": c["chapter_id"],
                "chapter_number": c["chapter_number"] if c["chapter_number"] is not None else -1,
                "chapter_title": c["chapter_title"],
                "section": c["section"],
                "pdf_page": int(c["pdf_page"]),
                "book_page": str(c["book_page"]),
                "is_reference": bool(c["is_reference"]),
                "is_index": bool(c["is_index"]),
                "word_count": int(c["word_count"]),
            }
            for c in batch
        ]
        documents = [c["text"] for c in batch]
        collection.add(
            ids=ids,
            embeddings=embeddings,
            metadatas=metadatas,
            documents=documents,
        )

    return {
        "total_chunks_indexed": total,
        "chroma_collection": COLLECTION_NAME,
        "bm25_path": str(INDEX_DIR / "bm25_index.pkl"),
    }
