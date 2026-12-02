"""Migration: re-derive printed book-page numbers from the PDF's embedded page labels.

Background (see AUDIT_REPORT.md, bug B-01): the original extractor computed printed page numbers
as ``pdf_page - 11``. The PDF omits blank verso pages between chapters, so this drifts by up to
9 pages (e.g. PDF p.727 is printed p.725, not 716). Chapter-opening pages and every TOC section
entry carried the wrong printed page. Text extraction itself was correct.

This script is idempotent and does NOT change any chunk text or chunk IDs:
  1. Re-runs PDF extraction (pages.json, book_manifest.json, references.json, figure images).
     Aborts if any page text differs from the existing pages.json.
  2. Patches book_page (+ embed_text header) in chunks.json; re-embeds only changed chunks in
     ChromaDB and updates their metadata; rebuilds the BM25 index.
  3. Patches book_page fields in chapter_intelligence.json, learn_bank.json,
     knowledge_graph.json and visual_studio.json using the pdf_page -> label map.

Usage:  .venv\\Scripts\\python.exe scripts\\migrate_page_labels.py
Take a backup of data/ first (the audit stored one in .audit_backup/).
"""
from __future__ import annotations

import json
import pickle
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import CHROMA_PATH, EMBEDDING_MODEL, INDEX_DIR, PROCESSED_DIR  # noqa: E402
from app.ingestion.indexer import COLLECTION_NAME, tokenize_for_bm25  # noqa: E402
from app.ingestion.pdf_extractor import extract_book  # noqa: E402


def _load(name: str) -> Any:
    return json.loads((PROCESSED_DIR / name).read_text(encoding="utf-8"))


def _save(name: str, data: Any) -> None:
    (PROCESSED_DIR / name).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _patch_book_pages(obj: Any, label_of: dict[int, str]) -> int:
    """Recursively set book_page = label_of[pdf_page] on every dict that has a valid pdf_page."""
    changed = 0
    if isinstance(obj, dict):
        p = obj.get("pdf_page")
        if isinstance(p, int) and p in label_of and "book_page" in obj and obj["book_page"] != label_of[p]:
            obj["book_page"] = label_of[p]
            changed += 1
        for v in obj.values():
            changed += _patch_book_pages(v, label_of)
    elif isinstance(obj, list):
        for v in obj:
            changed += _patch_book_pages(v, label_of)
    return changed


def main() -> None:
    old_pages = _load("pages.json")
    old_text = {p["pdf_page"]: p["text"] for p in old_pages}

    print("[1/3] Re-extracting PDF with page-label mapping ...")
    extracted = extract_book(render_figures=True)
    new_pages = extracted["pages"]
    diffs = [p["pdf_page"] for p in new_pages if old_text.get(p["pdf_page"]) != p["text"]]
    if diffs:
        raise SystemExit(f"Aborting: page text changed on {len(diffs)} pages (e.g. {diffs[:5]}). Run full ingestion instead.")
    label_of = {p["pdf_page"]: p["book_page"] for p in new_pages}
    print("    stats:", extracted["manifest"]["stats"])

    print("[2/3] Patching chunks, ChromaDB metadata/embeddings, BM25 ...")
    chunks = _load("chunks.json")
    changed_chunks: list[dict[str, Any]] = []
    for c in chunks:
        new_bp = label_of[c["pdf_page"]]
        new_embed = re.sub(r"Book p\.[^\]]*\]", f"Book p.{new_bp}]", c["embed_text"], count=1)
        if c["book_page"] != new_bp or c["embed_text"] != new_embed:
            c["book_page"] = new_bp
            c["embed_text"] = new_embed
            changed_chunks.append(c)
    _save("chunks.json", chunks)
    print(f"    chunks with corrected book_page: {len(changed_chunks)}")

    if changed_chunks:
        import chromadb
        from sentence_transformers import SentenceTransformer

        client = chromadb.PersistentClient(path=str(CHROMA_PATH))
        col = client.get_collection(COLLECTION_NAME)
        existing = col.get(ids=[c["chunk_id"] for c in changed_chunks], include=["metadatas"])
        meta_by_id = dict(zip(existing["ids"], existing["metadatas"]))
        embedder = SentenceTransformer(EMBEDDING_MODEL)
        embs = embedder.encode([c["embed_text"] for c in changed_chunks], normalize_embeddings=True, show_progress_bar=False).tolist()
        metas = []
        for c in changed_chunks:
            m = dict(meta_by_id.get(c["chunk_id"]) or {})
            m["book_page"] = str(c["book_page"])
            metas.append(m)
        col.update(ids=[c["chunk_id"] for c in changed_chunks], embeddings=embs, metadatas=metas)

    from rank_bm25 import BM25Okapi

    bm25 = BM25Okapi([tokenize_for_bm25(c["embed_text"]) for c in chunks])
    with open(INDEX_DIR / "bm25_index.pkl", "wb") as f:
        pickle.dump({"bm25": bm25, "chunk_ids": [c["chunk_id"] for c in chunks]}, f)

    print("[3/3] Patching derived intelligence files ...")
    for name in ["chapter_intelligence.json", "learn_bank.json", "knowledge_graph.json", "visual_studio.json"]:
        path = PROCESSED_DIR / name
        if not path.exists():
            continue
        data = _load(name)
        n = _patch_book_pages(data, label_of)
        # Chapter-level book ranges in chapter_intelligence
        if name == "chapter_intelligence.json":
            for ci in data:
                for key_pdf, key_bk in (("pdf_start_page", "book_start_page"), ("pdf_end_page", "book_end_page")):
                    if ci.get(key_pdf) in label_of and ci.get(key_bk) != label_of[ci[key_pdf]]:
                        ci[key_bk] = label_of[ci[key_pdf]]
                        n += 1
        _save(name, data)
        print(f"    {name}: {n} book_page fields corrected")
    print("Done.")


if __name__ == "__main__":
    main()
