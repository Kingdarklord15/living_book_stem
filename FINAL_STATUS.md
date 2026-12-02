# Final Status: The Living Book audit (2026-11-25)

> **Live URL: http://localhost:5175** (frontend) → backend http://127.0.0.1:8010, both running the audited code. Verified 04:05–04:15 on 2026-11-25: health 200; fix-specific probes pass; full user journey including Ask AI quotes checked against the raw original PDF; no console errors.

This is an honest summary. **The project is not "perfect".** It is a working, book-grounded app whose remaining weaknesses are listed below with evidence. Details are in `AUDIT_REPORT.md`, `FEATURE_TEST_REPORT.md`, `RAG_EVALUATION_REPORT.md` and `INGESTION_VALIDATION_REPORT.md`.

## 1. What works (verified)

* **Ingestion.** All 764 pages and all 18 chapters are extracted and validated chapter by chapter against the PDF: 18/18 structurally correct, 0 page-label errors, 319/319 TOC sections on their stated pages, every chunk on its cited page, 418 of the 420 figure captions in the PDF detected.
* **Retrieval** (34 gold questions across all 18 chapters): Recall@5 **94.1 %**, Recall@10 **100 %**, MRR **0.83**. The hybrid pipeline beats dense-only (0.70) and BM25-only (0.77).
* **Grounded answers.** 34/34 answerable questions answered and 4/4 out-of-book questions refused with no citations. **97.6 %** of 127 claims carry a quote found verbatim on the cited page. 64.3 % of citations land on a strictly gold page; manual review found **82/84 citations on-topic**, 2 partially relevant, 0 irrelevant. A live answer checked sentence by sentence against pp.618/635 was fully faithful.
* **Honest failure modes.** Unverifiable quotes are labelled as such. Out-of-evidence page numbers in prose are marked `[unverified page]` (seen live twice). An LLM outage returns verbatim passages labelled "AI generator unavailable". Confidence is downgraded when verification is weak.
* **Features verified end to end in the UI on a clean start:**
  * Reader: page sync, zoom, go-to-page, search, TOC, bookmarks, highlights, notes, mobile layout;
  * Ask AI, with clickable citations and persistent history;
  * Knowledge Universe;
  * Learn: SM-2, MCQ grading, **live grounded flashcard/MCQ generation**, weak topics;
  * Research compare and theme;
  * Visual Studio (corrected content);
  * My Library: search, edit, delete with confirmation;
  * persistence across refresh;
  * clean browser console and backend logs.

## 2. What was fixed

27 issues fixed (IDs B-01…B-27 in AUDIT_REPORT §2). The most important:

| ID | Fix |
|---|---|
| B-01 | Printed page numbers came from `pdf−11` and were up to 9 pages wrong on chapter openers and 291/319 TOC sections. Now taken from PDF page labels, with a migration and tests. |
| B-03 / B-04 | Verifier labelled every quote "verified", and page numbers in prose were never checked. Both now truthful and flagged. |
| B-05 | Inflated "82 % citation accuracy / 0 % hallucination" replaced by an independent gold-page evaluation. |
| B-06 / B-08 | Scientific errors in Visual Studio (e.g. 1989→1988, Z^1.7→Z², invented resolution figures, 4D-STEM) and knowledge-graph errors corrected against the book. |
| B-09 | Live, evidence-verified flashcard and MCQ generation added. |
| B-10 | Reader unusable on phones (87 px text) and notes/AI panel unreachable below 1280 px. Fixed. |
| B-11 | LLM fallback claimed sufficient evidence and leaked error text. Fixed. |
| B-13 / B-14 / B-15 | CORS wildcard, API key in URLs, unbounded LLM retry time. Fixed. |
| B-18 | Over-cautious refusals on multi-part questions. Fixed (q33). |
| B-25 / B-26 / B-27 | Corrupt TOC titles from the PDF bookmarks, unrelated "related figures", and Research inputs that silently prepended example text to every query. Fixed. |

## 3. What remains broken or limited

| # | Issue | Impact | Reproduce |
|---|---|---|---|
| R1 | **Math glyphs**: 1,179 unmapped symbol-font glyphs on 132 pages; stacked fractions and roots lose structure | Formula answers degrade (formula-category quote verbatim rate 10/13 vs 100 % elsewhere); the clean-text reader shows broken symbols | `python -c "import json;P=json.load(open('data/processed/pages.json',encoding='utf-8'));print(repr(P[364]['text'][:1500]))"`. Compare with the Original PDF view of p.365 |
| R2 | Figures 13–1, 13–2 not detected; 80/418 figures have no crop image; Table 4–1 missed | Those figures can't be shown inline (Original PDF view still works) | `scripts\validate_ingestion.py` → `ch-13: figures_missing` |
| R3 | Retrieval latency ~3 s median on CPU (~10 s under load); cold start ~40–65 s; HF Hub contacted at startup | Slow first answer; needs network on start | Start the backend and time the first `/api/health` |
| R4 | Figure-caption questions rank captions below surrounding prose (q15 miss) | Figure questions: Recall@5 67 % | `scripts\rag_eval.py` → q15 |
| R5 | Visual Studio and knowledge graph are static, pre-generated content; there is no on-demand diagram generation; Ch. 6 has no graph node; 8 nodes lack page support (shown amber) | Acceptance step 14 only partially met | Open Visual Studio / Explore |
| R6 | No "recently explored topics" on the dashboard | Missing advertised item | Home page |
| R7 | Dev-only Vite/esbuild advisory (GHSA-67mh-4wv8-2f99); fix needs a Vite major upgrade. 940 KB JS bundle | Dev server only / load time | `npm audit` |
| R8 | Gemini availability: repeated HTTP 503 during the audit | Answers fall back to passages until Gemini recovers | Logs: `.audit_backup/e2e_eval*.log` |
| R9 | No E2E browser-automation suite (Playwright not installed); E2E was performed manually through the in-app browser and is documented step by step | Regressions in UI flows aren't caught automatically | — |

## 3b. Follow-up: AI Companion reliability work (same day)

A second pass hardened the Ask-AI pipeline: exact-only quotations confirmed against the original PDF, removal of unsupported claims, validated/corrected page references, book-mined acronym expansion, widened retrieval before refusing, figure caption-vs-inference separation, and evidence-based confidence. Measured on a new 37-question, 8-category suite: correctness **89.2 % → 97.3 %**, hallucination **2.7 % → 0 %**, retrieval recall **93.9 % → 100 %**; every high- and medium-confidence answer was correct. Details and raw results: **`RAG_RELIABILITY_REPORT.md`**.

A third pass repaired Research Mode (Compare Chapters, Theme Investigator), which was failing after a successful response: a model-returned object where a string was expected crashed the whole React tree to a blank page, an unparseable LLM reply surfaced as HTTP 500, and the no-evidence branches returned keys the UI does not read. Both features were then verified live, with 11/11 quotes confirmed exact in the original PDF. Details: **`RESEARCH_MODE_DEBUG_REPORT.md`**.

## 4. Final test results (current code)

```
backend  pytest tests                    96 passed, 0 failed   (145 s; incl. slow integration tests on real indexes/models)
frontend tsc -b --noEmit                 clean
frontend npm run build                   OK (bundle-size warning only)
ingestion validate_ingestion.py          18/18 chapters structurally OK
RAG       rag_eval.py --e2e (final)      see §1 and RAG_EVALUATION_REPORT.md
UI        18-step acceptance journey     17 pass, 1 partial (no visualization generation)
```

Test files: `backend/tests/test_ingestion_data.py` (9), `test_verifier_and_pipeline.py` (18), `test_api.py` (20), `test_retrieval_integration.py` (10), `test_reliability.py` (26).

## 5. What needs your intervention

1. **Done (with your approval).** The stale pre-audit servers on 8010/5175 were replaced. **The app to use is http://localhost:5175**, with its backend on 8010, both running the audited code. The Antigravity IDE supervises the 8010 backend and restarts it automatically. Restart it from Antigravity after future backend code changes, because uvicorn runs without auto-reload.
2. **Secrets.** `backend/.env` contains 4 Gemini keys inside a OneDrive-synced folder, and your home directory is a git repository. Make sure `.env` is never committed or shared, and consider rotating the keys if the folder is shared.
3. **Optional decisions:**
   * a math-OCR pass for equations (R1);
   * whether to build on-demand diagram generation (R5);
   * the Vite major upgrade (R7);
   * adding Playwright (R9).
4. **Data writes from testing.** The acceptance test wrote to your real `data/db/living_book.db`: 2 reading notes (one edited; one "Final check" on p.365), 1 research note, 3 generated flashcards, 2 generated MCQs, a few quiz attempts and SRS reviews (which show up as weak topics). Delete them in My Library if you don't want them. A pre-audit DB copy is in `.audit_backup/pre_audit_2026-11-25.tgz`.

## 6. Commands

```powershell
# one-time
Copy-Item .env.example backend\.env        # then set GEMINI_API_KEY (or GEMINI_API_KEYS / GEMINI_API_KEY_<NAME>)
cd backend; .\.venv\Scripts\python.exe -m pip install -r requirements.txt pytest; cd ..
cd frontend; npm install; cd ..
```

Backend (canonical port 8010):
```powershell
cd backend; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010
```

Frontend (canonical port 5175, proxies to 8010):
```powershell
cd frontend; npm run dev
```

Open http://localhost:5175. To run a second copy beside another instance, set `$env:VITE_API_TARGET="http://127.0.0.1:8013"; $env:VITE_PORT="5179"` before `npm run dev`.

Tests and evaluation:
```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest tests
cd backend; .\.venv\Scripts\python.exe scripts\validate_ingestion.py
cd backend; .\.venv\Scripts\python.exe scripts\rag_eval.py --e2e
```

**Environment variables:** see the README table (`GEMINI_*`, `LLM_TIMEOUT_SECONDS`, `LLM_TOTAL_BUDGET_SECONDS`, `CORS_ORIGINS`, data paths).

**Migrations:** none required. `init_db()` creates the new `generated_learn_items` table automatically. Processed data was already migrated by `scripts\migrate_page_labels.py`, which is idempotent and safe to re-run.

**Backups:** `.audit_backup/pre_audit_2026-11-25.tgz` (code, processed data, DB) and `.audit_backup/pre_audit_index_2026-11-25.tgz` (Chroma and BM25).
