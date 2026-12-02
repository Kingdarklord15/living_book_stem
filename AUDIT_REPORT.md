# Audit Report: The Living Book

**Scope:** full audit of `living-book-stem/` (backend, frontend, data, ingestion, RAG, evaluation), carried out on 2026-11-25.
**Method:** I read every backend module and the main frontend files, ran the app, called every API endpoint, drove the UI in a browser at desktop, tablet and mobile sizes, validated the processed data against the PDF, and built an independent evaluation.
**Backups:** taken before any change, in `.audit_backup/pre_audit_2026-11-25.tgz` (code, processed data, DB, eval) and `.audit_backup/pre_audit_index_2026-11-25.tgz` (ChromaDB and BM25).

## 1. Architecture

```text
                ┌─────────────────────────── frontend (React 18 + TS + Vite + Tailwind) ────────────────────────────┐
                │ App.tsx  → Home · Reader · Explore(React Flow) · Ask AI · Learn(Recharts) · Research · Studio · Library │
                │ api/client.ts  (fetch, same-origin /api and /figures via Vite proxy)                                  │
                └──────────────────────────────────────────────┬────────────────────────────────────────────────────────┘
                                                               │ HTTP JSON
┌───────────────────────────── backend (FastAPI, app/main.py, api/routes.py) ─────────────────────────────────────────┐
│ BookService ── pages.json / book_manifest.json (reader, search, figures, tables)                                    │
│ PyMuPDF ───── data/source/*.pdf (page images)                                                                       │
│ pipeline.answer_question ─┬─ BookRetriever ─┬─ ChromaDB (data/index/chroma_db, MiniLM-L6 cosine)                    │
│ (Ask AI, passage actions) │                 ├─ BM25Okapi (data/index/bm25_index.pkl)                                │
│                           │                 └─ CrossEncoder ms-marco-MiniLM-L-6 rerank (+ RRF, query decomposition)  │
│                           ├─ llm.call_gemini_json ── Gemini REST (model × key fallback, x-goog-api-key header)       │
│                           └─ verifier ── verbatim quote check against pages.json                                    │
│ IntelligenceService ─ chapter_intelligence / knowledge_graph / visual_studio .json (pre-generated) + research LLM   │
│ LearnService ──────── learn_bank.json (pre-generated) + generated_learn_items (SQLite) + SM-2 + analytics            │
│ db.py ─────────────── SQLite data/db/living_book.db (progress, bookmarks, highlights, notes, insights, srs, quizzes)   │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
Offline pipeline: scripts/run_ingestion.py → pdf_extractor → chunker → indexer (Chroma + BM25)
                  scripts/generate_book_intelligence.py → Gemini → chapter_intelligence / learn_bank / KG / visual_studio
                  scripts/rag_eval.py (new), audit_grounding.py (new), migrate_page_labels.py (new)
```

**Data flow for a question:** query → decomposition and STEM synonym expansion → dense and BM25 search (top 35 each) → RRF → cross-encoder rerank of 48 candidates → top 8–14 chunks → relevance gate (abstains if evidence is irrelevant) → Gemini JSON answer with `claims[]` (chunk_id, pdf_page, verbatim_quote) → verifier drops claims citing passages that weren't retrieved and checks each quote against the page text → inline page refs sanitised → confidence calibrated → response with citations and evidence.

**Not present:** authentication or multi-user isolation (single local user by design); a migration framework (`init_db` uses `CREATE TABLE IF NOT EXISTS`); OCR (not needed, since every page has a text layer).

## 2. Findings and fixes

Severity: **Critical** = wrong or fabricated scholarly output shown to users; **High** = broken feature or misleading claim; **Medium** = degraded behaviour or security hardening; **Low** = polish.

| ID | Severity | Area | Finding (evidence) | Status |
|---|---|---|---|---|
| B-01 | **Critical** | Ingestion | Printed page numbers computed as `pdf_page − 11`, which drifts up to 9 pages because the PDF omits blank pages. Wrong on all chapter openers, **291/319 TOC sections**, 50 chunk headers and ~160 derived items (INGESTION_VALIDATION_REPORT §2). | **Fixed**: PDF page labels + migration; tests added |
| B-03 | **Critical** | RAG verifier | `quote_verified: True` hard-coded. When the model's quote was not in the book, a heuristically chosen sentence was substituted and still labelled verified (`verifier.py`). | **Fixed**: real flag + `support_type`; UI says "not verbatim"; confidence downgraded; tests |
| B-04 | **Critical** | RAG pipeline | Inline references in answer prose ("(Ch. 6, PDF p.270)") were never checked; only structured claims were. | **Fixed**: `sanitize_inline_page_refs` marks refs outside the retrieved evidence as `[unverified page]`; seen working live in Research Lab |
| B-05 | **High** | Evaluation | The dashboard's "82 % RAG citation accuracy" counted a citation correct if its page number **existed in the book**. The quote check re-verified sentences the verifier had itself substituted. The "0 % hallucination" figure was derived from these. The synonym map is also tuned to the eval questions (e.g. "Radon transform 1917"). | **Fixed**: new gold-page eval (`scripts/rag_eval.py`); dashboard shows the independent metrics; legacy file no longer surfaced |
| B-06 | **High** | Content | Visual Studio diagrams were generated from a list of concept *names* only, so details came from the model's own knowledge: a wrong date (1989 vs the book's 1988), "Z^1.7–Z²" (book: Z², p.31), invented resolution figures (0.2–0.5 nm, 0.5–1 nm …), anachronistic "PED/4D-STEM", "Liouville". | **Fixed**: 10 evidence-based corrections with `audit_note` (`scripts/fix_visual_studio_content.py`) |
| B-07 | **High** | Content | Chapter intelligence, learn bank, KG and diagrams: pages were silently clamped to the chapter start when the model gave an invalid page, and every quotation was marked `verified: True` without checking. | **Audited**: all 54 quotations are in fact verbatim. 655/718 page refs have term support; 15 re-anchored; the rest are flagged amber in the UI (`audit_grounding.py`) |
| B-08 | **High** | Knowledge graph | 2 `builds_on` edges reversed; "Aberration Correction" attributed to Ch. 13 p.552 (no corrector content). | **Fixed** (`fix_knowledge_graph.py`) |
| B-09 | **High** | Learn | No way to generate flashcards or MCQs; the app served a fixed pre-generated bank (54 + 54). | **Added**: `POST /api/learn/generate` — book passages → LLM → items kept only if their evidence quote is verbatim in the cited passage; stored in SQLite; UI form |
| B-10 | **High** | Reader (mobile/tablet) | TOC opened by default and left **87 px** for text at 375 px width. The notes and passage-AI panel was `hidden` below 1280 px, so it was unreachable on tablets and phones. Fixed menu button overlapped headers. | **Fixed**: overlay TOC, bottom-sheet panel, content offset |
| B-11 | **High** | LLM fallback | When Gemini failed, the response claimed `has_sufficient_evidence: true` and leaked internal error text ("LLM temporarily unavailable: All Gemini attempts failed: … HTTP 503"). | **Fixed**: labelled "AI generator unavailable — retrieved passages only", no leak, test |
| B-02 | Medium | Ingestion | 10 figure captions dropped (no period after the number, or merged text block). | **Fixed** (408 → 418); 2 still missed |
| B-12 | Medium | Research | Compare's `chapter_perspectives` passed through unverified chunk IDs, pages and quotes; unknown chapter IDs gave "Chapter None". | **Fixed**: perspectives verified/neutralised; invalid chapters → 400 |
| B-13 | Medium | Security | CORS `allow_origins=["*"]` with credentials: any website open in the browser could read or delete notes on this unauthenticated API. | **Fixed**: origin allow-list (`CORS_ORIGINS`), test |
| B-14 | Medium | Security | Gemini API key sent in the URL query string (URLs reach proxy and HTTP-client logs). | **Fixed**: `x-goog-api-key` header; httpx INFO logging silenced; test |
| B-15 | Medium | Reliability | `LLM_TOTAL_BUDGET_SECONDS` documented but never read. A full outage could block a request for minutes (3 models × 4 keys × 15–25 s, ×3 parse retries). | **Fixed**: hard 60 s budget across fallbacks |
| B-16 | Medium | API | No input validation: page 0/10000 accepted for progress/bookmarks, quiz `selected_index` unchecked, unbounded text sizes, free-form `action`. | **Fixed**: Pydantic bounds; 400/422; tests |
| B-17 | Medium | RAG | Every question of ≤ 14 words in a conversation counted as a follow-up and was merged with the *first* question for retrieval, so topic switches retrieved the old topic. | **Fixed**: only anaphoric questions; test |
| B-18 | Medium | RAG | Multi-part questions with partial evidence were refused outright (eval q33). | **Fixed**: prompt allows answering the supported part plus an explicit uncertainty note |
| B-19 | Medium | Library | No note editing and no search; deletes had no confirmation; errors were silently swallowed. | **Fixed**: `PUT /api/library/notes/{id}`, edit UI, search, confirm, error banners |
| B-20 | Medium | Reader | No zoom on the original PDF view; page count hard-coded to 764; no go-to-page; page-load, search, AI and highlight failures were unhandled promise rejections. | **Fixed** |
| B-21 | Medium | Performance | Page-image endpoint re-opened the 38 MB PDF on every request. | **Fixed**: cached document + lock, zoom param, cache header |
| B-22 | Low | Ask AI | Conversation lost on refresh; save-insight errors swallowed; error turns sent back as chat history. | **Fixed** (local persistence, capped at 40 turns) |
| B-23 | Low | Dashboard | `|| 54` hard-coded fallbacks for card/quiz counts. | **Fixed** |
| B-24 | Low | Dev | Vite proxy target hard-coded; couldn't run beside another instance. | **Fixed**: `VITE_API_TARGET`, `VITE_PORT` |
| B-25 | Medium | Ingestion | The PDF's own bookmark text is corrupt for two TOC entries ("0-Al2O3" for α-Al2O3, p.474; "Nb0SrTiO3" for Nb–SrTiO3, p.503), so the reader TOC showed wrong titles. Found by the per-chapter validator. | **Fixed**: `TOC_TITLE_FIXES` in the extractor; verified in the UI |
| B-26 | Medium | Ask AI | "Related figures" were taken from *any* of up to 14 retrieved pages, so unrelated figures appeared (a Si ⟨110⟩ image and an SiC EELS figure under a graphene answer). | **Fixed**: figures only from cited pages; test; verified live |
| B-27 | **High** | Research | Both Research inputs were **prefilled with example text as their value** (not placeholder), so typed queries were appended to the example. Both research runs in my first pass actually sent concatenated queries. | **Fixed**: empty inputs with placeholders; re-tested with clean queries |
| O-01 | Medium | Ingestion | 1,179 unmapped math glyphs; stacked equations scrambled. | **Open** (see INGESTION report §6) |
| O-02 | Medium | Performance | Retrieval median ~3 s on CPU (cross-encoder on 48 candidates × sub-queries); cold start ~40 s (torch import + model load, HF Hub contacted). | **Open** |
| O-03 | Low | Performance | Single 940 KB JS bundle (274 KB gzip). | **Open**: code-split pages with `React.lazy` |
| O-04 | Low | Dependencies | Dev-only: vite ≤ 6.4.3 / esbuild ≤ 0.24.2 advisory GHSA-67mh-4wv8-2f99. Fix needs a Vite major upgrade. Production deps: 0 vulnerabilities. | **Open** |
| O-05 | Low | Content | Visual Studio diagrams and knowledge graph are static, pre-generated content; there is no on-demand diagram generation. Ch. 6 has no KG node. | **Open** (documented) |
| O-06 | Low | Code | `@app.on_event` deprecated; `generate_book_intelligence.py` still clamps invalid pages (only matters on regeneration; run `audit_grounding.py --apply` afterwards). | **Open** |

## 2b. Background-task failures and port ownership (infrastructure, not application bugs)

The session ran servers as background tasks. Eight tasks ended in a non-success state. They are listed here with their actual causes. The raw task outputs only hold the exit codes (the servers wrote to log files, and the error text was captured from those at the time).

| Task | What it was | Status | Root cause (evidence) | Class |
|---|---|---|---|---|
| `b1uio2g9i` | backend on 8010 | exit 3 | `[Errno 10048] error while attempting to bind on address ('127.0.0.1', 8010)`. Port already held by a living-book backend started **23-11-2026 15:00** (PID 28520/28112) outside this session, running **pre-audit code** | Infra: port conflict |
| `beg2xcdvb` | Vite on 5175 | exit 1 | `Error: Port 5175 is already in use`. Held by the same 2-day-old instance's Vite (PID 29740, bound to IPv6 `::1` only) | Infra: port conflict |
| `byeksxdij` | Vite on 5176 | exit 1 | `Error: Port 5176 is already in use`. Held by **my own** earlier Vite: stopping task `b32o66wue` killed only the bash/npx wrapper, and its `node vite.js` child kept running | Infra: orphaned child (my tooling) |
| `b32o66wue`, `b2epb0s84`, `b4rmijmq0`, `b4pb1svns`, `b3d99ekt1` | Vite 5176 / backend 8011 / Vite 5177 / backend 8012 / Vite 5178 | killed | Deliberately stopped by me to restart on patched code. The three Vite ones left orphaned node processes (5176/5177/5178 kept answering) | Intentional; orphans cleaned |
| `bb4yollzs`, `bc80vjr89` | backend 8013 (twice) | exit 1 | Deliberately force-killed (`taskkill /T /F`) to restart the final backend after late fixes | Intentional |
| `bb64v96ut` | fixed backend on 8010 (after the stale one was stopped, with your approval) | exit 3 | `[Errno 10048]` bind error on 8010. Within one second of the stale backend being stopped, **the Antigravity IDE language server (PID 29444)**, which supervises this project's backend, relaunched it on 8010 (PID 11880, started 04:03:30) and won the race for the port. That relaunch loaded the current code from disk; fix-specific probes confirmed it serves all fixes | Infra: external supervisor |
| `bcgheam4h` | fixed Vite on 5175 (`npm run dev`) | exit 127 | Git Bash's `npm` shim exited after spawning Vite. The Vite server (PID 38232, 04:04) kept running and serves 5175 correctly | Infra: shell wrapper artefact |
| `b1c9bodeh`, `bpvq5z2zg` | duplicate Vite 5179 / backend 8013 | exit 1 | Deliberately stopped at the end so only the canonical 8010/5175 pair remains | Intentional |

**None of these 12 non-success tasks were application failures, and no test run failed.** Every pytest run in the session completed with exit 0; the last run was 57 passed, 0 failed. The application itself never crashed. The first backend did log `Application startup complete` before the bind error.

**Port ownership at the end of the audit** (by process command line; `netstat` shows these sockets with PID 0 from this sandbox):

| Port | Owner | Action |
|---|---|---|
| 8010 | Stale pre-audit backend (23-11 15:00) **stopped with your approval** → relaunched automatically by the Antigravity IDE (PID 29444) at 04:03:30 with **current, fixed code** | ✅ Serving the fixes (verified by probes) |
| 5175 | Stale pre-audit Vite stopped → fresh `npm run dev` (PID 38232) with current code, proxying to 8010 | ✅ Serving |
| 8013 / 5179 | this audit's verification instance | Used for acceptance, then stopped to leave one configuration |
| 5176, 5177, 5178 | my orphaned Vite processes | **Killed** (process trees 32164, 8556, 5368) |
| 8011, 8012 | my earlier backends | Stopped cleanly |
| 8020 + a Vite | a different project (`Desktop\cult`) | Untouched (unrelated) |

**Canonical configuration** (unchanged, as documented in the README): backend **8010**, frontend **5175**, Vite proxy → 8010. Set `VITE_API_TARGET` / `VITE_PORT` only to run a second copy alongside. **This is now the live configuration, running the audited code.** Note that the Antigravity IDE restarts the 8010 backend whenever it stops, so restart the backend from Antigravity (or stop its supervision) rather than fighting it from a terminal.

## 3. Security review

| Check | Result |
|---|---|
| SQL injection | All queries are parameterised; test inserts `x'); DROP TABLE notes; --` and reads it back intact. |
| XSS | React escapes all text; there is no `dangerouslySetInnerHTML` in the codebase. Note content with `<script>` is stored and rendered as text. |
| Path traversal | `/figures` uses Starlette `StaticFiles`; `..`, `%2F..` attempts return 404 (tested). |
| File uploads | None exist. |
| Secrets | `backend/.env` holds 4 Gemini keys. They are not in source and not in the frontend bundle; they are now sent by header and never logged. **Recommendation:** the project folder is inside OneDrive, and the home directory is a git repository with no `.gitignore` for this project. Make sure `backend/.env` is never committed or shared. |
| Auth/authorization | None (single-user local app). The API must not be exposed beyond localhost. |
| CORS | Allow-list (was wildcard). |
| Input validation | Pydantic bounds on all write endpoints. |
| Logs | LLM errors log model, key index and HTTP status only. |

## 4. Files changed

**Backend.** `app/ingestion/pdf_extractor.py`, `app/rag/{verifier,pipeline,llm}.py`, `app/services/{intelligence_service,learn_service}.py`, `app/api/routes.py`, `app/{config,db,main}.py`.

**New backend files.** `scripts/{migrate_page_labels,validate_ingestion,audit_grounding,rag_eval,fix_visual_studio_content,fix_knowledge_graph}.py` and `tests/` (4 files, 57 tests).

**Frontend.** `vite.config.ts`, `api/client.ts`, `types/book.ts`, `components/{CitationBadge,EvidencePanel}.tsx`, `App.tsx`, and all 8 pages.

**Data, regenerated or annotated.** `pages.json`, `book_manifest.json`, `references.json`, `chunks.json`, ChromaDB metadata (50 chunks), `bm25_index.pkl`, `chapter_intelligence.json`, `learn_bank.json`, `knowledge_graph.json`, `visual_studio.json`, 7 new figure PNGs.

**New eval files.** `data/eval/{gold_eval_dataset,rag_eval_results,grounding_audit,ingestion_validation}.json`.

**Not modified.** The source PDF, `data/db/living_book.db` schema (one table added), the legacy eval files.
