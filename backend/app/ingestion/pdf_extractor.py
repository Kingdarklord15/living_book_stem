from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pymupdf

from ..config import BOOK_METADATA, BOOK_PDF_PATH, FIGURES_DIR, PROCESSED_DIR

LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "ft",
    "\ufb06": "st",
    "\u00a0": " ",
}

KEEP_HYPHEN_PREFIXES = (
    "aberration-",
    "atomic-",
    "angle-",
    "beam-",
    "bright-",
    "co-",
    "cross-",
    "dark-",
    "double-",
    "electron-",
    "energy-",
    "ex-",
    "field-",
    "first-",
    "five-",
    "four-",
    "full-",
    "high-",
    "in-",
    "long-",
    "low-",
    "medium-",
    "mono-",
    "multi-",
    "nano-",
    "near-",
    "non-",
    "off-",
    "on-",
    "one-",
    "out-",
    "post-",
    "pre-",
    "quasi-",
    "real-",
    "re-",
    "scanning-",
    "second-",
    "self-",
    "semi-",
    "short-",
    "single-",
    "small-",
    "solid-",
    "sub-",
    "super-",
    "three-",
    "time-",
    "two-",
    "ultra-",
    "wide-",
    "x-",
    "z-",
)

ROMAN_MAP = {5: "v", 6: "vii", 7: "viii", 8: "ix", 9: "x", 10: "xi", 11: "xii"}

CHAPTER_AUTHORS = {
    1: "Stephen J. Pennycook",
    2: "Peter D. Nellist",
    3: "Andrew R. Lupini",
    4: "Mathieu Kociak, Odile Stéphan, Michael G. Walls, Marcel Tencé, and Christian Colliex",
    5: "Guillaume Radtke and Gianluigi A. Botton",
    6: "Leslie J. Allen, Scott D. Findlay, and Mark P. Oxley",
    7: "Masashi Watanabe",
    8: "Paul A. Midgley and Matthew Weyland",
    9: "Jian-Min Zuo and Jing Tao",
    10: "Maria Varela, Jaume Gazquez, Timothy J. Pennycook, Cesar Magen, Mark P. Oxley, and Stephen J. Pennycook",
    11: "Yuichi Ikuhara and Naoya Shibata",
    12: "James M. LeBeau, Dmitri O. Klenov, and Susanne Stemmer",
    13: "Peter A. Crozier",
    14: "Eiji Abe",
    15: "Ondrej L. Krivanek, Matthew F. Chisholm, Niklas Dellby, and Matthew F. Murfitt",
    16: "Nigel D. Browning, Ilke Arslan, Rolf Erni, and Bryan W. Reed",
    17: "Robert F. Klie, Weronika Walkosz, Guang Yang, and Yuan Zhao",
    18: "Paul M. Voyles, Stephanie Bogle, and John R. Abelson",
}


def page_label(doc: pymupdf.Document, pdf_page: int) -> str:
    """Printed page number for a 1-based PDF page, taken from the PDF's embedded page labels.

    The PDF omits blank verso pages between chapters, so printed numbers drift away from
    ``pdf_page - 11`` (by up to 9 pages near the end of the book). The embedded labels are the
    publisher's authoritative mapping; arithmetic is only a last-resort fallback.
    """
    try:
        label = doc[pdf_page - 1].get_label()
    except Exception:
        label = ""
    if label and label != "C1":
        return label
    if pdf_page <= 4:
        return f"fm-{pdf_page}"
    return str(pdf_page - 11) if pdf_page >= 12 else ROMAN_MAP.get(pdf_page, str(pdf_page))


def normalize_text(text: str) -> str:
    for k, v in LIGATURES.items():
        text = text.replace(k, v)
    # Remove soft hyphens and stray control characters
    text = text.replace("\xad", "")
    return text


def dehyphenate_lines(lines: list[str]) -> str:
    if not lines:
        return ""
    merged = normalize_text(lines[0].strip())
    for raw_line in lines[1:]:
        nxt = normalize_text(raw_line.strip())
        if not nxt:
            continue
        if merged.endswith("-") and len(merged) >= 2 and merged[-2].isalpha() and nxt[0].islower():
            last_token = merged.split()[-1].lower()
            if any(last_token.endswith(p) for p in KEEP_HYPHEN_PREFIXES) or (
                len(last_token) <= 3 and last_token[:-1] in {"z", "x", "c", "p", "n", "k", "s", "d"}
            ):
                merged = merged + nxt
            else:
                merged = merged[:-1] + nxt
        else:
            merged = merged + " " + nxt
    return re.sub(r"\s+", " ", merged).strip()


# The PDF's own bookmark (outline) text lost two glyphs that are correct in the printed headings
# (PDF p.474 and p.503). Verified against the page text during the 2026-11-25 audit.
TOC_TITLE_FIXES = {
    "Dislocation Core Structures of 0-Al2O3": "Dislocation Core Structures of α-Al2O3",
    "SrTiO3/Nb0SrTiO3/SrTiO3": "SrTiO3/Nb–SrTiO3/SrTiO3",
}


def clean_toc_title(raw_title: str) -> str:
    t = normalize_text(raw_title).replace("INTnl;", "").strip()
    t = re.sub(r"\s+", " ", t)
    for bad, good in TOC_TITLE_FIXES.items():
        t = t.replace(bad, good)
    return t


def extract_toc_structure(doc: pymupdf.Document) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    raw_toc = doc.get_toc()
    sections: list[dict[str, Any]] = []
    chapters: list[dict[str, Any]] = []

    top_items = [(clean_toc_title(t), p) for lvl, t, p in raw_toc if lvl == 1]
    total_pages = len(doc)

    for idx, (title, start_page) in enumerate(top_items):
        end_page = (top_items[idx + 1][1] - 1) if idx + 1 < len(top_items) else total_pages
        ch_match = re.match(r"^(\d+)\s+(.+)$", title)
        if ch_match:
            ch_num = int(ch_match.group(1))
            ch_title = ch_match.group(2).strip()
            ch_id = f"ch-{ch_num}"
            authors = CHAPTER_AUTHORS.get(ch_num, "")
            book_start = page_label(doc, start_page)
            book_end = page_label(doc, end_page)
            chapters.append(
                {
                    "id": ch_id,
                    "number": ch_num,
                    "title": ch_title,
                    "authors": authors,
                    "pdf_start_page": start_page,
                    "pdf_end_page": end_page,
                    "book_start_page": book_start,
                    "book_end_page": book_end,
                    "page_count": end_page - start_page + 1,
                    "sections": [],
                }
            )
        else:
            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
            chapters.append(
                {
                    "id": slug,
                    "number": None,
                    "title": title,
                    "authors": "Stephen J. Pennycook & Peter D. Nellist (Eds.)" if slug in {"preface", "contents", "contributors"} else "",
                    "pdf_start_page": start_page,
                    "pdf_end_page": end_page,
                    "book_start_page": page_label(doc, start_page),
                    "book_end_page": page_label(doc, end_page),
                    "page_count": end_page - start_page + 1,
                    "sections": [],
                }
            )

    # Map sub-sections to chapters
    for lvl, raw_title, page in raw_toc:
        title = clean_toc_title(raw_title)
        ch_owner = next((c for c in chapters if c["pdf_start_page"] <= page <= c["pdf_end_page"]), None)
        if not ch_owner:
            continue
        sec = {
            "level": lvl,
            "title": title,
            "pdf_page": page,
            "book_page": page_label(doc, page),
            "chapter_id": ch_owner["id"],
        }
        sections.append(sec)
        if lvl >= 2:
            ch_owner["sections"].append(sec)

    return chapters, sections


def is_running_header_or_footer(bbox: tuple[float, float, float, float], text: str) -> bool:
    _, y0, _, y1 = bbox
    t = text.strip()
    if y0 < 45:
        if re.match(r"^\d+\s+[A-Z]", t) or re.match(r"^Chapter\s+\d+", t) or t in {"Preface", "Contents", "Contributors", "Index"}:
            return True
        if re.match(r"^[ivx]+\s+(Contents|Contributors|Preface)", t, re.I):
            return True
    if y0 > 650:
        if "S.J. Pennycook, P.D. Nellist (eds.)" in t or "DOI 10.1007/978-1-4419-7200-2" in t or "Springer Science+Business Media" in t:
            return True
    return False


def detect_book_page(pdf_page: int, blocks: list[dict[str, Any]], doc: pymupdf.Document | None = None) -> str:
    if doc is not None:
        return page_label(doc, pdf_page)
    if pdf_page <= 4:
        return f"fm-{pdf_page}"
    if pdf_page in ROMAN_MAP:
        return ROMAN_MAP[pdf_page]
    # Check running header for printed page number
    for b in blocks:
        if b.get("type") != 0:
            continue
        y0 = b["bbox"][1]
        if y0 < 45:
            txt = normalize_text(" ".join(s["text"] for l in b["lines"] for s in l["spans"])).strip()
            m1 = re.match(r"^(\d{1,3})\s+[A-Z]", txt)
            if m1:
                return m1.group(1)
            m2 = re.search(r"\b(\d{1,3})$", txt)
            if m2 and "Chapter" in txt:
                return m2.group(1)
    if pdf_page >= 12:
        return str(pdf_page - 11)
    return str(pdf_page)


def classify_block(text: str, max_font: float, is_bold: bool, has_math: bool) -> str:
    t = text.strip()
    # Captions are set in 9pt; body text is 10pt. A few captions omit the period after the
    # number ("Figure 4–13 Spectrum image ..."), whereas body text often *starts* with
    # "Figure 2–1 shows ...", so the period-less form is only accepted at caption size.
    caption_sized = 0 < max_font <= 9.4
    if re.match(r"^Figure\s+\d+[–-]\d+\.", t) or (caption_sized and re.match(r"^Figure\s+\d+[–-]\d+\s+[A-Z(]", t)):
        return "figure_caption"
    if re.match(r"^Table\s+\d+[–-]\d+\.", t) or (caption_sized and re.match(r"^Table\s+\d+[–-]\d+\s+[A-Z(]", t)):
        return "table_caption"
    if re.match(r"^\d+(\.\d+){1,3}\s+[A-Z]", t) and len(t) < 140:
        return "heading"
    if t == "References" or (is_bold and len(t) < 90 and max_font >= 11.0):
        return "heading"
    if re.search(r"\(\d+(\.\d+)?\)\s*$", t) and ("=" in t or has_math) and len(t) < 220:
        return "equation"
    return "paragraph"


def extract_figure_image(
    doc: pymupdf.Document,
    page: pymupdf.Page,
    pdf_page: int,
    cap_bbox: tuple[float, float, float, float],
    prev_body_y1: float,
    fig_id: str,
    ch_id: str,
) -> str | None:
    """Render crisp cropped region of a figure above its caption."""
    try:
        x0, y0, x1, y1 = cap_bbox
        page_rect = page.rect
        # Find top boundary: either after running header (y=48) or just below preceding body paragraph
        top_y = max(46.0, prev_body_y1 + 4.0) if prev_body_y1 > 46.0 and prev_body_y1 < y0 - 30.0 else 46.0
        # If caption is at the very top of page (rare), look below
        if y0 - top_y < 35.0:
            return None
        crop_rect = pymupdf.Rect(
            max(18.0, page_rect.x0 + 18),
            top_y,
            min(page_rect.x1 - 18, page_rect.x1 - 18),
            min(page_rect.y1 - 24, y1 + 4.0),
        )
        if crop_rect.height < 40 or crop_rect.width < 60:
            return None
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", fig_id)
        filename = f"{ch_id}_{safe_id}_p{pdf_page}.png"
        out_path = FIGURES_DIR / filename
        pix = page.get_pixmap(clip=crop_rect, dpi=140, alpha=False)
        pix.save(str(out_path))
        return filename
    except Exception:
        return None


def extract_book(pdf_path: Path = BOOK_PDF_PATH, render_figures: bool = True) -> dict[str, Any]:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open(str(pdf_path))
    chapters, sections = extract_toc_structure(doc)

    # Precompute section lookup per page
    sec_by_page: dict[int, str] = {}
    current_sec = "Front Matter"
    sec_ptr = 0
    sorted_secs = sorted(sections, key=lambda s: s["pdf_page"])

    pages_data: list[dict[str, Any]] = []
    all_figures: list[dict[str, Any]] = []
    all_tables: list[dict[str, Any]] = []
    all_references: list[dict[str, Any]] = []
    ocr_pages: list[int] = []

    for page_idx in range(len(doc)):
        pdf_page = page_idx + 1
        page = doc[page_idx]

        while sec_ptr < len(sorted_secs) and sorted_secs[sec_ptr]["pdf_page"] <= pdf_page:
            current_sec = sorted_secs[sec_ptr]["title"]
            sec_ptr += 1
        sec_by_page[pdf_page] = current_sec

        ch_owner = next((c for c in chapters if c["pdf_start_page"] <= pdf_page <= c["pdf_end_page"]), None)
        ch_id = ch_owner["id"] if ch_owner else "front-matter"
        ch_title = ch_owner["title"] if ch_owner else "Front Matter"
        ch_num = ch_owner["number"] if ch_owner else None

        page_dict = page.get_text("dict")
        raw_blocks = page_dict.get("blocks", [])
        book_page = detect_book_page(pdf_page, raw_blocks, doc)

        # Sort text blocks top-to-bottom, left-to-right
        text_blocks = [b for b in raw_blocks if b.get("type") == 0]
        text_blocks.sort(key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1)))

        structured_blocks: list[dict[str, Any]] = []
        last_body_y1 = 46.0
        in_references = current_sec.lower() == "references"

        # First pass to merge consecutive lines in a block cleanly
        for b in text_blocks:
            bbox = tuple(b["bbox"])
            lines_text: list[str] = []
            max_font = 0.0
            is_bold = False
            has_math = False
            for line in b.get("lines", []):
                line_parts: list[str] = []
                for span in line.get("spans", []):
                    stext = span.get("text", "")
                    if not stext:
                        continue
                    max_font = max(max_font, float(span.get("size", 10.0)))
                    fname = span.get("font", "").lower()
                    if "bold" in fname or "medi" in fname:
                        is_bold = True
                    if any(ch in stext for ch in "αβγδεθλμνπρσφχψω∑∫∂∇±×÷≤≥≈≠∞"):
                        has_math = True
                    line_parts.append(stext)
                joined_line = " ".join(line_parts).strip()
                if joined_line:
                    lines_text.append(joined_line)

            if not lines_text:
                continue

            block_text = dehyphenate_lines(lines_text)
            if not block_text:
                continue

            if is_running_header_or_footer(bbox, block_text):
                continue

            # Skip standalone chapter number box (huge font on chapter opener)
            if max_font >= 30 and re.match(r"^\d{1,2}$", block_text):
                continue

            btype = classify_block(block_text, max_font, is_bold, has_math)
            caption_text = block_text
            if btype not in ("figure_caption", "table_caption") and 0 < max_font <= 9.4:
                # Caption merged into the same text block as in-figure labels, e.g.
                # "10 nm a Figure 13–1. (a) Z-contrast image ..." — accept a short label prefix.
                pm = re.search(r"(Figure\s+\d+[–-]\d+(?:\.|\s+[A-Z(]).*)$", block_text)
                if pm and 0 < pm.start() <= 40:
                    btype = "figure_caption"
                    caption_text = pm.group(1)
            if btype == "heading":
                sec_match = re.match(r"^(\d+(?:\.\d+)*)\s+(.+)$", block_text)
                if sec_match or block_text == "References":
                    current_sec = block_text

            if btype == "figure_caption":
                fig_m = re.match(r"^(Figure\s+\d+[–-]\d+)\.?\s*(.+)$", caption_text)
                fig_label = fig_m.group(1).replace("–", "-") if fig_m else f"Figure p.{pdf_page}"
                fig_img = None
                if render_figures:
                    fig_img = extract_figure_image(
                        doc=doc,
                        page=page,
                        pdf_page=pdf_page,
                        cap_bbox=bbox,
                        prev_body_y1=last_body_y1,
                        fig_id=fig_label,
                        ch_id=ch_id,
                    )
                all_figures.append(
                    {
                        "figure_id": fig_label,
                        "caption": caption_text,
                        "chapter_id": ch_id,
                        "chapter_number": ch_num,
                        "chapter_title": ch_title,
                        "section": current_sec,
                        "pdf_page": pdf_page,
                        "book_page": book_page,
                        "image_filename": fig_img,
                    }
                )
            elif btype == "table_caption":
                tbl_m = re.match(r"^(Table\s+\d+[–-]\d+)\.?\s*(.+)$", block_text)
                tbl_label = tbl_m.group(1).replace("–", "-") if tbl_m else f"Table p.{pdf_page}"
                all_tables.append(
                    {
                        "table_id": tbl_label,
                        "caption": block_text,
                        "chapter_id": ch_id,
                        "chapter_number": ch_num,
                        "chapter_title": ch_title,
                        "section": current_sec,
                        "pdf_page": pdf_page,
                        "book_page": book_page,
                    }
                )
            else:
                if btype == "paragraph" and len(block_text) > 40:
                    last_body_y1 = bbox[3]

            if in_references and btype == "paragraph" and len(block_text) > 25:
                btype = "reference"
                all_references.append(
                    {
                        "chapter_id": ch_id,
                        "pdf_page": pdf_page,
                        "book_page": book_page,
                        "text": block_text,
                    }
                )

            structured_blocks.append(
                {
                    "index": len(structured_blocks),
                    "type": btype,
                    "text": block_text,
                    "section": current_sec,
                    "bbox": [round(v, 1) for v in bbox],
                }
            )

        clean_page_text = "\n\n".join(b["text"] for b in structured_blocks)
        if pdf_page >= 3 and len(clean_page_text.strip()) < 60 and len(page.get_images()) > 0:
            ocr_pages.append(pdf_page)

        pages_data.append(
            {
                "pdf_page": pdf_page,
                "book_page": book_page,
                "chapter_id": ch_id,
                "chapter_number": ch_num,
                "chapter_title": ch_title,
                "section": sec_by_page[pdf_page],
                "text": clean_page_text,
                "blocks": structured_blocks,
                "char_count": len(clean_page_text),
            }
        )

    manifest = {
        "book": BOOK_METADATA,
        "stats": {
            "total_pdf_pages": len(doc),
            "total_chapters": sum(1 for c in chapters if c["number"] is not None),
            "total_sections": len(sections),
            "total_figures": len(all_figures),
            "total_figure_images": sum(1 for f in all_figures if f.get("image_filename")),
            "total_tables": len(all_tables),
            "total_references": len(all_references),
            "ocr_needed_pages": ocr_pages,
        },
        "chapters": chapters,
        "figures": all_figures,
        "tables": all_tables,
    }

    (PROCESSED_DIR / "book_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (PROCESSED_DIR / "pages.json").write_text(
        json.dumps(pages_data, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (PROCESSED_DIR / "references.json").write_text(
        json.dumps(all_references, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    return {"manifest": manifest, "pages": pages_data}
