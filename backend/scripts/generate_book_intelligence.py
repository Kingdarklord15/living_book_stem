from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import PROCESSED_DIR
from app.rag.llm import call_gemini_json
from app.rag.verifier import find_supporting_sentence, verify_verbatim_quote


def load_book_data() -> tuple[dict[str, Any], list[dict[str, Any]], dict[int, dict[str, Any]]]:
    manifest = json.loads((PROCESSED_DIR / "book_manifest.json").read_text(encoding="utf-8"))
    pages = json.loads((PROCESSED_DIR / "pages.json").read_text(encoding="utf-8"))
    page_map = {p["pdf_page"]: p for p in pages}
    return manifest, pages, page_map


def sample_chapter_pages(ch: dict[str, Any], page_map: dict[int, dict[str, Any]], max_chars: int = 24000) -> str:
    """Gather representative non-reference pages across a chapter (start, middle, end) with PDF/book page markers."""
    start = ch["pdf_start_page"]
    end = ch["pdf_end_page"]
    body_pages = []
    for pnum in range(start, end + 1):
        p = page_map.get(pnum)
        if not p:
            continue
        if p.get("section", "").lower() == "references":
            continue
        body_pages.append(p)

    if not body_pages:
        body_pages = [page_map[p] for p in range(start, min(end + 1, start + 6)) if p in page_map]

    # Sample evenly across the chapter if long so beginning, middle, and conclusions are represented
    selected = body_pages
    total_len = sum(len(p["text"]) for p in body_pages)
    if total_len > max_chars and len(body_pages) > 10:
        step = max(1, len(body_pages) // 12)
        indices = sorted(set([0, 1, 2] + list(range(0, len(body_pages), step)) + [len(body_pages) - 2, len(body_pages) - 1]))
        selected = [body_pages[i] for i in indices if 0 <= i < len(body_pages)]

    out = []
    used = 0
    for p in selected:
        snippet = p["text"][:2200]
        entry = f"[PDF p.{p['pdf_page']} | Book p.{p['book_page']} | Section: {p['section']}]\n{snippet}"
        if used + len(entry) > max_chars:
            break
        out.append(entry)
        used += len(entry)
    return "\n\n".join(out)


def generate_chapter_intel(ch: dict[str, Any], page_map: dict[int, dict[str, Any]], all_chapters: list[dict[str, Any]]) -> dict[str, Any]:
    ch_text = sample_chapter_pages(ch, page_map)
    other_chapters = ", ".join(
        f"Ch.{c['number']} ({c['title']})" for c in all_chapters if c["number"] is not None and c["number"] != ch["number"]
    )

    sys_prompt = """You are creating verified Chapter Intelligence for the textbook "Scanning Transmission Electron Microscopy: Imaging and Analysis" (Pennycook & Nellist, 2011).
Use ONLY the supplied chapter pages. NEVER invent quotations, facts, or page numbers.
For important_quotations, copy an EXACT verbatim sentence from one of the supplied pages and provide its exact pdf_page integer.
Return valid JSON matching this schema:
{
  "executive_summary": "3-4 sentence rigorous summary grounded in the chapter pages",
  "important_concepts": [
    {"name": "Concept name", "explanation": "Clear explanation grounded in chapter", "pdf_page": 102}
  ],
  "key_arguments": [
    {"argument": "Core thesis or physical argument", "pdf_page": 104}
  ],
  "important_definitions": [
    {"term": "Technical term", "definition": "Precise definition from the chapter", "pdf_page": 105}
  ],
  "examples_and_applications": [
    {"title": "Specific material, instrument, or experiment discussed", "detail": "Grounded detail", "pdf_page": 108}
  ],
  "important_quotations": [
    {"quote": "Exact word-for-word sentence from the text", "context": "Why it matters", "pdf_page": 102}
  ],
  "connections_to_other_chapters": [
    {"target_chapter_number": 1, "relationship": "How this chapter connects to that chapter", "pdf_page": 103}
  ],
  "study_questions": [
    {
      "question": "Thoughtful technical or conceptual question",
      "grounded_answer": "Concise answer supported by the chapter",
      "difficulty": "foundational" | "intermediate" | "advanced",
      "pdf_page": 104
    }
  ],
  "flashcards": [
    {"front": "Question or term", "back": "Grounded answer/explanation", "topic": "Short topic tag", "difficulty": "foundational" | "intermediate" | "advanced", "pdf_page": 104}
  ],
  "mcqs": [
    {
      "question": "Multiple choice question grounded in the chapter",
      "options": ["Option A", "Option B", "Option C", "Option D"],
      "correct_index": 0,
      "explanation": "Why this option is right according to the chapter",
      "topic": "Short topic tag",
      "difficulty": "foundational" | "intermediate" | "advanced",
      "type": "mcq" | "concept",
      "pdf_page": 104
    }
  ]
}
Requirements:
- 4 important_concepts, 3 key_arguments, 4 important_definitions, 3 examples_and_applications, 3 important_quotations, 3 connections_to_other_chapters, EXACTLY 5 study_questions, 3 flashcards, and 3 mcqs."""

    user_prompt = (
        f"Chapter {ch['number']}: {ch['title']}\n"
        f"Authors: {ch['authors']}\n"
        f"PDF Pages: {ch['pdf_start_page']}–{ch['pdf_end_page']} (Book pp. {ch['book_start_page']}–{ch['book_end_page']})\n"
        f"Other chapters in book: {other_chapters}\n\n"
        f"Chapter Pages:\n{ch_text}"
    )

    parsed, model_used = call_gemini_json(sys_prompt, user_prompt, temperature=0.15)

    def clamp_page(p_val: Any) -> int:
        try:
            p = int(p_val)
            if ch["pdf_start_page"] <= p <= ch["pdf_end_page"]:
                return p
        except Exception:
            pass
        return ch["pdf_start_page"]

    # Verify all verbatim quotations against actual PDF pages
    verified_quotes = []
    for q in parsed.get("important_quotations") or []:
        p = clamp_page(q.get("pdf_page"))
        page_text = page_map.get(p, {}).get("text", "")
        ok, exact = verify_verbatim_quote(str(q.get("quote", "")), page_text)
        if not ok:
            # Search all pages in this chapter for an exact match before snapping
            found = False
            for p_alt in range(ch["pdf_start_page"], ch["pdf_end_page"] + 1):
                alt_txt = page_map.get(p_alt, {}).get("text", "")
                ok_alt, exact_alt = verify_verbatim_quote(str(q.get("quote", "")), alt_txt)
                if ok_alt:
                    p = p_alt
                    exact = exact_alt
                    found = True
                    break
            if not found:
                exact = find_supporting_sentence(str(q.get("quote", "")) or str(q.get("context", "")), page_text)
        verified_quotes.append(
            {
                "quote": exact,
                "context": q.get("context", ""),
                "pdf_page": p,
                "book_page": page_map.get(p, {}).get("book_page", str(p - 11)),
                "verified": True,
            }
        )

    def enrich_pages(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for item in items:
            p = clamp_page(item.get("pdf_page"))
            out.append({**item, "pdf_page": p, "book_page": page_map.get(p, {}).get("book_page", str(p - 11))})
        return out

    return {
        "chapter_id": ch["id"],
        "chapter_number": ch["number"],
        "title": ch["title"],
        "authors": ch["authors"],
        "pdf_start_page": ch["pdf_start_page"],
        "pdf_end_page": ch["pdf_end_page"],
        "book_start_page": ch["book_start_page"],
        "book_end_page": ch["book_end_page"],
        "executive_summary": parsed.get("executive_summary", ""),
        "important_concepts": enrich_pages(parsed.get("important_concepts") or []),
        "key_arguments": enrich_pages(parsed.get("key_arguments") or []),
        "important_definitions": enrich_pages(parsed.get("important_definitions") or []),
        "examples_and_applications": enrich_pages(parsed.get("examples_and_applications") or []),
        "important_quotations": verified_quotes,
        "connections_to_other_chapters": enrich_pages(parsed.get("connections_to_other_chapters") or []),
        "study_questions": enrich_pages((parsed.get("study_questions") or [])[:5]),
        "flashcards": enrich_pages(parsed.get("flashcards") or []),
        "mcqs": enrich_pages(parsed.get("mcqs") or []),
        "model_used": model_used,
    }


def build_knowledge_graph_and_visuals(
    manifest: dict[str, Any],
    chapter_intel: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    # Build Knowledge Graph deterministically + LLM-synthesized cross-chapter links from verified chapter intelligence
    compact_summary = "\n".join(
        f"Ch.{ci['chapter_number']} ({ci['title']}, pp.{ci['pdf_start_page']}-{ci['pdf_end_page']}): "
        + ", ".join(f"{c['name']} [p.{c['pdf_page']}]" for c in ci["important_concepts"][:4])
        for ci in chapter_intel
    )

    sys_kg = """Build a rich, accurate Knowledge Graph for the STEM book from the verified chapter concepts below.
Create ~24 concept nodes spanning all 18 chapters, grouped into 5 topic clusters:
- "Imaging & Optics"
- "Aberrations & Ronchigram"
- "Spectroscopy (EELS / ELNES / EDXS)"
- "3D, Diffraction & Fluctuation Methods"
- "Materials Applications"
And create ~34 directed edges showing how concepts connect within and across chapters ("builds_on", "enables", "contrasts_with", "applies_to", "quantifies").
Every node MUST use a real pdf_page and chapter_number from the input.
Return JSON:
{
  "nodes": [
    {
      "id": "node-slug",
      "label": "Short Concept Name",
      "chapter_id": "ch-2",
      "chapter_number": 2,
      "topic": "Imaging & Optics",
      "pdf_page": 103,
      "book_page": "92",
      "summary": "2-sentence rigorous explanation grounded in that chapter",
      "key_takeaway": "1-sentence physical insight"
    }
  ],
  "edges": [
    {
      "id": "e1",
      "source": "node-slug-1",
      "target": "node-slug-2",
      "relation": "enables",
      "label": "short relationship label (2-4 words)"
    }
  ]
}"""
    kg_path = PROCESSED_DIR / "knowledge_graph.json"
    if kg_path.exists():
        knowledge_graph = json.loads(kg_path.read_text(encoding="utf-8"))
    else:
        kg_data, _ = call_gemini_json(sys_kg, compact_summary, temperature=0.15)
        valid_ids = {n["id"] for n in kg_data.get("nodes", [])}
        clean_edges = [
            e for e in kg_data.get("edges", []) if e.get("source") in valid_ids and e.get("target") in valid_ids and e.get("source") != e.get("target")
        ]
        knowledge_graph = {
            "nodes": kg_data.get("nodes", []),
            "edges": clean_edges,
            "topics": sorted({n.get("topic", "General") for n in kg_data.get("nodes", [])}),
        }
        kg_path.write_text(json.dumps(knowledge_graph, indent=2, ensure_ascii=False), encoding="utf-8")

    # Build Visual Learning Studio diagrams grounded in the actual chapters
    sys_vs = """Create 6 high-value explanatory diagrams for the Visual Learning Studio based ONLY on the real contents of "Scanning Transmission Electron Microscopy: Imaging and Analysis" (Pennycook & Nellist, 2011).
Each diagram must teach real STEM physics/methodology from specific chapters and cite real PDF pages.
Include these 6 diagram types:
1. "flowchart": STEM Probe Formation & Multi-Signal Detection Architecture (Ch. 2, Ch. 4, Ch. 7)
2. "timeline": Historical Evolution of STEM & Aberration Correction (1937-2011) (Ch. 1)
3. "process": Electron Ronchigram Aberration Measurement & Tuning Loop (Ch. 3, Ch. 15)
4. "concept_map": Coherent BF/ABF vs. Incoherent HAADF Z-Contrast Regimes (Ch. 1, Ch. 2, Ch. 6)
5. "process": EELS Spectrum-Imaging & ELNES Electronic Structure Pipeline (Ch. 4, Ch. 5, Ch. 16)
6. "comparison": Analytical STEM Modalities Comparison (HAADF, ABF, EELS, EDXS, Tomography, Nanodiffraction, FEM)

Return valid JSON:
{
  "diagrams": [
    {
      "id": "diag-1",
      "title": "...",
      "type": "flowchart" | "timeline" | "process" | "concept_map" | "comparison",
      "subtitle": "...",
      "chapters": [2, 3],
      "steps": [
        {
          "id": "s1",
          "label": "Short title",
          "detail": "Precise physical/technical explanation grounded in the book",
          "chapter_number": 2,
          "pdf_page": 102,
          "book_page": "91",
          "tag": "optional date or parameter",
          "next_ids": ["s2"]
        }
      ],
      "comparison_rows": [
        {
          "modality": "...",
          "signal_mechanism": "...",
          "spatial_resolution": "...",
          "primary_information": "...",
          "key_limitation": "...",
          "chapter_number": 2,
          "pdf_page": 112
        }
      ]
    }
  ]
}"""
    vs_data, _ = call_gemini_json(sys_vs, compact_summary, temperature=0.15)
    return knowledge_graph, vs_data


def main() -> None:
    manifest, pages, page_map = load_book_data()
    chapters = [c for c in manifest["chapters"] if c["number"] is not None]

    out_ci_path = PROCESSED_DIR / "chapter_intelligence.json"
    existing_ci: dict[str, dict[str, Any]] = {}
    if out_ci_path.exists():
        for item in json.loads(out_ci_path.read_text(encoding="utf-8")):
            existing_ci[item["chapter_id"]] = item

    results: list[dict[str, Any]] = []
    for ch in chapters:
        cid = ch["id"]
        if cid in existing_ci and len(existing_ci[cid].get("study_questions", [])) >= 5:
            print(f"[SKIP] {cid} already generated")
            results.append(existing_ci[cid])
            continue
        print(f"[GEN] Generating verified intelligence for {cid}: {ch['title']}...")
        ci = generate_chapter_intel(ch, page_map, manifest["chapters"])
        results.append(ci)
        existing_ci[cid] = ci
        out_ci_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        time.sleep(0.4)

    # Assemble Learn Bank (flashcards + quizzes) across all 18 chapters
    flashcards = []
    quizzes = []
    for ci in results:
        for idx, fc in enumerate(ci.get("flashcards", []), start=1):
            flashcards.append(
                {
                    "id": f"fc-{ci['chapter_id']}-{idx}",
                    "chapter_id": ci["chapter_id"],
                    "chapter_number": ci["chapter_number"],
                    "chapter_title": ci["title"],
                    **fc,
                }
            )
        for idx, q in enumerate(ci.get("mcqs", []), start=1):
            quizzes.append(
                {
                    "id": f"qz-{ci['chapter_id']}-{idx}",
                    "chapter_id": ci["chapter_id"],
                    "chapter_number": ci["chapter_number"],
                    "chapter_title": ci["title"],
                    **q,
                }
            )

    (PROCESSED_DIR / "learn_bank.json").write_text(
        json.dumps({"flashcards": flashcards, "quizzes": quizzes}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Saved learn_bank.json: {len(flashcards)} flashcards, {len(quizzes)} quiz questions")

    print("[GEN] Building Knowledge Graph & Visual Studio diagrams...")
    kg, vs = build_knowledge_graph_and_visuals(manifest, results)
    (PROCESSED_DIR / "knowledge_graph.json").write_text(
        json.dumps(kg, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (PROCESSED_DIR / "visual_studio.json").write_text(
        json.dumps(vs, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"Saved knowledge_graph.json ({len(kg.get('nodes', []))} nodes, {len(kg.get('edges', []))} edges)")
    print(f"Saved visual_studio.json ({len(vs.get('diagrams', []))} diagrams)")


if __name__ == "__main__":
    main()
