# The Living Book — An Immersive AI-Powered Book Intelligence Platform

An interactive AI-powered knowledge, reading, research, and spaced-repetition learning platform built directly around the 764-page Springer textbook:

> **Scanning Transmission Electron Microscopy: Imaging and Analysis**  
> Edited by **Stephen J. Pennycook** and **Peter D. Nellist** (Springer, 2011 · e-ISBN `978-1-4419-7200-2` · DOI `10.1007/978-1-4419-7200-2`)

---

## Architecture

```text
living-book-stem/
├── data/
│   ├── source/          # Read-only copy of 978-1-4419-7200-2.pdf (original untouched)
│   ├── processed/       # Extracted pages, TOC, chunks, figures, chapter intelligence, KG, visuals, learn bank
│   ├── index/           # Persistent ChromaDB vector store + BM25 sparse index
│   ├── db/              # SQLite database (notes, bookmarks, highlights, reading progress, SRS, quiz attempts)
│   └── eval/            # 55-question RAG evaluation dataset & verified benchmark results
├── backend/             # Python FastAPI + Hybrid RAG + Citation Verifier
└── frontend/            # React + TypeScript + Tailwind CSS + Framer Motion + React Flow + Recharts
```

## Key Engineering & RAG Features

1. **High-Precision PDF Ingestion (`backend/app/ingestion/pdf_extractor.py`)**
   - Extracts all 764 PDF pages, preserving both **PDF page numbers** (`1–764`) and **printed book page numbers** taken from the PDF's embedded page labels (`i–xii`, `1–762`). The PDF omits blank pages between chapters, so printed numbers are *not* `pdf_page − 11`.
   - Parses the 341-item structural TOC across all 18 chapters, front matter, and index.
   - Normalizes ligatures and end-of-line hyphenation while preserving equations, tables, references, and **418 figures** (rendering **338 cropped figure images**; 2 captions, Figures 13–1 and 13–2, are not detected — see `INGESTION_VALIDATION_REPORT.md`).
2. **Hybrid Retrieval + Neural Cross-Encoder Reranking (`backend/app/rag/retriever.py`)**
   - **Dense Semantic Retrieval**: `sentence-transformers/all-MiniLM-L6-v2` indexed in persistent **ChromaDB**.
   - **Sparse Lexical Retrieval**: `BM25Okapi` preserving STEM acronyms, chemical formulas (`SrTiO3`, `Ca3Co4O9`), and aberration notation (`C3,0`, `HAADF`, `Ronchigram`).
   - **Reciprocal Rank Fusion (RRF)** + **Cross-Encoder Reranking** (`cross-encoder/ms-marco-MiniLM-L-6-v2`) with comparison query decomposition and multi-chapter diversity.
3. **Citation Verifier & Abstention Gate (`backend/app/rag/verifier.py`, `pipeline.py`)**
   - Pre-generation relevance gate rejects out-of-book queries before synthesis.
   - Post-generation claim verifier checks every cited `pdf_page` and verifies verbatim quotes directly against the extracted page text (`pages.json`). Claims whose quote cannot be found are shown with the nearest real sentence and explicitly marked *not verbatim*; inline “PDF p.N” references outside the retrieved evidence are marked `[unverified page]`.
   - Responds explicitly with `"I could not find sufficient evidence for this answer in the book."` when evidence is absent or weak.
4. **8 Integrated Workspaces**
   - **Home**: Book atlas across all 18 chapters, corpus telemetry, reading progress, weak-topic alerts.
   - **Read**: Editorial clean reader + Original PDF page viewer, TOC, full-book search, paragraph-click AI actions, highlights, bookmarks, notes, and per-chapter **Chapter Intelligence** dossiers.
   - **Explore**: Interactive **React Flow** Knowledge Universe spanning all 18 chapters with topic & chapter filters.
   - **Ask AI**: Grounded AI Book Companion with Intuitive → Technical explanations, clickable page citations, inline figures, and expandable Evidence & Verification Panel.
   - **Learn**: SM-2 spaced repetition flashcards, adaptive MCQ/concept quizzes, and Recharts weak-topic analytics.
   - **Research**: Cross-chapter comparison matrix and book-wide theme investigator with SQLite research note saving.
   - **Visual Studio**: Interactive STEM flowcharts, timelines, Ronchigram/EELS process pipelines, and modality comparison matrices.
   - **My Library**: Persistent notes, bookmarks, highlights, and saved AI insights.

---

## Local Setup & Run Instructions

### 1. Environment configuration
Copy `.env.example` to `backend/.env` and add at least one Gemini key:
```powershell
Copy-Item .env.example backend\.env
```

| Variable | Required | Purpose |
|---|---|---|
| `GEMINI_API_KEY` / `GEMINI_API_KEYS` / `GEMINI_API_KEY_<NAME>` | yes, for AI features | One key, a comma-separated pool, or several named keys. Without a key, Ask AI returns retrieved passages only. |
| `GEMINI_MODELS` | no | Fallback order of Gemini models |
| `LLM_TIMEOUT_SECONDS` / `LLM_TOTAL_BUDGET_SECONDS` | no | Per-request timeout / hard cap across all model+key fallbacks (default 60 s) |
| `CORS_ORIGINS` | no | Comma-separated browser origins allowed to call the API directly (default: the Vite dev origins) |
| `BOOK_PDF_PATH`, `DATABASE_PATH`, `CHROMA_PATH`, `PROCESSED_DIR` | no | Data locations (relative paths resolve against `backend/`) |

Keys are sent in the `x-goog-api-key` header, never in URLs or logs.

### 2. Backend
```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010
```
The processed data and indexes are already in `data/`. Rebuilding from the PDF is only needed if the extractor changes:
```powershell
.\.venv\Scripts\python.exe scripts\run_ingestion.py           # full rebuild (re-embeds everything)
.\.venv\Scripts\python.exe scripts\migrate_page_labels.py     # page-label/figure fix only; keeps chunk IDs
```
There is no schema migration tool; `init_db()` creates any missing SQLite table on startup (`generated_learn_items` was added by the audit).

### 3. Frontend
```powershell
cd frontend
npm install
npm run dev
```
Open `http://127.0.0.1:5175`. Vite proxies `/api` and `/figures` to `http://127.0.0.1:8010`; override with `VITE_API_TARGET` / `VITE_PORT` if those ports are taken.

### 4. Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest tests -m "not slow"   # ~45 s: data validation, verifier, pipeline, API
.\.venv\Scripts\python.exe -m pytest tests -m slow         # ~75 s: real ChromaDB/BM25/model retrieval
cd ..\frontend; npx tsc -b --noEmit
```
Tests use a throw-away SQLite file and never call the real LLM.

### 5. RAG evaluation (independent, gold-labelled)
```powershell
cd backend
.\.venv\Scripts\python.exe scripts\rag_eval.py          # retrieval metrics only (no LLM)
.\.venv\Scripts\python.exe scripts\rag_eval.py --e2e    # + end-to-end answers via Gemini
.\.venv\Scripts\python.exe scripts\audit_grounding.py   # page-support audit of pre-generated study content
```
Results go to `data/eval/rag_eval_results.json` and are shown on the Home dashboard. The older `scripts/run_evaluation.py` and `data/eval/eval_results.json` are kept for history only: their "citation accuracy" counted any existing page number as correct.

See `AUDIT_REPORT.md`, `FEATURE_TEST_REPORT.md`, `RAG_EVALUATION_REPORT.md`, `INGESTION_VALIDATION_REPORT.md` and `FINAL_STATUS.md` for the 2026-11-25 audit.
