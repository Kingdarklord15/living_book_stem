# Research Mode: diagnosis and repair (2026-11-25)

Scope: **Compare Chapters** and **Theme Investigator**, reported as non-functional. No UI redesign;
the execution pipeline was traced end to end and the defects found in it were fixed.

**Use this URL: `http://localhost:5175`** — see §3, it must be `localhost`, not `127.0.0.1`.

---

## 1. Root causes

### 1.1 The real failure: a successful response blanked the entire app (Compare Chapters)

Reproduced in the browser. The request succeeded — HTTP 200 in 15.8 s with correct textbook
content — and then the page went **completely blank**:

```
[info]  Compare: response received {has_sufficient_evidence: true, perspectives: 2,
        citations: 3, evidence_passages: 14, model_used: gemini-3.5-flash-lite}
[error] Uncaught Error: Objects are not valid as a React child (found: object with keys {statement}).
        The above error occurred in the <li> component: ... at ResearchMode
```

The prompt asks for `key_findings` as a list of strings. The model instead returned
`[{"statement": "..."}]`. `ResearchMode.tsx` renders each entry directly inside an `<li>`, React
refuses to render an object as a child, and with **no error boundary anywhere in the tree** the
exception unmounted the whole application. From the user's side: click the button, wait fifteen
seconds, lose the entire page. Nothing is shown, nothing is logged where anyone would look.

This is non-deterministic — the same question returns plain strings on other runs — which is why it
presents as "sometimes it does nothing".

### 1.2 An unparseable model reply returned HTTP 500

`call_gemini_json` raises `RuntimeError` after three replies that cannot be parsed as JSON. Both
service methods caught only `LLMUnavailableError`, so that `RuntimeError` escaped the route as an
unhandled 500, and the UI displayed `Comparison failed: Internal Server Error`. The retrieved
textbook passages were thrown away even though retrieval had succeeded.

### 1.3 The "no evidence" branches rendered as a blank card

When retrieval returned nothing, `compare_chapters` returned `summary` / `comparisons` /
`tensions_or_differences` and `investigate_theme` returned `summary` / `structured_notes`. The UI
reads `synthesis` / `chapter_perspectives` / `differences_or_tensions` and `executive_finding` /
`recurring_threads`. Nothing matched, so the result card appeared with a heading and no content.

### 1.4 No timeout anywhere in the client

`apiFetch` used a bare `fetch` with no `AbortController`. If the backend was not listening or a call
hung, the promise never settled, `setLoading(false)` never ran, and the button stayed on
"Analyzing Chapters & Verifying Citations…" for ever with no error — indistinguishable from a dead
button.

### 1.5 Validation guards returned silently

`if (!topic.trim() || selectedChapters.length < 2) return;` — clicking with an empty box or one
chapter selected did nothing at all and said nothing.

### 1.6 Environment: three orphaned dev servers, and the one the user was told to use was dead

Running at the start of this session: Vite instances started 04:04, 04:11 and 12:13 (ports 5175,
5176, 5177), plus the backend on 8010. **Ports 8013 and 5179 were not listening at all.** A browser
tab left open against a dead server still renders the React app from memory while every `/api` call
fails — the page looks fine and only the features that make new requests appear broken.

### 1.7 Vite binds IPv6 only

`http://localhost:5175` → 200. `http://127.0.0.1:5175` → connection refused. Vite is listening on
`::1`, not `127.0.0.1`. Any instruction, bookmark or script using `127.0.0.1` fails completely. This
is **not** changed in config — widening the bind address would expose the dev server on the
network — but it must be `localhost` in the URL.

### 1.8 Page references inside bullet lists were never checked

`sanitize_inline_page_refs` was applied only to the synthesis prose. Bullets routinely cited the
*printed book* page as a PDF page ("Ch. 1, PDF p.45" where 45 is the book page and 56 is the PDF
page) and nothing caught it.

## 2. What was **not** wrong

Checked and confirmed working before any change:

* onClick/onSubmit handlers correctly attached; chapter IDs (`ch-1` … `ch-18`) match the manifest.
* Routes registered; request schemas match the frontend payloads exactly.
* Retrieval, reranking and LLM calls all functioning — both endpoints returned correct,
  textbook-grounded content with verified citations when called directly with `curl`.
* Vite proxy configuration (`/api` and `/figures` → `http://127.0.0.1:8010`) correct.
* CORS correct (and not involved — the dev proxy makes requests same-origin).

So the backend pipeline was healthy throughout; the features failed on delivery and on
error handling, not on retrieval or generation.

## 3. Ports and configuration (now)

| | Port | Bind | State |
|---|---|---|---|
| Backend (FastAPI/uvicorn) | **8010** | `127.0.0.1` | running, healthy |
| Frontend (Vite dev) | **5175** | `::1` (localhost) | running, proxying `/api` → 8010 |
| 8013 / 5179 | — | — | not running; stale references, do not use |

The three orphaned Vite instances were stopped; one frontend and one backend now run.
`vite.config.ts` already honours `VITE_API_TARGET` and `VITE_PORT`, so the pair stays configurable.

**Open `http://localhost:5175` — not `127.0.0.1`.**

## 4. Files modified

| File | Change |
|---|---|
| `backend/app/services/intelligence_service.py` | `_as_text_list()` coercion; `RuntimeError` handled alongside `LLMUnavailableError`; no-evidence branches use the keys the UI reads; page-ref sanitising extended to `key_findings`, `agreements`, `differences_or_tensions`, `contradictions_or_limits`; full stage logging |
| `frontend/src/api/client.ts` | `AbortController` timeouts (30 s default, 180 s for LLM calls); distinct "could not reach the API" vs "timed out" errors; opt-in request/response trace |
| `frontend/src/pages/ResearchMode.tsx` | Validation messages instead of silent returns; stage trace; `console.error` on failure; insufficient-evidence and degraded-synthesis notices; error cleared on mode switch; `contradictions_or_limits` rendered |
| `frontend/src/components/ErrorBoundary.tsx` | **New.** Keeps a render failure local and explains it, instead of blanking the window |
| `frontend/src/App.tsx` | Research Mode and Ask AI wrapped in the boundary |
| `backend/tests/test_research_mode.py` | **New**, 14 tests |

No architectural changes. No UI redesign — the additions are notices and messages in the existing
cards. The 27 earlier fixes and the reliability work are untouched.

## 5. Diagnostic logging

**Backend** (`living_book.research`, in `.audit_backup/backend_8010.log`) — real output from the
verification run:

```
compare_chapters: request received topic='Compare electron probe formation...' chapter_ids=['ch-1', 'ch-2']
compare_chapters: retrieval started for 2 chapters
compare_chapters: retrieval complete, 14 passages in 8.24s
compare_chapters: LLM synthesis started (20924 chars of evidence)
compare_chapters: LLM synthesis complete on gemini-3.5-flash-lite
compare_chapters: done in 13.24s (2 perspectives, 3 verified citations)
```

**Frontend** — off by default so the console stays clean; errors are always logged. Enable with:

```js
localStorage.setItem('living-book-debug', '1')   // then reload
```

That covers click received → payload → endpoint → response status and timing → parsed counts →
rendering complete.

## 6. Test results

### 6.1 Both features through the UI

Backend 8010 + frontend 5175, clean browser session, final code.

**Compare Chapters**, Chapters 1 and 2, *"Compare electron probe formation and lens aberrations and
explain their influence on spatial resolution."* → renders a cross-chapter synthesis, a perspective
card per chapter with a verbatim quote and a clickable PDF/book page badge, key findings, the
"Distinct Regimes, Assumptions & Tensions" block, and 14 evidence passages. 13.2 s. No console
errors.

**Theme Investigator**, *"How does aberration correction improve STEM spatial resolution across the
textbook?"* → executive finding, "Evidence Density by Chapter" bar chart across Ch. 1, 7, 15, 2, 18,
3, three recurring threads, the "Contradictions & Stated Limits" block, 14 evidence passages,
5 verified citations. 8.4 s. No console errors.

Backend log for the whole session: **zero exceptions, zero 500s.**

### 6.2 Citations checked against the original PDF

Both responses were re-checked with PyMuPDF reading `data/source/978-1-4419-7200-2.pdf` directly —
not the app's processed JSON, so the app cannot verify itself:

| | Compare | Theme |
|---|---|---|
| Quotes found **exactly** in the raw PDF on the cited page | 5 / 5 | 6 / 6 |
| Evidence passages present on the page they claim | 13 / 14 | 14 / 14 |
| Inline `PDF p.N` refs outside the retrieved evidence and unflagged | none | none |

The single mismatch is `chunk_00205` (PDF p.105), the chunk carrying equation (1) — PyMuPDF orders
math glyph fragments differently in the plain-text layer, the known extraction artifact recorded in
`INGESTION_VALIDATION_REPORT.md` §6. The page reference is correct; only the literal prefix compare
fails.

Verified citations include, among others: Scherzer's 1936 spherical-aberration proof (PDF p.15 /
Book p.4), the objective-aperture consequences (PDF p.102 / Book p.91), depth of focus versus
numerical aperture (PDF p.120 / Book p.109) and the chromatic-aberration limit at low primary
energies (PDF p.654 / Book p.651).

### 6.3 Automated tests

* `backend/tests/test_research_mode.py` — **14 new tests**: happy paths for both features
  (verified citations, per-chapter retrieval, cross-chapter distribution); unparseable-JSON
  degradation for both; LLM-unavailable degradation; the no-evidence key contract for both; the
  object-in-list coercion that caused the blank screen; page-ref sanitising inside bullet lists;
  route registration and payload-schema match; invalid chapters → 400.
* **Full backend suite: 96 passed, 0 failed.**
* Frontend: `tsc -b --noEmit` clean; `npm run build` succeeds (2569 modules, 945.93 kB JS).

## 7. Remaining issues

* **Bundle size** — one 945 kB JS chunk, over Vite's 500 kB warning. Pre-existing; needs code
  splitting. No functional effect.
* **Equation chunks** cannot be confirmed by literal text comparison against the PDF (§6.2). Fixing
  it needs math-aware extraction, not a change to Research Mode.
* **Vite binds `::1` only**, so `127.0.0.1:5175` does not work (§1.7). Left as is deliberately;
  changing it would expose the dev server beyond the loopback interface.
* **Latency is inherent**: 8–25 s per query (one retrieval per chapter plus an LLM call). Four
  chapters took 24.9 s. The 180 s client timeout accommodates this; there is no progress detail
  beyond the button label.
* **The model still mislabels some page numbers** in prose (writing a printed book page as a PDF
  page). These are now detected and marked `[unverified page]` rather than silently shown, but they
  are flagged, not corrected, in Research Mode — unlike Ask AI, which corrects them from the PDF's
  own page labels. Porting that correction here is the obvious next improvement.
* **37-question reliability suite does not cover Research Mode** — its measurements
  (`RAG_RELIABILITY_REPORT.md`) are for Ask AI. Research Mode now has unit coverage and two verified
  live runs, which is not the same as a measured accuracy figure.

## 8. Reproduce

```powershell
cd C:\Users\hp\OneDrive\Desktop\living-book-stem\backend
.\.venv\Scripts\python.exe -m pytest tests
```

```powershell
cd C:\Users\hp\OneDrive\Desktop\living-book-stem\frontend
npm run build
```
