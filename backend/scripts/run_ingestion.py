from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import init_db
from app.ingestion.chunker import build_chunks
from app.ingestion.indexer import build_indexes
from app.ingestion.pdf_extractor import extract_book


def main() -> None:
    t0 = time.time()
    print("[1/4] Initializing SQLite database...")
    init_db()

    print("[2/4] Extracting PDF text, structure, figures, tables, and page numbers...")
    extracted = extract_book(render_figures=True)
    manifest = extracted["manifest"]
    pages = extracted["pages"]
    print("Manifest stats:", manifest["stats"])

    print("[3/4] Building page-attributed overlapping chunks...")
    chunks = build_chunks(pages)
    print(f"Total chunks created: {len(chunks)}")

    print("[4/4] Building ChromaDB dense vectors + BM25 sparse index...")
    idx_info = build_indexes(chunks)
    print("Index info:", idx_info)
    print(f"Completed full ingestion in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
