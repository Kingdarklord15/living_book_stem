# AI Book Companion: accuracy and reliability audit (2026-11-25)

Scope: the retrieval → generation → verification pipeline behind **Ask AI**. The UI was changed only where the backend now produces information that had nowhere to go.

**Headline:** on a 37-question suite spanning 8 reliability categories, answer correctness rose **89.2 % → 97.3 %**, hallucinations **2.7 % → 0 %**, retrieval recall **93.9 % → 100 %**, and confidence became meaningful (every high- and medium-confidence answer was correct, versus one wrong "high" in the baseline). 83/83 backend tests pass.

---

## 1. How this was measured

* **Harness:** `backend/scripts/reliability_eval.py`, dataset `data/eval/reliability_eval_dataset.json`.
* **37 questions / 8 categories:** basic factual (6), multi-chapter (4), mathematical derivation (4), figure (6), no-answer (4), misleading premise (5), exact quotation (4), wrong page number (4).
* **Gold pages are derived, not typed:** each item carries regexes that must match a non-reference page inside the expected chapters; the harness resolves them against the extracted text at run time.
* **Quotes are checked against the original PDF**, read directly with PyMuPDF — not against the app's own processed JSON, so the app cannot "verify itself".
* **Both versions ran the same harness.** The baseline ran from an unmodified pre-change copy of the code in `.audit_backup/baseline_code/` (same data, same indexes, same keys).
* Raw results: `data/eval/reliability_eval_baseline.json`, `data/eval/reliability_eval_improved.json`; logs in `.audit_backup/reliability_*.log`.

Two defects in my **first** measurement pass were found and fixed before these runs: answers that *restated a false premise in order to reject it* were scored as affirming it, and equation quotes were scored as missing because PyMuPDF's plain-text layer orders equation fragments differently. Both versions are scored with the corrected detectors.

## 2. Results

| Metric | Baseline | Improved |
|---|---|---|
| Answer correctness | 89.2 % | **97.3 %** |
| Hallucination rate | 2.7 % | **0.0 %** |
| Retrieval recall (gold page in evidence) | 93.9 % | **100.0 %** |
| Refusal accuracy | 91.9 % | **97.3 %** |
| Citation precision (strict: cited page is a gold page) | 84.8 % | 85.7 % |
| Citation precision (cited page supports the quoted claim in the raw PDF) | 100 % | 100 % |
| Claim quotes exact in the raw PDF | 93.7 % | **96.3 %** |
| Claim quotes supported in the raw PDF (exact, or ≥ 90 % of tokens for equation passages) | 100 % | 100 % |
| Claims emitted | 95 | 81 |
| Confidence distribution (high / medium / insufficient) | 25 / 5 / 7 | **14 / 18 / 5** |
| **Correct among "high" answers** | 24 / 25 | **14 / 14** |
| **Correct among "medium" answers** | 5 / 5 | **18 / 18** |
| Median latency per question | 7.2 s | 7.7 s |

Per category (answer correctness → , hallucination →):

| Category | Correct | Hallucination | Retrieval recall |
|---|---|---|---|
| basic factual | 83.3 → **100** | 0 → 0 | 100 → 100 |
| multi-chapter | 100 → 100 | 0 → 0 | 100 → 100 |
| mathematical derivation | 100 → 100 | 0 → 0 | 100 → 100 |
| **figure** | 66.7 → **83.3** | 0 → 0 | 66.7 → **100** |
| no answer in book | 100 → 100 | 0 → 0 | — |
| **misleading premise** | 80 → **100** | **20 → 0** | 100 → 100 |
| exact quotation | 100 → 100 | 0 → 0 | 100 → 100 |
| wrong page number | 100 → 100 | 0 → 0 | 100 → 100 |

**The single remaining failure (f06)** was not a reasoning or retrieval failure: the model returned JSON that could not be parsed three times, so the pipeline refused rather than guess. Retrieval had already found the right pages. Re-running the same question passes (`--only f06`). I then made JSON retries rotate to a different model in the fallback chain and add a repair instruction, instead of re-sending an identical request.

Latency note: the baseline run's *total* wall-clock is not comparable — the machine suspended mid-run (one question records 4 hours). Per-question medians are the fair comparison and are essentially unchanged.

## 3. What changed in the pipeline

### 3.1 Citation verification (`rag/verifier.py`, `rag/evidence_check.py`)
* **Exact-only quotation.** A quote is "verbatim" only on an exact match after normalising whitespace, case and typography (ligatures, curly quotes, dashes). The previous ≥ 92 % fuzzy match that silently swapped in a *different* sentence is now labelled `near_verbatim_quote` and does **not** count as verified.
* **Confirmed against the original PDF.** Every quote is additionally checked against the PDF's own text layer (`pdf_verified`), so a quote cannot be "verified" against a corrupted extraction.
* **Citations are repaired, not trusted.** If the quote actually appears in a different retrieved passage, the citation moves there and the move is recorded. A cited page that disagrees with the passage is noted.
* **Scientific specifics must be present.** Numbers with units, years, chemical formulas and acronyms in a claim must appear on the cited page, or at least elsewhere in the evidence. Acronyms match their book-defined long forms (and vice versa) using the mined map, so "TDS" is not flagged when the page spells out "thermal diffuse scattering".
* **Support levels.** Each claim is `verified`, `partial` or `unsupported`; **unsupported claims are removed from the answer** and listed in `verification.removed_claims`. This is why the improved run emits fewer claims (81 vs 95) with a higher verbatim rate.

### 3.2 Page numbers (`evidence_check.validate_page_refs`)
* The model is now instructed to write **only** `PDF p.N`; printed book pages are attached afterwards from the PDF's own page labels, so printed numbers cannot be invented.
* A `PDF p.N` outside the retrieved evidence is marked `[unverified page]`; a wrong `Book p.M` paired with a PDF page is **corrected** and recorded; a bare `Book p.M` is mapped back and checked.
* A page number the **user** named ("is it on page 50?") is still flagged in the text but no longer counted as a fabricated reference by the confidence model.

### 3.3 Retrieval (`rag/retriever.py`)
* **Acronym expansion mined from the book itself** — 116 pairs extracted from the book's own definitions ("thermal diffuse scattering (TDS)"), kept only when the initials match. No hand-written knowledge.
* **Spelling and hyphenation variants** across chapters written by different author groups ("channelling"/"channeling", "dark-field"/"dark field").
* **Removed fact injection** from the hand-written synonym map: entries like `"Radon transform 1917"`, `"round lens theorem 1936"` and `"displacement threshold 86 keV"` fed answers into the query. These inflated the earlier evaluation and have been replaced with neutral terms.
* **Cross-chapter coverage:** for a decomposed comparison question, the best passage for *each* sub-question is seeded into the result before the per-chapter diversity cap.
* **Bug fixed:** a previous patch had written control characters into the comparison-keyword regex, so comparison questions were never recognised as multi-chapter.

### 3.4 Never refuse while evidence exists (`rag/pipeline.py`)
Two widening passes were added before any refusal: once if the relevance gate fails, and once if the model itself reports insufficient evidence. The widened pass drops the chapter filter, uses a keyword-only form of the question plus book-grounded term expansion, enables cross-chapter diversity and raises *k*. Which passes ran is reported in `verification.retrieval_passes`. This is what lifted figure recall from 66.7 % to 100 % and fixed two questions the baseline wrongly refused.

### 3.5 Scientific accuracy (post-generation stage)
* **Sentence-level support:** every sentence of the direct answer, technical explanation and premise correction is matched against the evidence sentences (MiniLM cosine plus lexical overlap). Unmatched sentences are reported as *possibly general knowledge rather than the textbook*.
* **Unsupported values and terms** are listed explicitly.
* **Equation symbols** used in the answer are checked against the evidence text, since the extraction loses some math glyphs (see `INGESTION_VALIDATION_REPORT.md` §6).
* All of this surfaces as a **Verification notes** block rather than being hidden in a log.

### 3.6 Figures
* A question naming "Figure N-M" (also "fig. 8.6", "Fig 16–3") triggers a direct lookup: the chunk carrying the caption **plus** the passages in that chapter that discuss the figure, cross-encoder ranked.
* The answer separates **stated in the caption / stated in the surrounding text / inferred**, and says plainly that the image itself is not analysed. A "from the caption" attribution that does not match the real caption is flagged.
* The requested figure is shown first, with its own page.

### 3.7 Confidence calibration
Confidence is no longer the model's self-rating lightly adjusted. It is computed from evidence:

```
score = 0.25·relevance + 0.30·verbatim-quote rate + 0.25·claim-support rate
      + 0.20·sentence-support rate − penalties(unsupported specifics, bad page refs, partial answer)
```

"High" additionally requires ≥ 2 claims, every quote verbatim, no unsupported specifics, no bad page references and a complete answer. The model's self-rating can only **lower** the result. `confidence_breakdown` returns every component. Result: the number of "high" answers fell from 25 to 14, and all 14 were correct.

### 3.8 LLM robustness
`call_gemini_json` now rotates to the next model in the fallback chain on an unparseable reply and appends an explicit repair instruction, rather than re-sending the identical request three times.

### 3.9 UI (minimal, existing design)
The backend was already producing a direct answer and a premise correction that the UI **never displayed**. Added to the existing answer card: direct answer, premise-correction block, equations block, per-figure explanation (caption / text / inferred) and verification notes. The evidence panel now shows each claim's support level and whether the quote was confirmed in the original PDF. No redesign, no new dependencies.

## 4. Tests

`backend/tests/test_reliability.py` — 25 tests, covering: exact vs near quotes; raw-PDF confirmation; citation re-anchoring when a quote lives elsewhere; removal of a fabricated "86 keV" claim; unit aliases (keV/kV, mrad/mr); acronym↔long-form matching; equation-symbol checks; fabricated and wrong page numbers; deterministic book-label attachment; separating general knowledge from book content; every confidence rule; figure-reference parsing; widening before refusal; user-named pages; JSON retry rotation; and (slow) acronym mining and figure lookup against the real index.

**Full backend suite: 83 passed, 0 failed.** Frontend `tsc -b --noEmit` clean.

## 5. Verified in the running app

Asked through the UI at `http://localhost:5175`: *"Why does a dual-axis tilt series make the missing wedge larger than a single-axis series?"* (false premise). The answer corrects the premise first, shows the new correction block, cites PDF p.367 / Book p.362 with 2/2 verbatim quotes, renders the Figure 8–6 explanation split into caption/text/inferred with the figure image, and reports **medium** confidence. No console errors.

## 6. Honest limitations

* 37 questions is a small sample; category-level percentages move several points per question.
* Sentence-level support uses MiniLM similarity and lexical overlap; it flags *unmatched* sentences, which is a heuristic and can over-flag good paraphrase or under-flag a fluent but unsupported sentence.
* Strict citation precision (85.7 %) is dominated by narrow gold labels, not wrong citations — every citation's quote was confirmed in the raw PDF.
* Equation-heavy claims still rely on a token-coverage fallback for raw-PDF confirmation, because the PDF's math glyphs do not extract cleanly.
* Gemini availability varies; an outage still produces the labelled extractive fallback.

## 7. Reproduce

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\reliability_eval.py --tag improved
.\.venv\Scripts\python.exe -m pytest tests
```
