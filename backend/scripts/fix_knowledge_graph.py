"""Evidence-based corrections to data/processed/knowledge_graph.json (audit 2026-11-25).

* Two `builds_on` edges were stored backwards (source/target swapped relative to their labels).
* The "Aberration Correction" node was attributed to Ch. 13 (catalysts), PDF p.552, a page that does
  not discuss correctors; Ch. 1, PDF p.56 reports the corrected sub-ångström result.
Each change is recorded in `audit_note`. Idempotent.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import PROCESSED_DIR  # noqa: E402

REVERSED = {("brightness-conservation", "probe-formation"), ("electron-nanodiffraction", "fluctuation-microscopy")}


def main() -> None:
    path = PROCESSED_DIR / "knowledge_graph.json"
    pages = {p["pdf_page"]: p for p in json.loads((PROCESSED_DIR / "pages.json").read_text(encoding="utf-8"))}
    kg = json.loads(path.read_text(encoding="utf-8"))
    ids = {n["id"] for n in kg["nodes"]}
    changed = 0
    for e in kg["edges"]:
        if (e["source"], e["target"]) in REVERSED:
            e["source"], e["target"] = e["target"], e["source"]
            e["audit_note"] = "Direction reversed: the target concept builds on the source, not vice versa."
            changed += 1
    for n in kg["nodes"]:
        if n["id"] == "aberration-correction" and n["chapter_id"] != "ch-1":
            n.update(
                {
                    "chapter_id": "ch-1",
                    "chapter_number": 1,
                    "pdf_page": 56,
                    "book_page": pages[56]["book_page"],
                    "summary": "Multipole aberration correctors cancel the spherical aberration of the round objective lens; "
                    "Ch. 1 reports sub-ångström resolution on single Au atoms with a corrected STEM at 120 kV (Batson et al. 2002).",
                    "grounding": {"page_supported": True, "method": "manual audit", "original_pdf_page": 552, "reanchored": True},
                    "audit_note": "Re-attributed from Ch. 13 p.552 (no corrector discussion) to Ch. 1 p.56.",
                }
            )
            changed += 1
    missing = [e for e in kg["edges"] if e["source"] not in ids or e["target"] not in ids]
    assert not missing, missing
    path.write_text(json.dumps(kg, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{changed} corrections applied")


if __name__ == "__main__":
    main()
