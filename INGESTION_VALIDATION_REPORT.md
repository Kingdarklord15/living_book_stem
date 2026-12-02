# Ingestion Validation Report

**Source:** `data/source/978-1-4419-7200-2.pdf` (Pennycook & Nellist, *Scanning Transmission Electron Microscopy: Imaging and Analysis*, Springer 2011). The original file was never modified.
**Date:** 2026-11-25
**How it was validated:** the processed data (`data/processed/*.json`) was compared against the PDF itself, opened independently with PyMuPDF. The checks are automated in `backend/tests/test_ingestion_data.py` (9 tests, all passing). The ad-hoc script used during the audit is `.audit_backup/validate_ingestion.py`.

## 1. Summary

| Check | Before audit | After audit | Status |
|---|---|---|---|
| PDF pages extracted | 764 / 764, in order | 764 / 764, in order | ✅ |
| Page text vs raw PDF text (words ≥ 80 %) | 764 / 764 | unchanged (text byte-identical) | ✅ |
| Duplicate page texts | 0 | 0 | ✅ |
| **Printed page number = PDF page label** | **742 / 764 pages; 28 / 319 TOC sections** | **763 / 764 pages** (cover only); **319 / 319 sections** | ✅ fixed |
| Chapters detected | 18 + front matter + index | same | ✅ |
| Chunks whose text is on their cited page | 1769 / 1769 | 1769 / 1769 | ✅ |
| **Figures detected** | **408** | **418** | ✅ improved (2 still missed) |
| Figure crop images | 331 | 338 | ⚠ 80 figures have no crop |
| Figure on the page its caption is on | 408 / 408 | 418 / 418 | ✅ |
| Tables detected | 5 / 6 | 5 / 6 | ⚠ Table 4–1 missed |
| Replacement chars (U+FFFD) / private-use glyphs / un-normalized ligatures | 0 / 0 / 0 | 0 / 0 / 0 | ✅ |
| **Unmapped math-font glyphs (control chars)** | 1,179 on 132 pages | unchanged | ❌ known limitation |
| Stacked equations (fractions, radicals) | layout lost | unchanged | ❌ known limitation |

## 2. Page numbering: PDF page vs printed page (bug B-01, fixed)

The extractor computed printed page numbers as `pdf_page − 11` whenever a page had no running header. Chapter-opening pages never have one, and neither does the TOC (`extract_toc_structure`). The PDF omits the blank verso pages between chapters, so the offset grows through the book:

| Item | PDF page | Shown before | Printed (PDF label) |
|---|---|---|---|
| Ch. 3 opener | 127 | 116 | **117** |
| Ch. 7 opener | 297 | 286 | **291** |
| Ch. 13 opener | 540 | 529 | **537** |
| Ch. 18 opener | 727 | 716 | **725** |
| §18.5 "STEM FEM Experiments" | 750 | 739 | **748** |
| Index | 759 | 748 | **757** |

**Impact.** 291 of the 319 TOC section entries, all 18 chapter book-page ranges, and 50 chunk headers carried wrong printed page numbers. The same applied to every derived item that pointed at a chapter-opening page: 98 chapter-intelligence fields, 9 learn-bank items, 26 knowledge-graph nodes and 26 Visual Studio items. Running-header pages were already correct, and **PDF page numbers (used for navigation and citations) were always correct**.

**Fix.** `page_label()` in `backend/app/ingestion/pdf_extractor.py` now reads the publisher's embedded PDF page labels. `scripts/migrate_page_labels.py` re-ran extraction, refused to continue unless all page text was byte-identical (it was), and patched every derived file. It re-embedded only the 50 affected chunks, updated their ChromaDB metadata, and rebuilt BM25. **Chunk IDs did not change.**

**Verification.** `test_book_page_numbers_match_pdf_page_labels` and `test_toc_sections_and_chapter_ranges_use_labels` pass. In the UI, PDF p.127 now shows "Bk 117" and PDF p.728 shows "Bk 726".

## 3. Chapter coverage

| Chapter | PDF pages | Printed pages | Chunks |
|---|---|---|---|
| Front matter: Preface / Contents / Contributors | 5 / 6–7 / 8–11 | v / vii–viii / ix–xii | 1 / 0 (excluded by design) / 4 |
| 1 A Scan Through the History of STEM | 12–101 | 1–90 | 191 |
| 2 The Principles of STEM Imaging | 102–126 | 91–115 | 53 |
| 3 The Electron Ronchigram | 127–171 | 117–161 | 107 |
| 4 Spatially Resolved EELS | 172–214 | 163–205 | 96 |
| 5 Energy Loss Near-Edge Structures | 215–253 | 207–245 | 93 |
| 6 Simulation and Interpretation of Images | 254–296 | 247–289 | 113 |
| 7 X-Ray Energy-Dispersive Spectrometry | 297–357 | 291–351 | 128 |
| 8 STEM Tomography | 358–397 | 353–392 | 86 |
| 9 Scanning Electron Nanodiffraction | 398–432 | 393–427 | 85 |
| 10 Applications of Aberration-Corrected STEM & EELS | 433–470 | 429–466 | 93 |
| 11 Application to Ceramic Interfaces | 471–525 | 467–521 | 121 |
| 12 Application to Semiconductors | 526–539 | 523–536 | 26 |
| 13 Heterogeneous Catalysts by Ex Situ and In Situ STEM | 540–585 | 537–582 | 102 |
| 14 Structure of Quasicrystals | 586–617 | 583–614 | 69 |
| 15 Atomic-Resolution STEM at Low Primary Energies | 618–661 | 615–658 | 116 |
| 16 Low-Loss EELS in the STEM | 662–691 | 659–688 | 78 |
| 17 Variable Temperature EELS | 692–726 | 689–723 | 91 |
| 18 Fluctuation Microscopy in the STEM | 727–758 | 725–756 | 84 |
| Index | 759–764 | 757–762 | 30 (excluded from retrieval) |

Chapters are contiguous, with no gaps or overlaps (`test_all_18_chapters_present_and_contiguous`). Every chapter-opening page starts with the correct chapter number, title and authors.

## 4. Chunking

* 1,769 chunks. Words per chunk: min 16, median 250, max 703. Target size is 280 words with a 55-word overlap.
* Chunks never cross a page boundary, so each chunk's `pdf_page` is exact. The trade-off is that a paragraph split across two pages becomes two chunks.
* 244 reference-list chunks and 30 index chunks are tagged and excluded from retrieval unless the question asks for references.
* No duplicate chunks exist on any page. Every chunk's first 120 characters appear verbatim on its cited page (`test_chunks_are_on_their_cited_page`).

## 5. Figures and tables (bug B-02, fixed)

* The caption regex required a period after the figure number. Captions such as "Figure 4–13 Spectrum image…" were therefore dropped, along with captions sharing a text block with in-figure labels ("10 nm a Figure 13–21. …").
* The fix only accepts the period-less form at caption font size: captions are 9 pt, body text 10 pt. Without that guard, the 73 body paragraphs that *start* with "Figure 2–1 shows…" would have been misread as captions.
* Recovered: Figures 4–13, 7–22, 7–23, 7–24, 7–25, 7–35, 7–38, 7–39, 13–21, 16–3 (408 → 418).
* **Still missed:** Figures 13–1 and 13–2, whose text blocks start with the running header. **80 of 418** figures have no cropped image, because the crop heuristic gives up when the caption sits near the top of the page. They are still listed with their captions and page.
* Tables: 5 of the 6 table captions are detected. Table 4–1 is missed. Table *content* is not structured; it is kept as text blocks.

## 6. Equations and symbols (known limitation, not fixed)

* 161 blocks are classified as equations. Simple linear equations extract cleanly, e.g. PDF p.23: `ϕ ( R ) = e i σ V ( R ) , (2)`.
* **Stacked layouts are scrambled.** On PDF p.365 (missing-wedge elongation, Eq. 3), the fraction and square root extract as `\x16 α + sin α cos α α − sin α cos α . (3) e =`, which loses the numerator/denominator structure.
* **1,179 unmapped math-font glyphs on 132 pages** are left in the text as control characters (`\x08`, `\x06`, `\x05`, …). Example: PDF p.738, `V ( d , \x0e )`. These come from symbol fonts without a Unicode mapping.
* Impact: retrieval and answers about formula-heavy passages see degraded symbols. The **Original PDF** view in the reader always shows the true equation. Fixing this needs a per-font glyph map or math OCR (e.g. a LaTeX-OCR pass on equation regions).

## 7. References

* 1,896 reference entries extracted (`references.json`), tagged per chapter.
* The bibliography is not linked to in-text citations.

## 8. Per-chapter validation: all 18 chapters, checked individually

`backend/scripts/validate_ingestion.py` checks **every chapter separately** against the PDF, using PyMuPDF directly rather than the extractor's own output logic. Results are in `data/eval/ingestion_validation.json` (final run, after all fixes):

| Chapter | PDF pp. | Printed pp. | Structural OK¹ | Label errors | TOC sections | Text coverage² | Figures in PDF³ | Detected | With crop | Eq. blocks | Pages w/ bad glyphs | Chunks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 12–101 | 1–90 | ✅ | 0 | 12 | 104.6 % | 49 | 49 | 35 | 17 | 6 | 191 |
| 2 | 102–126 | 91–115 | ✅ | 0 | 16 | 110.1 % | 11 | 11 | 11 | 14 | 10 | 53 |
| 3 | 127–171 | 117–161 | ✅ | 0 | 18 | 112.2 % | 17 | 17 | 15 | 41 | 26 | 107 |
| 4 | 172–214 | 163–205 | ✅ | 0 | 35 | 102.5 % | 17 | 17 | 16 | 13 | 4 | 96 |
| 5 | 215–253 | 207–245 | ✅ | 0 | 20 | 109.7 % | 26 | 26 | 19 | 11 | 11 | 93 |
| 6 | 254–296 | 247–289 | ✅ | 0 | 12 | 106.7 % | 16 | 16 | 16 | 12 | 12 | 113 |
| 7 | 297–357 | 291–351 | ✅ | 0 | 21 | 107.1 % | 42 | 42 | 32 | 15 | 14 | 128 |
| 8 | 358–397 | 353–392 | ✅ | 0 | 25 | 100.8 % | 25 | 25 | 21 | 2 | 2 | 86 |
| 9 | 398–432 | 393–427 | ✅ | 0 | 16 | 105.4 % | 15 | 15 | 13 | 8 | 13 | 85 |
| 10 | 433–470 | 429–466 | ✅ | 0 | 13 | 103.6 % | 33 | 33 | 32 | 1 | 5 | 93 |
| 11 | 471–525 | 467–521 | ✅ | 0 | 28 | 105.1 % | 43 | 43 | 34 | 3 | 3 | 121 |
| 12 | 526–539 | 523–536 | ✅ | 0 | 11 | 102.3 % | 8 | 8 | 8 | 0 | 0 | 26 |
| 13 | 540–585 | 537–582 | ✅ | 0 | 19 | 100.4 % | 25 | **23** | 15 | 2 | 2 | 102 |
| 14 | 586–617 | 583–614 | ✅ | 0 | 14 | 106.6 % | 22 | 22 | 20 | 3 | 4 | 69 |
| 15 | 618–661 | 615–658 | ✅ | 0 | 17 | 102.2 % | 17 | 17 | 15 | 8 | 6 | 116 |
| 16 | 662–691 | 659–688 | ✅ | 0 | 15 | 101.7 % | 13 | 13 | 11 | 2 | 1 | 78 |
| 17 | 692–726 | 689–723 | ✅ | 0 | 13 | 106.9 % | 23 | 23 | 13 | 0 | 1 | 91 |
| 18 | 727–758 | 725–756 | ✅ | 0 | 14 | 112.0 % | 18 | 18 | 12 | 9 | 12 | 84 |
| **Total** | 12–758 | | **18/18** | **0** | 319 | | **420** | **418** | 338 | 161 | 132 | 1732 (+37 front matter/preface/contributors/index = 1769) |

¹ The chapter opener carries the chapter number and title words; the range is contiguous with the next chapter; every page is assigned to the chapter; 0 page-label errors; 0 section-label errors; no page under 80 % text coverage; every figure caption is on its page; every chunk is on its page.
² Extracted words ÷ raw PDF words. Values above 100 % come from dehyphenation and spacing splits; no page in any chapter is below 80 %.
³ 9-pt caption lines (`Figure N–M`) in the raw PDF, so in-text references are excluded.

Front matter (pp.5–11) and the index (pp.759–764) also pass. TOC pages 6–7 intentionally have no chunks.

**Findings from this pass:**
* **B-25 (fixed).** Five TOC section titles were not found verbatim on their stated page. Three were a validator artefact (the page uses the "ﬁ" ligature, and the validator now normalizes it). Two were **real data errors in the PDF's own bookmark text**: "11.2.3 Dislocation Core Structures of **0**-Al2O3" (printed heading: **α**-Al2O3, p.474) and "11.5.3 … SrTiO3/Nb**0**SrTiO3/…" (printed: Nb**–**SrTiO3, p.503). The extractor now corrects these (`TOC_TITLE_FIXES`). Re-extraction confirmed byte-identical page text, and the reader TOC shows the correct titles.
* Section placement: all 319 numbered sections are on their stated PDF pages, with correct printed page numbers.
* Remaining: Figures 13–1 and 13–2 (pp.545–546) are not detected, 80 figures have no crop image, and the math-glyph issue in §6 remains.

## 9. How to reproduce

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests\test_ingestion_data.py -v
# Inspect an equation page:
.\.venv\Scripts\python.exe -c "import json;P=json.load(open('../data/processed/pages.json',encoding='utf-8'));print(repr(P[364]['text'][:1500]))"
```
