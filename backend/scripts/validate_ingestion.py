"""Per-chapter validation of the processed book data against the original PDF.

For every one of the 18 chapters (plus front matter and index) this checks, independently of the
extractor code (PyMuPDF is used directly on the PDF):
  * boundaries: chapter opener page contains the chapter number + title; ranges contiguous
  * page mapping: every page's printed number equals the PDF's embedded page label
  * TOC sections: each section title is found on its stated PDF page; printed page correct
  * text coverage: extracted words / raw PDF words per page (flag < 80 %)
  * figures: caption numbers present in the raw PDF vs figures detected; each detected figure's
    caption is on its page; crop image exists
  * equations: number of equation blocks; pages with unmapped math-font glyphs
  * chunks: count; every chunk's text is on its cited page

Writes data/eval/ingestion_validation.json and prints a per-chapter table.
Usage: .venv\\Scripts\\python.exe scripts\\validate_ingestion.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import BOOK_PDF_PATH, EVAL_DIR, FIGURES_DIR, PROCESSED_DIR  # noqa: E402

CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
CAPTION_IN_PDF = re.compile(r"(?m)^\s*Figure\s+(\d+)\s*[–-]\s*(\d+)\.?\s+\S")


LIG = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl"}


def norm(t: str) -> str:
    for k, v in LIG.items():
        t = t.replace(k, v)
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def main() -> None:
    doc = pymupdf.open(str(BOOK_PDF_PATH))
    pages = json.loads((PROCESSED_DIR / "pages.json").read_text(encoding="utf-8"))
    chunks = json.loads((PROCESSED_DIR / "chunks.json").read_text(encoding="utf-8"))
    man = json.loads((PROCESSED_DIR / "book_manifest.json").read_text(encoding="utf-8"))
    pmap = {p["pdf_page"]: p for p in pages}
    raw = {i + 1: doc[i].get_text() for i in range(len(doc))}

    # Caption-like lines in the raw PDF, attributed to the page where they start a line, with
    # in-text references ("Figure 2–1 shows") excluded by requiring caption font (<= 9.4 pt).
    pdf_captions: dict[tuple[int, int], int] = {}
    for i in range(len(doc)):
        for b in doc[i].get_text("dict")["blocks"]:
            if b.get("type") != 0:
                continue
            for line in b["lines"]:
                txt = "".join(s["text"] for s in line["spans"]).strip()
                size = max((s["size"] for s in line["spans"]), default=0)
                m = re.match(r"^Figure\s+(\d+)\s*[–-]\s*(\d+)", txt)
                if m and size <= 9.4:
                    pdf_captions.setdefault((int(m.group(1)), int(m.group(2))), i + 1)

    rows = []
    chapters = man["chapters"]
    for idx, ch in enumerate(chapters):
        a, b = ch["pdf_start_page"], ch["pdf_end_page"]
        rng = range(a, b + 1)
        num = ch["number"]
        r: dict = {"id": ch["id"], "number": num, "title": ch["title"], "pdf_pages": f"{a}-{b}",
                   "book_pages": f"{ch['book_start_page']}-{ch['book_end_page']}", "n_pages": b - a + 1}
        # Boundaries
        opener = norm(raw[a][:600])
        title_words = [w for w in norm(ch["title"]).split() if len(w) > 3][:4]
        r["opener_has_title"] = all(w in opener for w in title_words)
        r["opener_has_number"] = num is None or bool(re.match(rf"^\s*{num}\b", raw[a]))
        r["contiguous_with_next"] = idx + 1 == len(chapters) or chapters[idx + 1]["pdf_start_page"] == b + 1
        r["pages_assigned_to_chapter"] = sum(1 for p in rng if pmap[p]["chapter_id"] == ch["id"])
        # Page mapping
        r["page_label_mismatches"] = [p for p in rng if p > 1 and pmap[p]["book_page"] != doc[p - 1].get_label()]
        # Sections
        secs = ch.get("sections", [])
        sec_bad_page = []
        sec_not_found = []
        for s in secs:
            if s["book_page"] != doc[s["pdf_page"] - 1].get_label():
                sec_bad_page.append(s["title"])
            core = norm(re.sub(r"^\d+(\.\d+)*\s*", "", s["title"]))[:40]
            if core and core not in norm(raw[s["pdf_page"]]):
                sec_not_found.append((s["title"][:50], s["pdf_page"]))
        r["sections"] = len(secs)
        r["section_label_mismatches"] = len(sec_bad_page)
        r["sections_title_not_on_page"] = sec_not_found
        # Text coverage
        low = []
        for p in rng:
            rw = len(raw[p].split())
            ew = len(pmap[p]["text"].split())
            if rw > 50 and ew / rw < 0.8:
                low.append((p, rw, ew))
        r["low_coverage_pages"] = low
        r["words_raw"] = sum(len(raw[p].split()) for p in rng)
        r["words_extracted"] = sum(len(pmap[p]["text"].split()) for p in rng)
        # Figures
        figs = [f for f in man["figures"] if f["chapter_id"] == ch["id"]]
        have = {int(f["figure_id"].split("-")[1]) for f in figs if "-" in f["figure_id"]}
        in_pdf = sorted(n for (c, n) in pdf_captions if c == num) if num else []
        r["figures_in_pdf"] = len(in_pdf)
        r["figures_detected"] = len(figs)
        r["figures_missing"] = [f"Figure {num}-{n} (p.{pdf_captions[(num, n)]})" for n in in_pdf if n not in have]
        r["figures_wrong_page"] = [
            f["figure_id"] for f in figs
            if f["figure_id"].replace("-", "–") not in raw[f["pdf_page"]] and f["figure_id"] not in raw[f["pdf_page"]]
        ]
        r["figures_with_image"] = sum(1 for f in figs if f.get("image_filename") and (FIGURES_DIR / f["image_filename"]).exists())
        # Equations / glyphs
        r["equation_blocks"] = sum(1 for p in rng for bl in pmap[p]["blocks"] if bl["type"] == "equation")
        r["pages_with_unmapped_glyphs"] = sum(1 for p in rng if CTRL.search(pmap[p]["text"]))
        r["unmapped_glyphs"] = sum(len(CTRL.findall(pmap[p]["text"])) for p in rng)
        # Chunks
        ch_chunks = [c for c in chunks if c["chapter_id"] == ch["id"]]
        r["chunks"] = len(ch_chunks)
        r["chunks_not_on_page"] = sum(1 for c in ch_chunks if c["text"][:120] not in pmap[c["pdf_page"]]["text"])
        r["pages_without_chunks"] = [p for p in rng if not any(c["pdf_page"] == p for c in ch_chunks) and len(pmap[p]["text"]) > 200]
        ok = (
            r["opener_has_title"] and r["opener_has_number"] and r["contiguous_with_next"]
            and r["pages_assigned_to_chapter"] == r["n_pages"] and not r["page_label_mismatches"]
            and not r["section_label_mismatches"] and not r["low_coverage_pages"] and not r["figures_wrong_page"]
            and r["chunks_not_on_page"] == 0
        )
        r["structural_ok"] = ok
        rows.append(r)

    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    (EVAL_DIR / "ingestion_validation.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")

    hdr = f"{'chapter':<14}{'pdf':>10}{'book':>10}{'ok':>4}{'lblErr':>7}{'secs':>6}{'secMiss':>8}{'cov%':>6}{'figPDF':>7}{'figDet':>7}{'img':>5}{'eq':>5}{'glyphPg':>8}{'chunks':>7}"
    print(hdr)
    for r in rows:
        cov = 100 * r["words_extracted"] / max(1, r["words_raw"])
        print(f"{r['id']:<14}{r['pdf_pages']:>10}{r['book_pages']:>10}{'Y' if r['structural_ok'] else 'N':>4}"
              f"{len(r['page_label_mismatches']):>7}{r['sections']:>6}{len(r['sections_title_not_on_page']):>8}{cov:>6.1f}"
              f"{r['figures_in_pdf']:>7}{r['figures_detected']:>7}{r['figures_with_image']:>5}{r['equation_blocks']:>5}"
              f"{r['pages_with_unmapped_glyphs']:>8}{r['chunks']:>7}")
    print("\nIssues:")
    for r in rows:
        for k in ("page_label_mismatches", "sections_title_not_on_page", "low_coverage_pages", "figures_missing", "figures_wrong_page", "pages_without_chunks"):
            if r[k]:
                print(f"  {r['id']}: {k} = {r[k][:6]}{' …' if len(r[k]) > 6 else ''}")
        for k in ("opener_has_title", "opener_has_number", "contiguous_with_next"):
            if not r[k]:
                print(f"  {r['id']}: {k} = False")


if __name__ == "__main__":
    main()
