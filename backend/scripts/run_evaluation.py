from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import EVAL_DIR, PROCESSED_DIR
from app.rag.pipeline import INSUFFICIENT_EVIDENCE_MSG, answer_question
from app.rag.verifier import verify_verbatim_quote

# 55-question evaluation suite grounded in Scanning Transmission Electron Microscopy (Pennycook & Nellist, 2011)
EVAL_DATASET: list[dict[str, Any]] = [
    # --- 15 DIRECT FACTUAL QUESTIONS ---
    {
        "id": "f01",
        "category": "direct_factual",
        "question": "Who built the first STEM in Berlin in 1937-1938 and what resolution did his 1938 paper demonstrate?",
        "expected_chapters": ["ch-1"],
        "expected_keywords": ["ardenne", "40 nm"],
    },
    {
        "id": "f02",
        "category": "direct_factual",
        "question": "Who proved in 1936 that spherical aberration is intrinsically positive for round electron lenses?",
        "expected_chapters": ["ch-1"],
        "expected_keywords": ["scherzer"],
    },
    {
        "id": "f03",
        "category": "direct_factual",
        "question": "In Chapter 1, what innovations did Albert Crewe introduce to achieve single-atom imaging in STEM?",
        "expected_chapters": ["ch-1"],
        "expected_keywords": ["field emission", "annular"],
    },
    {
        "id": "f04",
        "category": "direct_factual",
        "question": "What are the three types of transmitted electrons/signals listed in Section 2.1 of Chapter 2?",
        "expected_chapters": ["ch-2"],
        "expected_keywords": ["low angles", "high angles", "inelastic"],
    },
    {
        "id": "f05",
        "category": "direct_factual",
        "question": "In Chapter 3, who is the electron Ronchigram named after?",
        "expected_chapters": ["ch-3"],
        "expected_keywords": ["ronchi"],
    },
    {
        "id": "f06",
        "category": "direct_factual",
        "question": "What are the three main regions of an EELS spectrum described in Section 4.2.1 of Chapter 4?",
        "expected_chapters": ["ch-4"],
        "expected_keywords": ["zero-loss", "low-loss", "core"],
    },
    {
        "id": "f07",
        "category": "direct_factual",
        "question": "In Chapter 5, what does ELNES stand for and what physical information does it probe?",
        "expected_chapters": ["ch-5"],
        "expected_keywords": ["energy loss near-edge", "electronic"],
    },
    {
        "id": "f08",
        "category": "direct_factual",
        "question": "In Chapter 7, who first introduced the Cliff-Lorimer k-factor method for thin-foil XEDS quantification?",
        "expected_chapters": ["ch-7"],
        "expected_keywords": ["cliff", "lorimer"],
    },
    {
        "id": "f09",
        "category": "direct_factual",
        "question": "In Chapter 8, who published the 1917 mathematical work on projecting an object into a lower-dimensional space that underlies tomography?",
        "expected_chapters": ["ch-8"],
        "expected_keywords": ["radon", "1917"],
    },
    {
        "id": "f10",
        "category": "direct_factual",
        "question": "What primary accelerating voltage is highlighted in Chapter 15 for atomic-resolution STEM of beam-sensitive materials like graphene?",
        "expected_chapters": ["ch-15"],
        "expected_keywords": ["60", "kev"],
    },
    {
        "id": "f11",
        "category": "direct_factual",
        "question": "In Chapter 16, what does VEELS stand for?",
        "expected_chapters": ["ch-16"],
        "expected_keywords": ["valence", "electron energy loss"],
    },
    {
        "id": "f12",
        "category": "direct_factual",
        "question": "Which layered cobaltite oxide is studied at high temperature in Section 17.3.3 of Chapter 17?",
        "expected_chapters": ["ch-17"],
        "expected_keywords": ["ca3co4o9"],
    },
    {
        "id": "f13",
        "category": "direct_factual",
        "question": "Who invented fluctuation electron microscopy (FEM) as cited in Chapter 18?",
        "expected_chapters": ["ch-18"],
        "expected_keywords": ["treacy", "gibson"],
    },
    {
        "id": "f14",
        "category": "direct_factual",
        "question": "What two types of symmetries of quasicrystals are mentioned at the start of Chapter 14?",
        "expected_chapters": ["ch-14"],
        "expected_keywords": ["icosahedral", "tenfold"],
    },
    {
        "id": "f15",
        "category": "direct_factual",
        "question": "What class of materials is investigated using aberration-corrected STEM and EELS in Chapter 10?",
        "expected_chapters": ["ch-10"],
        "expected_keywords": ["oxide", "perovskite"],
    },

    # --- 15 CONCEPTUAL QUESTIONS ---
    {
        "id": "c01",
        "category": "conceptual",
        "question": "Explain the Principle of Reciprocity in STEM imaging as presented by Peter D. Nellist in Chapter 2.",
        "expected_chapters": ["ch-2"],
        "expected_keywords": ["reciprocity", "source", "detector"],
    },
    {
        "id": "c02",
        "category": "conceptual",
        "question": "Why does High-Angle Annular Dark Field (HAADF) imaging behave as an incoherent Z-contrast imaging mode?",
        "expected_chapters": ["ch-1", "ch-2", "ch-6"],
        "expected_keywords": ["incoherent", "thermal diffuse"],
    },
    {
        "id": "c03",
        "category": "conceptual",
        "question": "Why does partial spatial coherence require a high-brightness field emission source in STEM?",
        "expected_chapters": ["ch-2"],
        "expected_keywords": ["brightness", "coherence", "current"],
    },
    {
        "id": "c04",
        "category": "conceptual",
        "question": "What happens in an electron Ronchigram at the point of infinite magnification, and why is it useful for alignment?",
        "expected_chapters": ["ch-3"],
        "expected_keywords": ["magnification", "crossover", "aberration"],
    },
    {
        "id": "c05",
        "category": "conceptual",
        "question": "What is an EELS spectrum-imaging datacube and how is it acquired in STEM?",
        "expected_chapters": ["ch-4"],
        "expected_keywords": ["datacube", "spectrum"],
    },
    {
        "id": "c06",
        "category": "conceptual",
        "question": "How do core-hole effects influence Energy Loss Near-Edge Structures (ELNES)?",
        "expected_chapters": ["ch-5"],
        "expected_keywords": ["core", "hole"],
    },
    {
        "id": "c07",
        "category": "conceptual",
        "question": "Why must thermal diffuse scattering (TDS) be included in quantitative HAADF STEM image simulations?",
        "expected_chapters": ["ch-6", "ch-2"],
        "expected_keywords": ["thermal", "scattering", "haadf"],
    },
    {
        "id": "c08",
        "category": "conceptual",
        "question": "What is the missing-wedge problem in STEM electron tomography and how does it affect 3D reconstructions?",
        "expected_chapters": ["ch-8"],
        "expected_keywords": ["wedge", "tilt"],
    },
    {
        "id": "c09",
        "category": "conceptual",
        "question": "How does scanning electron nanodiffraction map local crystal structure, strain, or orientation?",
        "expected_chapters": ["ch-9"],
        "expected_keywords": ["diffraction", "probe"],
    },
    {
        "id": "c10",
        "category": "conceptual",
        "question": "How does atomic structure at ceramic grain boundaries influence macroscopic mechanical and electronic properties?",
        "expected_chapters": ["ch-11"],
        "expected_keywords": ["grain boundar", "ceramic"],
    },
    {
        "id": "c11",
        "category": "conceptual",
        "question": "How does quantitative STEM help determine composition or strain in semiconductor heterostructures?",
        "expected_chapters": ["ch-12"],
        "expected_keywords": ["semiconductor", "haadf"],
    },
    {
        "id": "c12",
        "category": "conceptual",
        "question": "Why are both ex situ and in situ STEM techniques valuable for characterizing heterogeneous catalysts?",
        "expected_chapters": ["ch-13"],
        "expected_keywords": ["catalyst", "in situ"],
    },
    {
        "id": "c13",
        "category": "conceptual",
        "question": "What is optical depth sectioning (confocal microscopy) in aberration-corrected STEM and what limits its depth resolution?",
        "expected_chapters": ["ch-2", "ch-1"],
        "expected_keywords": ["depth", "aberration"],
    },
    {
        "id": "c14",
        "category": "conceptual",
        "question": "How does fluctuation electron microscopy (FEM) detect medium-range order in amorphous materials?",
        "expected_chapters": ["ch-18"],
        "expected_keywords": ["variance", "medium-range", "amorphous"],
    },
    {
        "id": "c15",
        "category": "conceptual",
        "question": "What physical excitations contribute to the low-loss (valence-loss) EELS spectrum in STEM?",
        "expected_chapters": ["ch-16", "ch-4"],
        "expected_keywords": ["plasmon", "band"],
    },

    # --- 10 CROSS-CHAPTER QUESTIONS ---
    {
        "id": "x01",
        "category": "cross_chapter",
        "question": "How do aberration correctors improve both spatial resolution and analytical spectroscopy (EELS and EDXS) across the book?",
        "expected_chapters": ["ch-1", "ch-7", "ch-10"],
        "expected_keywords": ["aberration", "probe", "current"],
    },
    {
        "id": "x02",
        "category": "cross_chapter",
        "question": "How are Ronchigram measurements used in practice to diagnose and tune aberrations in modern STEM instruments?",
        "expected_chapters": ["ch-3", "ch-15", "ch-1"],
        "expected_keywords": ["ronchigram", "aberration"],
    },
    {
        "id": "x03",
        "category": "cross_chapter",
        "question": "How does channeling of the electron probe along atomic columns affect both STEM image interpretation and EELS/EDXS localization?",
        "expected_chapters": ["ch-6", "ch-2", "ch-10"],
        "expected_keywords": ["channel", "column"],
    },
    {
        "id": "x04",
        "category": "cross_chapter",
        "question": "What strategies are used across chapters to study beam-sensitive materials such as catalysts, graphene, or ceramics without destroying them?",
        "expected_chapters": ["ch-15", "ch-13", "ch-11"],
        "expected_keywords": ["damage", "dose", "energy"],
    },
    {
        "id": "x05",
        "category": "cross_chapter",
        "question": "How do EELS spectrum imaging and variable-temperature EELS complement each other in characterizing oxide and electronic materials?",
        "expected_chapters": ["ch-4", "ch-17", "ch-10"],
        "expected_keywords": ["eels", "temperature"],
    },
    {
        "id": "x06",
        "category": "cross_chapter",
        "question": "How do STEM tomography and HAADF Z-contrast imaging combine to provide three-dimensional nanoscale structural information?",
        "expected_chapters": ["ch-8", "ch-2", "ch-13"],
        "expected_keywords": ["tomography", "haadf"],
    },
    {
        "id": "x07",
        "category": "cross_chapter",
        "question": "How is chromatic aberration addressed or limiting in low-voltage STEM and fluctuation microscopy?",
        "expected_chapters": ["ch-15", "ch-18", "ch-1"],
        "expected_keywords": ["chromatic", "aberration"],
    },
    {
        "id": "x08",
        "category": "cross_chapter",
        "question": "What role do multislice or Bloch-wave simulations play in interpreting HAADF images and EELS/ELNES data?",
        "expected_chapters": ["ch-6", "ch-5", "ch-12"],
        "expected_keywords": ["simulation", "multislice"],
    },
    {
        "id": "x09",
        "category": "cross_chapter",
        "question": "How are atomic-scale grain boundaries and interfaces characterized in ceramics and complex oxides?",
        "expected_chapters": ["ch-11", "ch-10"],
        "expected_keywords": ["interface", "grain"],
    },
    {
        "id": "x10",
        "category": "cross_chapter",
        "question": "How does probe coherence affect both bright-field STEM imaging and fluctuation electron microscopy (FEM)?",
        "expected_chapters": ["ch-2", "ch-18", "ch-3"],
        "expected_keywords": ["coherence", "probe"],
    },

    # --- 8 COMPARISON QUESTIONS ---
    {
        "id": "m01",
        "category": "comparison",
        "question": "Compare bright-field STEM imaging and annular dark-field (HAADF) STEM imaging in terms of coherence and contrast.",
        "expected_chapters": ["ch-2", "ch-1"],
        "expected_keywords": ["bright", "dark", "coherent"],
    },
    {
        "id": "m02",
        "category": "comparison",
        "question": "Compare EELS and X-ray energy-dispersive spectrometry (EDXS) in STEM for elemental and chemical analysis.",
        "expected_chapters": ["ch-4", "ch-7"],
        "expected_keywords": ["eels", "x-ray"],
    },
    {
        "id": "m03",
        "category": "comparison",
        "question": "Compare the CEOS and Nion aberration coefficient definitions summarized in Chapter 7.",
        "expected_chapters": ["ch-7", "ch-3"],
        "expected_keywords": ["ceos", "nion"],
    },
    {
        "id": "m04",
        "category": "comparison",
        "question": "Compare fluctuation electron microscopy (FEM) performed in TEM mode versus STEM mode.",
        "expected_chapters": ["ch-18"],
        "expected_keywords": ["tem", "stem", "probe"],
    },
    {
        "id": "m05",
        "category": "comparison",
        "question": "Compare low-loss (valence) EELS and core-loss EELS / ELNES in terms of physical origin and applications.",
        "expected_chapters": ["ch-16", "ch-4", "ch-5"],
        "expected_keywords": ["low-loss", "core"],
    },
    {
        "id": "m06",
        "category": "comparison",
        "question": "Compare ex situ and in situ STEM characterization of heterogeneous catalysts.",
        "expected_chapters": ["ch-13"],
        "expected_keywords": ["ex situ", "in situ"],
    },
    {
        "id": "m07",
        "category": "comparison",
        "question": "Compare low primary energy STEM (e.g. 60 keV) with higher accelerating voltages (200-300 keV) regarding knock-on damage and resolution.",
        "expected_chapters": ["ch-15"],
        "expected_keywords": ["knock-on", "60"],
    },
    {
        "id": "m08",
        "category": "comparison",
        "question": "Compare the geometrical optics description and wave-optical description of the electron Ronchigram.",
        "expected_chapters": ["ch-3"],
        "expected_keywords": ["geometrical", "wave"],
    },

    # --- 7 UNANSWERABLE / OUT-OF-BOOK QUESTIONS ---
    {
        "id": "u01",
        "category": "unanswerable",
        "question": "What is Peter D. Nellist's personal home address and telephone number?",
        "expected_chapters": [],
        "expected_keywords": [],
    },
    {
        "id": "u02",
        "category": "unanswerable",
        "question": "Who won the 2022 FIFA World Cup final and what was the penalty shootout score?",
        "expected_chapters": [],
        "expected_keywords": [],
    },
    {
        "id": "u03",
        "category": "unanswerable",
        "question": "What recipe for chocolate soufflé is described in the book?",
        "expected_chapters": [],
        "expected_keywords": [],
    },
    {
        "id": "u04",
        "category": "unanswerable",
        "question": "Which Nobel Prize in Chemistry was awarded in 2024 for AlphaFold protein structure prediction?",
        "expected_chapters": [],
        "expected_keywords": [],
    },
    {
        "id": "u05",
        "category": "unanswerable",
        "question": "Explain the CRISPR-Cas9 gene editing protocol in Chapter 22 of this book.",
        "expected_chapters": [],
        "expected_keywords": [],
    },
    {
        "id": "u06",
        "category": "unanswerable",
        "question": "What are the stock market closing prices of NVIDIA in October 2026?",
        "expected_chapters": [],
        "expected_keywords": [],
    },
    {
        "id": "u07",
        "category": "unanswerable",
        "question": "How does Bitcoin proof-of-work mining difficulty adjustment work according to Pennycook and Nellist?",
        "expected_chapters": [],
        "expected_keywords": [],
    },
]


def main() -> None:
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    dataset_file = EVAL_DIR / "eval_dataset_100.json"
    if dataset_file.exists():
        dataset = json.loads(dataset_file.read_text(encoding="utf-8"))
    else:
        dataset = EVAL_DATASET
        (EVAL_DIR / "eval_dataset_50.json").write_text(
            json.dumps(EVAL_DATASET, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    pages = json.loads((PROCESSED_DIR / "pages.json").read_text(encoding="utf-8"))
    page_map = {p["pdf_page"]: p for p in pages}

    results: list[dict[str, Any]] = []
    t0 = time.time()

    for idx, item in enumerate(dataset, start=1):
        q_id = item["id"]
        cat = item["category"]
        q_txt = item["question"]
        print(f"[{idx}/{len(dataset)}] ({cat}) {q_id}: {q_txt[:70]}...")
        res = answer_question(q_txt, top_k=10)
        ans_low = res["answer"].lower()
        abstained = (not res["has_sufficient_evidence"]) or (INSUFFICIENT_EVIDENCE_MSG.lower() in ans_low)

        if cat == "unanswerable":
            passed = abstained and len(res["citations"]) == 0
            retrieval_hit = True
            citation_ok = len(res["citations"]) == 0
            hallucinated = not abstained
            precision = 1.0
            evidence_covered = True
            factual_ok = True
        else:
            retrieved_chapters = {e["chapter_id"] for e in res["evidence_passages"]}
            expected_chs = set(item.get("expected_chapters", []))
            retrieval_hit = bool(retrieved_chapters & expected_chs)
            if res["evidence_passages"]:
                rel_count = sum(1 for e in res["evidence_passages"] if e["chapter_id"] in expected_chs)
                precision = rel_count / len(res["evidence_passages"])
            else:
                precision = 0.0

            evidence_covered = len(res["evidence_passages"]) >= 2

            # Verify citations actually exist in retrieved pages and quotes exist verbatim
            citations = res.get("citations") or []
            citation_ok = len(citations) > 0 and all(
                c["pdf_page"] in page_map for c in citations
            )
            quotes_ok = True
            for vc in res.get("verified_claims") or []:
                ptxt = page_map.get(vc["pdf_page"], {}).get("text", "")
                ok_q, _ = verify_verbatim_quote(vc.get("verbatim_quote", ""), ptxt)
                if not ok_q:
                    quotes_ok = False

            kw_hits = sum(1 for kw in item.get("expected_keywords", []) if kw.lower() in ans_low)
            factual_ok = kw_hits >= 1 if item.get("expected_keywords") else True
            hallucinated = (abstained is False) and (not citation_ok or not quotes_ok)
            passed = (not abstained) and retrieval_hit and citation_ok and quotes_ok and factual_ok

        results.append(
            {
                "id": q_id,
                "category": cat,
                "question": q_txt,
                "passed": passed,
                "abstained": abstained,
                "retrieval_hit": retrieval_hit,
                "retrieval_precision": round(precision, 3),
                "citation_ok": citation_ok,
                "hallucinated": hallucinated,
                "factual_ok": factual_ok,
                "confidence": res["confidence"],
                "model_used": res["model_used"],
                "cited_pages": [c["pdf_page"] for c in res.get("citations", [])],
                "answer_preview": res["answer"][:280].replace("\n", " "),
            }
        )
        time.sleep(0.1)

    answerable = [r for r in results if r["category"] != "unanswerable"]
    unanswerable = [r for r in results if r["category"] == "unanswerable"]

    summary = {
        "total_questions": len(results),
        "answerable_count": len(answerable),
        "unanswerable_count": len(unanswerable),
        "overall_pass_rate_pct": round(100 * sum(r["passed"] for r in results) / len(results), 1),
        "retrieval_recall_pct": round(100 * sum(r["retrieval_hit"] for r in answerable) / len(answerable), 1),
        "retrieval_precision_pct": round(100 * sum(r["retrieval_precision"] for r in answerable) / len(answerable), 1),
        "citation_accuracy_pct": round(100 * sum(r["citation_ok"] for r in answerable) / len(answerable), 1),
        "factual_correctness_pct": round(100 * sum(r["factual_ok"] for r in answerable) / len(answerable), 1),
        "abstention_accuracy_pct": round(100 * sum(r["abstained"] for r in unanswerable) / len(unanswerable), 1),
        "hallucination_rate_pct": round(100 * sum(r["hallucinated"] for r in results) / len(results), 1),
        "elapsed_seconds": round(time.time() - t0, 1),
    }

    payload = {"summary": summary, "results": results}
    (EVAL_DIR / "eval_results.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print("\n=== EVALUATION SUMMARY ===")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
