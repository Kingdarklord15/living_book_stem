# Feature Test Report

**Date:** 2026-11-25. **Environment:** Windows 11, Python 3.13.5 venv, Node + Vite 5.4.21, Chrome-based in-app browser.
**How features were tested:**
- **UI**: driven in the browser against a backend started from the audited code. Ports 8011/8012 + 5177/5178 were used because a pre-existing instance occupied 8010/5175.
- **API**: HTTP calls / FastAPI TestClient.
- **Auto**: pytest (`backend/tests`, 56 tests).

An LLM-dependent check is marked PASS only if it ran with a live Gemini response. During testing Gemini returned intermittent HTTP 503s; those runs exercised the fallback path, which is reported separately.

Legend: ✅ pass · ⚠ pass with limitation · ❌ fail / not implemented · 🔧 failed before the audit, fixed and re-tested.

## A. Home dashboard

| Test | Expected | Actual | Status |
|---|---|---|---|
| Book metadata | Title, editors, Springer, 2011, e-ISBN from manifest | Rendered from `/api/book/manifest` | ✅ UI |
| Chapter / page / figure counts | 18 / 764 / real figure count | 18 / 764 / **418** (was 408 before the caption fix) | 🔧 UI |
| Reading progress % | pages_read / 764 from SQLite | "26 / 764 pages explored, 3 %" | ✅ UI |
| Continue Reading | Opens last page | Opened PDF p.728 after a full page refresh | ✅ UI |
| Weak-topic banner | From quiz/SRS accuracy < 75 % | Shows real topics (from DB) | ✅ UI + Auto (`test_weak_topic_detection`) |
| Quality stats | Real, independently measured | Was the inflated "82 % citation accuracy / 0 % hallucination". Now shows Recall@5, gold-page citation accuracy and verbatim-quote rate from `rag_eval_results.json` | 🔧 UI + Auto |
| Learn card counts | From analytics | Was `|| 54` hard-coded fallback; now real counts | 🔧 |
| "Recently explored topics" | — | Not implemented (only pages-read and last page are tracked) | ❌ |

## B. Interactive reader

| Test | Expected | Actual | Status |
|---|---|---|---|
| Load page | Clean text + figures | ✅ PDF p.102, p.127, p.728 | ✅ UI |
| PDF vs printed page sync | Printed number = PDF label | **Was wrong on chapter openers** (p.127 showed Bk 116); now "PDF 127/764 · Bk 117", "PDF 728 · Bk 726" | 🔧 UI + Auto |
| Prev / next / go-to-page | Navigates, bounds at 1/764 | Go-to 728 works; buttons disabled at bounds | ✅ UI (go-to was missing → added) |
| Original PDF view | Renders page image | PNG served; 404 for 0/765 | ✅ UI + Auto |
| Zoom | — | Did not exist; added −/+ (60–240 %), high-res render ≥ 140 % (1820 px wide image verified) | 🔧 UI |
| Search within book | Matching pages with snippets | "missing wedge" → 7 pages; regex metacharacters safe; < 2 chars → 422 | ✅ UI + Auto |
| TOC / chapter nav | Sections with correct pages | Works; section printed pages corrected (291 were wrong) | 🔧 |
| Bookmarks | Toggle, persist, upsert | ✅ | ✅ Auto |
| Highlights | Create per paragraph, list per page | ✅ | ✅ Auto |
| Notes from a page | Saved with page reference | "Saved to My Library"; visible after refresh | ✅ UI |
| Persistence after refresh | Progress, notes kept | Verified via reload | ✅ UI |
| Error handling | Visible message | Was unhandled rejections; now an alert banner | 🔧 |
| Mobile (375 px) | Readable | **Was 87 px text column; notes/AI panel unreachable below 1280 px.** Now full width, TOC overlay, bottom sheet verified | 🔧 UI |

## C. Ask AI / Book Companion

| Test | Expected | Actual | Status |
|---|---|---|---|
| Conceptual answer with citations | Grounded, cited | "principle of reciprocity…" → 4 claims, 4 verbatim quotes, pages 103/104/534 (all on topic) | ✅ API |
| Missing-wedge question | Correct pages | Fallback run: passages from p.365/367/386 (gold pages) | ⚠ UI (Gemini 503 at the time) |
| Unanswerable questions | Abstain, no citations | 4/4 abstained in both eval runs (u01–u04) | ✅ eval |
| Fabricated quote | Not shown as verified | Marked "not found verbatim — closest sentence" | 🔧 Auto |
| Invented page in prose | Flagged | `PDF p.270 [unverified page]`; seen live in Research | 🔧 Auto + UI |
| Follow-up questions | Context only for anaphora | Topic switch no longer drags in the old topic | 🔧 Auto |
| Conversation history across refresh | Kept | Persisted (localStorage, 40 turns) | 🔧 UI |
| Clickable citations | Jump to page | CitationBadge → reader (p.618 opened, cited sentence present) | ✅ UI |
| Related figures | Figures relevant to the answer | **Were taken from any retrieved page** (Si and SiC figures under a graphene answer); now only from cited pages | 🔧 Auto + API |
| LLM outage | Honest fallback | "AI generator unavailable — retrieved passages only"; no error leak | 🔧 UI + Auto |
| Missing API key | Fallback, no crash | `LLMUnavailableError` → fallback | ✅ Auto |
| Malformed LLM JSON | Abstain | `parse_error` status, insufficient evidence | ✅ Auto |
| Input limits | 422 | 1-char or > 2000-char question → 422 | ✅ Auto |
| Latency | — | Median 14 s (run 1), max ~53 s under 503 retries; capped by the 60 s budget | ⚠ |

## D. Knowledge Universe

| Test | Expected | Actual | Status |
|---|---|---|---|
| Graph renders | Nodes/edges | 26 concepts, 34 relationships, no console errors | ✅ UI |
| Relationships meaningful | Not random | Plausible typed edges; **2 reversed and 1 mis-attributed node fixed**; 8 nodes lack page support (amber badge) | 🔧 |
| Coverage of 18 chapters | All | 17/18 (no Ch. 6 node) | ⚠ |
| Links to source pages | Jump | Badge → reader | ✅ |
| Graph generation | — | Static, pre-generated; not regenerated from the app | ⚠ |

## E. Learn mode

| Test | Expected | Actual | Status |
|---|---|---|---|
| Flashcards + SM-2 | Intervals 1 → 6 → round(6·EF); lapse resets | Verified exactly | ✅ Auto |
| Due-only filter | Reviewed card not due | ✅ | ✅ Auto |
| MCQ submit | Correct / incorrect, explanation | "Correct" on "noise" (book p.13 confirms); out-of-range index → 400 (was unchecked) | 🔧 UI + Auto |
| MCQ factual accuracy (sample) | Matches book | Sample checked: von Ardenne limitation = noise, p.13 ✓ | ✅ manual |
| Difficulty levels | foundational/intermediate/advanced | Filter works | ✅ |
| **Generate flashcard / MCQ** | — | **Did not exist.** Added: generated 2 flashcards on "missing wedge" (p.365, p.386), each with a verbatim book quote; manually checked as correct | 🔧 UI + Auto |
| Generation rejects ungrounded items | Fabricated quote / malformed MCQ discarded | 1 accepted, 2 rejected in test | ✅ Auto |
| Weak-topic detection | Topic < 75 % flagged | ✅ | ✅ Auto + UI |

## F. Research Lab

| Test | Expected | Actual | Status |
|---|---|---|---|
| Cross-chapter compare, first pass | — | **Invalid test.** The topic box was prefilled with example text as its value, so the query sent was "Spatial resolution limits and lens aberration correction**incoherent annular dark-field imaging**" (bug B-27) | 🔧 |
| Cross-chapter compare, clean query "incoherent annular dark-field imaging" (Ch. 1–3, after fix) | Per-chapter perspectives with verified quotes | On-topic synthesis; verbatim quotes on p.21 (single-atom intensities add linearly → incoherent) and p.115; two prose refs outside the evidence (p.102, p.146) flagged `[unverified page]` | ✅ UI |
| Invalid chapters | 400 | Was "Chapter None"; now 400 | 🔧 Auto |
| Theme investigator via UI, first pass ("electron channelling…") | — | Also concatenated with the prefilled example (B-27); results not used as evidence | 🔧 |
| Theme investigator via API ("beam damage and dose limitations"; API is unaffected by B-27) | Chapter distribution + synthesis | Live: hits across Ch. 4, 7, 8, 9, 13, 15, 18; 4 citations (p.399, 379, 553, 560), all quotes verbatim; 0 unsupported inline refs | ✅ API |
| Save research note | Saved to Library | Works; errors now surfaced | ✅ |

## G. Visual Learning Studio

| Test | Expected | Actual | Status |
|---|---|---|---|
| Diagrams render, interactive steps | 6 diagrams | ✅ | ✅ UI |
| Scientific accuracy | Matches book | **10 errors / unsupported claims corrected** (1988 date, Z² dependence, invented resolutions, 4D-STEM/PED, Liouville) with audit notes | 🔧 manual |
| Figure/page references | Real pages | 21/26 page-supported; others flagged amber | ⚠ |
| Generate a new visualization | — | Not implemented (static content) | ❌ |

## H. My Library

| Test | Expected | Actual | Status |
|---|---|---|---|
| Notes CRUD | Create/edit/delete | **Edit did not exist**; added PUT + UI; UI edit persisted across refresh | 🔧 UI + Auto |
| Search | — | Did not exist; added across notes, bookmarks, highlights and insights | 🔧 |
| Bookmarks / highlights / insights | List and delete | ✅ | ✅ Auto |
| Delete confirmation | — | Added for notes and insights | 🔧 |
| SQL injection / XSS strings | Stored inert | ✅ | ✅ Auto |
| User isolation | — | N/A: single-user app, no auth | ⚠ |

## I. Cross-cutting

| Test | Result |
|---|---|
| Backend unavailable | App shows "Backend Connection Needed" screen (initial load); per-page actions now show error banners |
| CORS from a foreign origin | No `Access-Control-Allow-Origin` (was `*`) ✅ |
| API key not in URL | ✅ (test) |
| Frontend type-check | `tsc -b --noEmit` clean ✅ |
| Production build | ✅ (940 KB JS bundle warning) |
| Browser console | No errors on Home, Reader, Ask, Learn, Research, Explore after warm-up (only 500s while the backend was still loading models at first start) |
| Responsive | 1440 px ✅ · 375 px ✅ after fix · no horizontal scroll |

## Final acceptance journey: clean start (backend 8013 + Vite 5179, current code), 2026-11-25

| # | Step | Result | Status |
|---|---|---|---|
| 1–2 | Open app, load book | Dashboard: 18 chapters · 764 PDF pages · 418 figures · Recall@5 94.1 % (independent eval) | ✅ |
| 3 | Navigate chapters | Ch. 11 opener "PDF 471/764 · Bk 467"; TOC shows corrected "11.2.3 … α-Al2O3" | ✅ |
| 4 | Read a specific PDF page | p.618 rendered; text matches PDF | ✅ |
| 5 | Ask a technical question | "Why is a low primary energy such as 60 keV used for imaging graphene?" → `gemini-3.5-flash-lite`, confidence high, 3 claims, **3/3 verbatim quotes** | ✅ |
| 6 | Verify against the book | Every statement found on p.618/635: 1 Å probes at 60 keV; holes drilled at 100 keV; "minutes to hours"; "gentle STEM"; 50–60 mr vs 80–90 mr; signal "about 2×" | ✅ |
| 7 | Open cited page | Badge → PDF 618 / Bk 615; cited sentence on page | ✅ |
| 8 | Explore related concepts | "Gentle STEM" node (Ch. 15, p.618); links to the corrected "Aberration Correction (Ch. 1)" | ✅ |
| 9 | Generate a flashcard | Generated earlier on the same code ("missing wedge", p.365/386, verified correct); persisted across restarts (56 cards) | ✅ |
| 10 | Generate an MCQ | From PDF p.618: 2 MCQs ("gentle STEM" term; 60 keV vs 100 keV), both correct, verbatim evidence | ✅ |
| 11 | Submit an answer | Wrong option → "Incorrect — the answer is option A" + explanation + book quote | ✅ |
| 12 | Weak-topic detection | "Gentle STEM definition 0 %" appears in weak topics | ✅ |
| 13 | Cross-chapter research | Clean-query compare (after B-27 fix): see §F | ✅ |
| 14 | Scientific visualization | Corrected diagrams display (timeline shows the book's 1988 date). **On-demand generation is not implemented** | ⚠ partial |
| 15 | Save a note | Research note saved; earlier reader note + UI edit present | ✅ |
| 16–17 | Refresh, verify persistence | After reload: notes, edited note, research note, last page 618, generated items, weak topics, chat history all present | ✅ |
| 18 | Browser + backend logs | Console: no errors. Backend: 82/84 requests 200 (2 = my `/` probes, 404); no tracebacks; no API key in logs; 1 Gemini 503 absorbed by key fallback | ✅ |

## Post-replacement verification on the canonical ports (http://localhost:5175 → 8010)

The stale pre-audit servers were stopped with the user's approval. The fixed code is now served on 8010 (relaunched by the Antigravity IDE supervisor) and 5175 (`npm run dev`).

| Check | Result | Status |
|---|---|---|
| 8010 `/api/health`, 5175 root and proxied `/api/health` | 200 / 200 / 200 | ✅ |
| Serves the fixed code, not the old | Via both 8010 and the 5175 proxy: `/api/evaluation/latest` returns the new independent-eval shape; `POST /api/learn/generate` exists (422 on bad input); `PUT /api/library/notes/{id}` exists (404 for an unknown id); progress page 0 → 422; no CORS header for a foreign origin; TOC shows "α-Al2O3"; p.727 → printed 725 | ✅ |
| Dashboard | 18 chapters · 764 pages · 418 figures · Recall@5 94.1 %; "Continue Reading (PDF p.618)" carried over from the DB | ✅ |
| Reader | Ch. 9 opener "PDF 398/764 · Bk 393" (matches the PDF label) | ✅ |
| Ask AI (live) | "What is the missing wedge…?" → confidence high, 4 claims, **4/4 verbatim quotes**, citations p.365 (Bk 360) and p.367 (Bk 362); related figure = Figure 8–6 (the missing-wedge figure) | ✅ |
| **Citations vs the original PDF** | All 5 quoted spans found in **raw PyMuPDF text of the source PDF** (independent of `pages.json`) on the cited pages; printed numbers 360/362 equal the PDF's own page labels | ✅ |
| Open cited page | Badge → "PDF 365/764 · Bk 360"; quote present | ✅ |
| Generate flashcard (p.367) | "How can the missing wedge be reduced?" → dual-axis tomography (missing pyramid); verbatim quote | ✅ |
| Save note → refresh | Note on p.365, last page 365, 3 generated cards, chat history all persisted | ✅ |
| All 8 pages render | Home, Reader, Explore, Ask, Learn, Research, Studio, Library: headings present, no error banners | ✅ |
| Browser console | No errors. One React Flow warning about the hidden attribution (licence note, not a bug) | ✅ |
| Proxy log | 14 `ECONNREFUSED` lines, all at 04:03:31 while the backend was still starting; none afterwards | ✅ (startup only) |

## Automated test results (final run, current code)

```
backend: 57 passed, 0 failed (pytest tests, 153 s) — includes 10 slow integration tests against the real indexes/models
frontend: tsc -b --noEmit clean; npm run build OK
```
