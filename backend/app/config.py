from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
load_dotenv(BACKEND_DIR / ".env")


def _resolve_path(env_key: str, default_rel: str) -> Path:
    val = os.getenv(env_key, "").strip()
    if val:
        p = Path(val)
        return p if p.is_absolute() else (BACKEND_DIR / p).resolve()
    return (PROJECT_ROOT / default_rel).resolve()


BOOK_PDF_PATH = _resolve_path("BOOK_PDF_PATH", "data/source/978-1-4419-7200-2.pdf")
DATABASE_PATH = _resolve_path("DATABASE_PATH", "data/db/living_book.db")
CHROMA_PATH = _resolve_path("CHROMA_PATH", "data/index/chroma_db")
PROCESSED_DIR = _resolve_path("PROCESSED_DIR", "data/processed")
FIGURES_DIR = PROCESSED_DIR / "figures"
EVAL_DIR = PROJECT_ROOT / "data" / "eval"
INDEX_DIR = PROJECT_ROOT / "data" / "index"

BACKEND_HOST = os.getenv("BACKEND_HOST", "127.0.0.1")
BACKEND_PORT = int(os.getenv("BACKEND_PORT", "8010"))

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").lower()
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.15"))
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "25"))
# Upper bound for one logical LLM call across all model/key fallbacks (previously documented in
# .env but never read, so a full outage could block a request for minutes).
LLM_TOTAL_BUDGET_SECONDS = float(os.getenv("LLM_TOTAL_BUDGET_SECONDS", "60"))

# Origins allowed to call the API from a browser (comma-separated). The Vite dev proxy is
# same-origin, so this only matters for direct cross-origin access.
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS",
        "http://127.0.0.1:5175,http://localhost:5175,http://127.0.0.1:5173,http://localhost:5173",
    ).split(",")
    if o.strip()
]

GEMINI_MODELS = [
    m.strip()
    for m in os.getenv(
        "GEMINI_MODELS",
        "gemini-3.5-flash-lite,gemini-flash-lite-latest,gemini-3-flash-preview,gemma-4-26b-a4b-it",
    ).split(",")
    if m.strip()
]


def get_gemini_keys() -> list[str]:
    keys: list[str] = []
    for k in [os.getenv("GEMINI_API_KEY", ""), os.getenv("GEMINI_API_KEYS", "")]:
        for part in k.split(","):
            if part.strip() and part.strip() not in keys:
                keys.append(part.strip())
    for env_name, env_val in sorted(os.environ.items()):
        if env_name.startswith("GEMINI_API_KEY_") and env_val.strip():
            if env_val.strip() not in keys:
                keys.append(env_val.strip())
    return keys


EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
RERANKER_MODEL = os.getenv("RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
TOP_K_DENSE = int(os.getenv("TOP_K_DENSE", "35"))
TOP_K_BM25 = int(os.getenv("TOP_K_BM25", "35"))
TOP_K_RERANK = int(os.getenv("TOP_K_RERANK", "10"))

BOOK_METADATA = {
    "title": "Scanning Transmission Electron Microscopy: Imaging and Analysis",
    "editors": ["Stephen J. Pennycook", "Peter D. Nellist"],
    "publisher": "Springer New York Dordrecht Heidelberg London",
    "year": 2011,
    "isbn_hardcover": "978-1-4419-7199-9",
    "e_isbn": "978-1-4419-7200-2",
    "doi": "10.1007/978-1-4419-7200-2",
    "total_pdf_pages": 764,
}
