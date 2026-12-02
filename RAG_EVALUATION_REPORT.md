# RAG Evaluation Report

**Date:** 2026-11-25 · **Harness:** `backend/scripts/rag_eval.py` · **Dataset:** `data/eval/gold_eval_dataset.json`
**Raw results:** `data/eval/rag_eval_results.json` (final), `.audit_backup/rag_eval_results_run1.json` (run 1), `.audit_backup/rag_eval_results_run2.json` (run 2 before the q02 re-run).
**System under test:** hybrid retriever (MiniLM-L6 dense + BM25, RRF, ms-marco cross-encoder) → Gemini (`gemini-3.5-flash-lite` first in the fallback chain) → claim and quote verifier.

## 1. Why the old numbers were replaced

The dashboard used to show **"RAG citation accuracy 82 %"** and **"hallucination rate 0 %"** from `scripts/run_evaluation.py`. Reading that code shows the numbers could not be trusted:

* `citation_ok = all(c["pdf_page"] in page_map …)`. A citation counted as correct if the page number **exists in the book**. Any page from 1 to 764 passes.
* `quotes_ok` re-checked the quotes in the response. When the model's quote was wrong, the verifier had already **replaced it with a real sentence from the chunk** and labelled it verified, so this check was tautological.
* `hallucinated` was derived from those two checks, so 0 % carried no information.
* The query-expansion synonym map contains eval-specific strings (e.g. "Radon transform 1917", "displacement threshold 86 keV"), which inflates scores on that question set.

These numbers are no longer shown. The legacy files are kept only for history.

## 2. Method

* **38 questions:** 34 answerable plus 4 not answerable from the book. Category counts: 6 basic conceptual, 14 technical, 4 formula, 1 mathematical, 3 figure interpretation, 2 comparison, 2 cross-chapter, 2 multi-page.
* **Coverage:** the answerable questions span **all 18 chapters**.
* **Gold pages are not hand-typed.** Each item has regex `gold_patterns` that must all match a non-reference page within `gold_chapters`. The script resolves these to PDF pages from the extracted text every time it runs, and I reviewed every resolved set manually (two patterns were tightened and one question replaced when the first resolution was empty or too broad).
* **Retrieval metrics (no LLM):** Recall@K (any gold page among the top-K chunk pages), Precision@K (share of the top-K chunks that are on gold pages), MRR@10, chapter hit@10, latency. Dense-only and BM25-only ablations come from the same indexes.
* **End-to-end metrics (live Gemini):**
  * abstention behaviour;
  * **citation page accuracy**: share of citations on a gold page;
  * **claim quote verbatim rate**: each claim's quote is independently re-checked against `pages.json` *and* must carry the verifier's `quote_verified` flag. This is the faithfulness proxy;
  * inline page references outside the retrieved evidence;
  * answer keyword relevance;
  * latency.
* **No LLM judge was used.** Faithfulness beyond verbatim support was checked manually on samples (§5).

## 3. Retrieval results (34 answerable questions)

| Metric | **Hybrid (production)** | Dense only | BM25 only |
|---|---|---|---|
| Recall@1 | **73.5 %** | 52.9 % | 67.6 % |
| Recall@3 | **94.1 %** | 85.3 % | 85.3 % |
| Recall@5 | **94.1 %** | 88.2 % | 91.2 % |
| Recall@10 | **100.0 %** | 94.1 % | 94.1 % |
| Precision@1 | 73.5 % | 52.9 % | 67.6 % |
| Precision@5 | 45.3 % | 44.1 % | 50.0 % |
| Precision@10 | 32.4 % | 31.8 % | 38.8 % |
| **MRR@10** | **0.827** | 0.702 | 0.768 |
| Chapter hit@10 | 100 % | 97.1 % | 100 % |
| Latency (median / p95) | 3.0 s / 4.9 s with the CPU idle (run 1); 9.6 s / 15.5 s while the live backend shared the CPU | — | — |

The hybrid pipeline beats both single retrievers on recall and MRR. BM25 alone has slightly higher precision@5/10, because the cross-encoder plus the multi-chapter diversity rule deliberately spreads results.

**By category (hybrid, Recall@5 / MRR):**

| Category | Recall@5 | MRR |
|---|---|---|
| Basic conceptual | 100 % | 0.89 |
| Technical | 93 % | 0.82 |
| Formula | 100 % | 0.83 |
| Mathematical | 100 % | 1.00 |
| Figure interpretation | **67 %** | 0.71 |
| Comparison | 100 % | 1.00 |
| Cross-chapter | 100 % | **0.42** |
| Multi-page | 100 % | 1.00 |

**Retrieval misses (Recall@5 = 0):**
* **q15 "What does Figure 7–24 illustrate…"**: top 5 were pages 329, 349, 327, 330 (text about PCA next to the figure); the caption page 328 was ranked lower. Figure captions are short chunks and rank below the surrounding prose. *Improvement:* boost chunks whose caption ID matches a figure number in the query.
* **q27 "How does FEM detect medium-range order?"**: retrieved pages 730/731 define the normalized variance used to detect MRO. My gold pattern ("medium-range order" text) only matched 727–728. This is a **gold-label artefact, not a real miss**.

## 4. End-to-end results

| Metric | Run 1 (pre-prompt fix, Gemini partly down) | **Final** (run 2 + q02 re-run) |
|---|---|---|
| Answerable questions answered | 76.5 % (26/34) | **100 % (34/34)** |
| False abstention | 23.5 % (7 outage fallbacks + 1 real: q33) | **0 %** |
| Out-of-book questions correctly abstained | 100 % (4/4) | **100 % (4/4)**, all with 0 citations |
| Citations on a gold page (strict) | 66.2 % of 65 | **64.3 % of 84** |
| Citations in a gold chapter | 84.6 % | **83.3 %** |
| Answers citing ≥ 1 gold page | 100 % | **97.1 %** (q08 cited pp.179/436, both describing spectrum imaging, not gold p.172) |
| **Claim quotes verbatim on the cited page** | 96.9 % of 96 | **97.6 % of 127** |
| Answers with an inline page ref outside the evidence | 0 | **1** (q29 mentioned p.350; flagged `[unverified page]` in the answer) |
| Answer keyword relevance | 100 % | **100 %** |
| Errors / LLM-outage fallbacks in final data | 0 / 7 | **0 / 0** |
| Latency median / max | 14.3 s / 52.8 s | **12.6 s / 53.0 s** |

**Infrastructure vs application failures.** During run 1 and the start of run 2, Gemini returned **HTTP 503** (overloaded) for every model/key combination: 101 and 80 503-lines respectively in the logs (`.audit_backup/e2e_eval*.log`). The affected questions (7 in run 1; only q02 in run 2) got the honest extractive fallback. **q02 was re-run** with `rag_eval.py --rerun-unavailable` and answered correctly (1 citation on gold p.12, 2/2 quotes verbatim). The only *application* failure in run 1, q33 (an over-conservative refusal of a multi-part question), was fixed by a prompt change (B-18) and answered in run 2 with 2/2 gold citations.

### 4.1 Off-gold citations: are they wrong?

Every one of the 30 off-gold citations in the final run was reviewed manually against its page:

* **28 are on-topic support.** Examples:
  * p.375 (Ch. 8): "approaching a Z² Rutherford-like relationship for a detector annulus with a large inner radius";
  * p.741 (Ch. 18): FEM in STEM and TEM measure the same data "by the principle of reciprocity";
  * p.131/p.621: Ronchigram as a shadow image;
  * p.52/p.41: history of the frozen-phonon method;
  * p.179/p.436: spectrum imaging definition.
* **2 are only partially relevant.** p.33 (Pt atoms in a zeolite) for a semiconductor atom-counting question; p.620 (Deltrap's corrector) for the sub-ångström history question.
* **0 cite a page that does not discuss the topic.**

**Adjudicated citation relevance: 82/84 = 97.6 % relevant, 2 partially relevant, 0 irrelevant.** The strict 64.3 % mostly reflects narrow gold patterns. Both figures are reported, and the strict one is what the dashboard shows.

### 4.2 Faithfulness (claims whose quote is not verbatim)

3 of 127 claims (q10, q14, q28) carried a model quote that could not be found on the page. All three are **formula questions**: the formula category scores 10/13 verbatim versus 100 % in every other category. This is consistent with the unmapped math glyphs in the extracted text (INGESTION report §6). The model "cleans" symbols when quoting, so exact matching fails. These claims are shown in the UI as *"Model's quote was not found verbatim — showing the closest sentence"*, and the answer's confidence is downgraded. Before the audit they were labelled verified.

### 4.3 Manual answer checks (sample)

| Q | Check against the book | Verdict |
|---|---|---|
| Reciprocity (ad-hoc) | Claims and quotes on pp.103–104 match the text (time-reversibility under elastic scattering; BF STEM ≡ HRTEM via reciprocity) | ✅ faithful |
| q02 von Ardenne resolution | Book p.12: 40 nm resolution, ZnO crystals | ✅ |
| Missing wedge (generated flashcards) | p.365: upper tilt limit → missing wedge and elongation; p.386: dual-axis reconstruction | ✅ |
| Research compare (incoherent ADF) | Quotes on pp.56/115/154 verbatim; one prose ref (p.104) not among the evidence was correctly flagged | ✅ (flag working) |
| u01–u04 (MRI magnets, SARS-CoV-2, Nion price, 4D-STEM 2018) | Abstained, no citations | ✅ |

## 5. Limitations of this evaluation

* 34 answerable questions is a small sample; confidence intervals are wide (±~10 points on recall).
* Some questions reuse the book's own wording, which favours BM25 and inflates recall relative to how a student phrases things.
* Keyword relevance is a weak proxy. No graded answer-quality or LLM-judge scoring was done.
* The model is non-deterministic, so re-runs vary by a few points.
* Gemini availability was intermittent during the audit.

## 6. Reproduce

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\rag_eval.py                      # retrieval + ablations (~2 min)
.\.venv\Scripts\python.exe scripts\rag_eval.py --e2e                # + live answers (~10-20 min)
.\.venv\Scripts\python.exe scripts\rag_eval.py --rerun-unavailable  # re-ask only outage-affected questions
```
