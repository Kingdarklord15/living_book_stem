from __future__ import annotations

import json
import pickle
import re
import threading
from typing import Any

import chromadb
from sentence_transformers import CrossEncoder, SentenceTransformer

from ..config import (
    CHROMA_PATH,
    EMBEDDING_MODEL,
    INDEX_DIR,
    PROCESSED_DIR,
    RERANKER_MODEL,
    TOP_K_BM25,
    TOP_K_DENSE,
    TOP_K_RERANK,
)
from ..ingestion.indexer import COLLECTION_NAME, tokenize_for_bm25


STEM_SYNONYM_MAP: dict[str, list[str]] = {
    "haadf": [
        "high-angle annular dark-field",
        "thermal diffuse scattering",
        "TDS",
        "incoherent imaging",
        "Rutherford scattering",
        "Z-contrast",
        "atomic number",
    ],
    "high-angle annular dark-field": [
        "HAADF",
        "thermal diffuse scattering",
        "TDS",
        "incoherent",
        "Rutherford",
        "Z-contrast",
    ],
    "z-contrast": [
        "HAADF",
        "atomic number dependence",
        "Rutherford scattering",
        "thermal diffuse scattering",
        "incoherent",
        "Pennycook",
    ],
    "adf": [
        "annular dark field",
        "annular dark-field",
        "detector inner radius",
        "high angles",
        "TDS",
    ],
    "abf": [
        "annular bright field",
        "annular bright-field",
        "light elements",
        "hydrogen",
        "lithium",
        "oxygen columns",
    ],
    "bright field": [
        "bright-field",
        "BF",
        "phase contrast",
        "coherent imaging",
        "reciprocity",
        "axial detector",
    ],
    "diffraction contrast": [
        "coherent Bragg scattering",
        "thickness fringes",
        "strain contrast",
        "suppress",
        "HAADF",
        "TDS",
    ],
    "reciprocity": [
        "principle of reciprocity",
        "Cowley",
        "Moodie",
        "Zeitler",
        "Thomson",
        "time-reversal",
        "STEM CTEM equivalence",
        "Helmholtz reciprocity",
    ],
    "ronchigram": [
        "electron Ronchigram",
        "shadow image",
        "infinite magnification",
        "sweet spot",
        "comatic circle",
        "Vasco Ronchi",
        "aberration measurement",
    ],
    "scherzer": [
        "Scherzer defocus",
        "Scherzer resolution",
        "round lens theorem",
        "spherical aberration intrinsically positive",
        "optimum defocus",
    ],
    "aberration": [
        "spherical aberration",
        "chromatic aberration",
        "Cs",
        "Cc",
        "C3,0",
        "C5,0",
        "astigmatism",
        "coma",
        "Nion",
        "CEOS",
        "hexapole",
        "quadrupole-octupole",
    ],
    "astigmatism": [
        "astigmatism",
        "stigmator",
        "twofold astigmatism",
        "threefold astigmatism",
        "A1",
        "A2",
        "A3",
        "C1,2",
        "C2,3",
        "parasitic aberration",
        "Ronchigram",
        "Hessian matrix",
        "condenser lens",
        "probe distortion",
    ],
    "condenser": [
        "condenser lens",
        "condenser aperture",
        "illumination optics",
        "probe-forming lens",
        "probe formation",
        "demagnification",
        "astigmatism",
    ],
    "eels": [
        "electron energy-loss spectroscopy",
        "spectrum imaging",
        "zero-loss peak",
        "ZLP",
        "plasmon",
        "core-loss",
        "low-loss",
        "Jeanguillaume",
        "Colliex",
    ],
    "elnes": [
        "energy loss near-edge structure",
        "projected local density of states",
        "pDOS",
        "dipole selection rules",
        "white lines",
        "coordination",
        "valence",
    ],
    "edx": [
        "energy-dispersive X-ray",
        "XEDS",
        "Cliff-Lorimer",
        "k-factor",
        "characteristic X-rays",
    ],
    "xeds": [
        "X-ray energy-dispersive spectrometry",
        "Cliff-Lorimer",
        "k-factor",
        "thin-foil criterion",
        "fluorescence correction",
    ],
    "channeling": [
        "Bloch wave",
        "axial channeling",
        "column channeling",
        "focusing effect",
        "dynamical diffraction",
        "depth dependent probe",
    ],
    "tomography": [
        "STEM tomography",
        "Radon transform",
        "tilt series",
        "missing wedge",
        "backprojection",
        "SIRT",
        "monotonicity",
    ],
    "fluctuation microscopy": [
        "medium-range order",
        "MRO",
        "speckle variance",
        "normalized variance V(k, Q)",
        "Treacy",
        "Gibson",
        "amorphous",
    ],
    "quasicrystal": [
        "aperiodic crystals",
        "Penrose tiling",
        "decagonal",
        "icosahedral",
        "cluster model",
        "Al-Cu-Co",
    ],
    "ptychography": [
        "scanning electron nanodiffraction",
        "Wigner distribution deconvolution",
        "phase retrieval",
        "diffraction imaging",
    ],
    "low voltage": [
        "low primary energies",
        "low accelerating voltage",
        "knock-on damage threshold",
        "displacement threshold",
        "graphene",
        "carbon",
    ],
    "graphene": [
        "low primary energy",
        "knock-on damage",
        "displacement threshold",
        "low voltage STEM",
        "single atom",
    ],
    "catalyst": [
        "heterogeneous catalysts",
        "single metal atoms",
        "sub-nanometer clusters",
        "dispersion",
        "Pt",
        "Au",
        "in situ STEM",
    ],
    "complex oxide": [
        "perovskite",
        "SrTiO3",
        "LaAlO3",
        "polar catastrophe",
        "2D electron gas",
        "oxygen vacancy",
        "manganite",
    ],
    "multislice": [
        "multislice method",
        "Cowley-Moodie",
        "Kirkland",
        "Earl Kirkland",
        "frozen phonon approximation",
        "Loane",
        "image simulation",
    ],
    "cliff-lorimer": [
        "Cliff-Lorimer k-factor",
        "XEDS quantification",
        "concentration ratio",
        "thin specimen approximation",
    ],
}


# British/American spelling and hyphenation variants that occur in the book's 18 chapters written
# by different author groups (e.g. "channelling" in Ch. 2 vs "channeling" in Ch. 6).
SPELLING_VARIANTS: list[tuple[str, str]] = [
    ("channelling", "channeling"), ("modelling", "modeling"), ("focussed", "focused"), ("focussing", "focusing"),
    ("analyse", "analyze"), ("analysed", "analyzed"), ("aluminium", "aluminum"), ("colour", "color"),
    ("centre", "center"), ("defocussed", "defocused"), ("behaviour", "behavior"), ("polarisation", "polarization"),
    ("ionisation", "ionization"), ("optimisation", "optimization"), ("normalised", "normalized"),
    ("dark-field", "dark field"), ("bright-field", "bright field"), ("energy-loss", "energy loss"),
    ("near-edge", "near edge"), ("z-contrast", "z contrast"), ("x-ray", "x ray"),
]

_FIG_REF_RE = re.compile(r"\bfig(?:ure|\.|s\.?)?\s*(\d{1,2})\s*[-–.]\s*(\d{1,2})\b", re.IGNORECASE)
_ACRO_DEF_RE = re.compile(r"((?:[A-Za-z][A-Za-z\-]+[ \-]){1,6}[A-Za-z][A-Za-z\-]+)\s*\(\s*([A-Z][A-Za-z0-9]{1,7})\s*\)")


def mine_acronyms(pages: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Acronym -> long forms, mined from definitions in the book itself ("thermal diffuse
    scattering (TDS)"), keeping only pairs whose initials match the acronym's capitals."""
    found: dict[str, dict[str, int]] = {}
    for p in pages:
        if (p.get("section") or "").lower() == "references":
            continue
        for m in _ACRO_DEF_RE.finditer(p["text"].replace("\n", " ")):
            long, ac = m.group(1), m.group(2)
            caps = [ch for ch in ac if ch.isupper()]
            words = re.split(r"[ \-]+", long)
            cand = words[-len(caps):] if len(caps) <= len(words) else words
            if "".join(w[0].upper() for w in cand) == "".join(caps):
                key = ac[:-1] if ac.endswith("s") and ac[:-1].isupper() else ac
                lf = " ".join(cand).lower()
                found.setdefault(key, {})
                found[key][lf] = found[key].get(lf, 0) + 1
    return {ac: [lf for lf, _ in sorted(v.items(), key=lambda x: -x[1])[:2]] for ac, v in found.items()}


def parse_figure_refs(text: str) -> list[str]:
    """'Figure 7-24', 'fig. 7.24', 'Fig 7–24' -> ['Figure 7-24']"""
    return list(dict.fromkeys(f"Figure {int(a)}-{int(b)}" for a, b in _FIG_REF_RE.findall(text)))


class BookRetriever:
    def __init__(self) -> None:
        self.chunks: list[dict[str, Any]] = json.loads(
            (PROCESSED_DIR / "chunks.json").read_text(encoding="utf-8")
        )
        self.chunk_map: dict[str, dict[str, Any]] = {c["chunk_id"]: c for c in self.chunks}
        self.pages: list[dict[str, Any]] = json.loads(
            (PROCESSED_DIR / "pages.json").read_text(encoding="utf-8")
        )
        self.page_map: dict[int, dict[str, Any]] = {p["pdf_page"]: p for p in self.pages}
        self.manifest: dict[str, Any] = json.loads(
            (PROCESSED_DIR / "book_manifest.json").read_text(encoding="utf-8")
        )

        with open(INDEX_DIR / "bm25_index.pkl", "rb") as f:
            bm25_payload = pickle.load(f)
        self.bm25 = bm25_payload["bm25"]
        self.bm25_chunk_ids: list[str] = bm25_payload["chunk_ids"]

        self.embedder = SentenceTransformer(EMBEDDING_MODEL)
        self.reranker = CrossEncoder(RERANKER_MODEL)
        self.chroma = chromadb.PersistentClient(path=str(CHROMA_PATH))
        self.collection = self.chroma.get_collection(COLLECTION_NAME)
        self.acronyms: dict[str, list[str]] = mine_acronyms(self.pages)
        self.long_to_acronym: dict[str, str] = {lf: ac for ac, lfs in self.acronyms.items() for lf in lfs}
        self.figure_map: dict[str, dict[str, Any]] = {f["figure_id"]: f for f in self.manifest.get("figures", [])}
        self.label_to_pdf: dict[str, int] = {}
        for p in self.pages:
            self.label_to_pdf.setdefault(str(p["book_page"]), p["pdf_page"])

    def embed(self, texts: list[str]) -> Any:
        """Normalised MiniLM embeddings (used by the post-generation verifier)."""
        return self.embedder.encode(texts, normalize_embeddings=True, show_progress_bar=False)

    def expand_terms(self, query: str) -> list[str]:
        """Terminology expansions grounded in the book: acronym <-> long form (mined from the
        book's own definitions) and British/American spelling variants."""
        q_low = query.lower()
        extra: list[str] = []
        for tok in re.findall(r"\b[A-Z][A-Za-z0-9]{1,7}\b", query):
            key = tok[:-1] if tok.endswith("s") and tok[:-1].isupper() else tok
            if key in self.acronyms and sum(ch.isupper() for ch in key) >= 2:
                extra.extend(self.acronyms[key][:1])
        for lf, ac in self.long_to_acronym.items():
            if len(lf) > 8 and lf in q_low.replace("-", " "):
                extra.append(ac)
        for a, b in SPELLING_VARIANTS:
            if a in q_low and b not in q_low:
                extra.append(b)
            elif b in q_low and a not in q_low:
                extra.append(a)
        return list(dict.fromkeys(e for e in extra if e.lower() not in q_low))

    def figure_evidence(self, figure_ids: list[str], query: str, limit_per_figure: int = 3) -> list[dict[str, Any]]:
        """Evidence for explicitly referenced figures: the chunk carrying the figure caption plus
        the passages in the same chapter that discuss the figure, ranked by the cross-encoder."""
        out: list[dict[str, Any]] = []
        for fid in figure_ids:
            fig = self.figure_map.get(fid)
            if not fig:
                continue
            dash_id = fid.replace("-", "–")
            cap_head = fig["caption"][:60]
            caption_chunks = [c for c in self.chunks if c["pdf_page"] == fig["pdf_page"] and cap_head in c["text"]]
            mention_chunks = [
                c for c in self.chunks
                if c["chapter_id"] == fig["chapter_id"] and not c.get("is_reference")
                and (dash_id in c["text"] or fid in c["text"]) and c not in caption_chunks
            ]
            if mention_chunks:
                scores = self.reranker.predict([(query, c["embed_text"]) for c in mention_chunks], show_progress_bar=False)
                mention_chunks = [c for _, c in sorted(zip(scores, mention_chunks), key=lambda x: -float(x[0]))]
            for role, group in (("caption", caption_chunks[:1]), ("discussion", mention_chunks[: limit_per_figure - 1])):
                for c in group:
                    ce = float(self.reranker.predict([(query, c["embed_text"])], show_progress_bar=False)[0])
                    out.append({
                        **c,
                        "figure_id": fid,
                        "figure_role": role,
                        "figure_caption": fig["caption"],
                        "figure_pdf_page": fig["pdf_page"],
                        "rerank_score": round(ce + 3.0, 4),
                        "cross_encoder_logit": round(max(ce, 2.0) if role == "caption" else ce, 4),
                        "dense_similarity": 0.5,
                        "rrf_score": 0.0,
                        "dense_rank": None,
                        "bm25_rank": None,
                    })
        return out

    def _decompose_query(self, query: str) -> list[str]:
        queries = [query.strip()]
        q_low = query.lower()

        # 1. Comparison query decomposition ("compare X and Y", "difference between X and Y", "X vs Y")
        m_cmp = re.search(
            r"(?:compare|difference between|contrast|versus|vs\.?)\s+(.+?)\s+(?:and|with|vs\.?|versus)\s+(.+?)(?:\?|$|in\s+the\s+book)",
            q_low,
        )
        if m_cmp:
            part_a = m_cmp.group(1).strip(" ,.")
            part_b = m_cmp.group(2).strip(" ,.")
            if len(part_a) >= 2:
                queries.append(part_a)
            if len(part_b) >= 2:
                queries.append(part_b)

        # 2. Multi-clause / why-and-how decomposition ("why does X ... while Y ...?")
        m_multi = re.search(r"why\s+(?:does|is)\s+(.+?)\s+(?:while|and\s+why|and\s+how)\s+(.+?)(?:\?|$)", q_low)
        if m_multi:
            ca = m_multi.group(1).strip(" ,.")
            cb = m_multi.group(2).strip(" ,.")
            if len(ca) >= 3:
                queries.append(ca)
            if len(cb) >= 3:
                queries.append(cb)

        # 3. Domain-specific STEM synonym expansion
        added_synonyms: list[str] = []
        for kw, syns in STEM_SYNONYM_MAP.items():
            if re.search(rf"\b{re.escape(kw)}\b", q_low):
                added_synonyms.extend(syns[:4])

        if added_synonyms:
            dedup_syns = list(dict.fromkeys(added_synonyms))
            expanded_sq = f"{query.strip()} {' '.join(dedup_syns[:8])}"
            queries.append(expanded_sq)

        # 4. Book-grounded terminology expansion (acronyms <-> long forms, spelling variants)
        terms = self.expand_terms(query)
        if terms:
            queries.append(f"{query.strip()} {' '.join(terms[:6])}")

        return list(dict.fromkeys(queries))

    def _detect_chapter_filter(self, query: str, explicit_chapter_id: str | None) -> str | None:
        if explicit_chapter_id:
            return explicit_chapter_id
        # Only hard-filter if user specifically asks "in Chapter N" or "Chapter N"
        m = re.search(r"\bchapter\s+(\d{1,2})\b", query.lower())
        if m and not re.search(r"\bchapters\b|compare|across", query.lower()):
            num = int(m.group(1))
            if 1 <= num <= 18:
                return f"ch-{num}"
        return None

    def retrieve(
        self,
        query: str,
        chapter_id: str | None = None,
        top_k: int = TOP_K_RERANK,
        include_references: bool = False,
        diverse_chapters: bool = False,
    ) -> list[dict[str, Any]]:
        sub_queries = self._decompose_query(query)
        inferred_ch = self._detect_chapter_filter(query, chapter_id)
        wants_refs = include_references or any(
            w in query.lower() for w in ["reference", "citation", "bibliography", "who published", "paper by"]
        )

        rrf_scores: dict[str, float] = {}
        dense_ranks: dict[str, int] = {}
        bm25_ranks: dict[str, int] = {}
        dense_sims: dict[str, float] = {}

        where_filter: dict[str, Any] | None = None
        if inferred_ch:
            where_filter = {"chapter_id": inferred_ch}

        for sq_idx, sq in enumerate(sub_queries):
            weight = 1.0 if sq_idx == 0 else 0.65

            # 1. Dense semantic search via ChromaDB
            q_emb = self.embedder.encode([sq], normalize_embeddings=True, show_progress_bar=False)[0].tolist()
            res = self.collection.query(
                query_embeddings=[q_emb],
                n_results=TOP_K_DENSE,
                where=where_filter,
                include=["distances"],
            )
            ids = (res.get("ids") or [[]])[0]
            dists = (res.get("distances") or [[]])[0]
            for rank, (cid, dist) in enumerate(zip(ids, dists), start=1):
                chunk = self.chunk_map.get(cid)
                if not chunk:
                    continue
                if chunk.get("is_index"):
                    continue
                if chunk.get("is_reference") and not wants_refs:
                    continue
                sim = max(0.0, 1.0 - float(dist))
                dense_sims[cid] = max(dense_sims.get(cid, 0.0), sim)
                if cid not in dense_ranks:
                    dense_ranks[cid] = rank
                rrf_scores[cid] = rrf_scores.get(cid, 0.0) + weight * (0.60 / (60.0 + rank))

            # 2. Sparse lexical search via BM25
            q_tokens = tokenize_for_bm25(sq)
            if q_tokens:
                scores = self.bm25.get_scores(q_tokens)
                top_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
                bm25_rank = 0
                for idx in top_indices:
                    if scores[idx] <= 0:
                        break
                    cid = self.bm25_chunk_ids[idx]
                    chunk = self.chunk_map[cid]
                    if inferred_ch and chunk["chapter_id"] != inferred_ch:
                        continue
                    if chunk.get("is_index"):
                        continue
                    if chunk.get("is_reference") and not wants_refs:
                        continue
                    bm25_rank += 1
                    if cid not in bm25_ranks:
                        bm25_ranks[cid] = bm25_rank
                    rrf_scores[cid] = rrf_scores.get(cid, 0.0) + weight * (0.40 / (60.0 + bm25_rank))
                    if bm25_rank >= TOP_K_BM25:
                        break

        if not rrf_scores:
            return []

        # Take top 48 RRF candidates for neural Cross-Encoder reranking
        candidate_ids = sorted(rrf_scores.keys(), key=lambda c: rrf_scores[c], reverse=True)[:48]

        # Score candidates with Cross-Encoder against original query
        pairs_orig = [(query, self.chunk_map[cid]["embed_text"]) for cid in candidate_ids]
        ce_logits_orig = self.reranker.predict(pairs_orig, show_progress_bar=False)

        # If subqueries exist, score against the best subquery as well to capture multi-concept matches
        best_ce_scores: list[float] = [float(s) for s in ce_logits_orig]
        subquery_best: list[str] = []
        if len(sub_queries) > 1:
            for extra_sq in sub_queries[1:]:
                pairs_sq = [(extra_sq, self.chunk_map[cid]["embed_text"]) for cid in candidate_ids]
                sq_logits = self.reranker.predict(pairs_sq, show_progress_bar=False)
                for i, sql in enumerate(sq_logits):
                    # Soft boost if a candidate strongly matches a subconcept
                    best_ce_scores[i] = max(best_ce_scores[i], float(sql) * 0.92)
                # Only genuine decompositions (comparison parts / clauses), not term expansions
                if not extra_sq.startswith(query.strip()):
                    j = max(range(len(sq_logits)), key=lambda k: float(sq_logits[k]))
                    if float(sq_logits[j]) > 0.0:
                        subquery_best.append(candidate_ids[j])

        scored: list[dict[str, Any]] = []
        max_rrf = max(rrf_scores[cid] for cid in candidate_ids) or 1.0
        for cid, ce_score in zip(candidate_ids, best_ce_scores):
            chunk = self.chunk_map[cid]
            ce_val = float(ce_score)
            norm_rrf = rrf_scores[cid] / max_rrf
            combined = ce_val + 2.2 * norm_rrf + 0.8 * dense_sims.get(cid, 0.0)
            scored.append(
                {
                    **chunk,
                    "rerank_score": round(combined, 4),
                    "cross_encoder_logit": round(ce_val, 4),
                    "rrf_score": round(rrf_scores[cid], 5),
                    "dense_similarity": round(dense_sims.get(cid, 0.0), 4),
                    "dense_rank": dense_ranks.get(cid),
                    "bm25_rank": bm25_ranks.get(cid),
                }
            )

        scored.sort(key=lambda x: x["rerank_score"], reverse=True)

        decomposed_parts = [sq for sq in sub_queries[1:] if not sq.startswith(query.strip())]
        is_multi_chapter = diverse_chapters or bool(decomposed_parts) or bool(
            re.search(r"\b(compare|comparison|contrast|difference|across|both|versus|vs)\b", query.lower())
        )

        effective_top_k = min(top_k + (3 if is_multi_chapter else 0), 14)

        if is_multi_chapter:
            selected: list[dict[str, Any]] = []
            per_ch_count: dict[str, int] = {}
            # Cross-chapter coverage: the best passage for every decomposed sub-question first
            by_id = {it["chunk_id"]: it for it in scored}
            for cid in dict.fromkeys(subquery_best):
                if cid in by_id and len(selected) < effective_top_k:
                    selected.append(by_id[cid])
                    ch = by_id[cid]["chapter_id"]
                    per_ch_count[ch] = per_ch_count.get(ch, 0) + 1
            for item in scored:
                if item in selected:
                    continue
                ch = item["chapter_id"]
                if per_ch_count.get(ch, 0) < 3:
                    selected.append(item)
                    per_ch_count[ch] = per_ch_count.get(ch, 0) + 1
                if len(selected) >= effective_top_k:
                    break
            if len(selected) < effective_top_k:
                selected_ids = {s["chunk_id"] for s in selected}
                for item in scored:
                    if item["chunk_id"] not in selected_ids:
                        selected.append(item)
                    if len(selected) >= effective_top_k:
                        break
            return selected

        return scored[:effective_top_k]


_retriever_lock = threading.Lock()
_retriever_instance: BookRetriever | None = None


def get_retriever() -> BookRetriever:
    global _retriever_instance
    if _retriever_instance is not None:
        return _retriever_instance
    with _retriever_lock:
        if _retriever_instance is None:
            _retriever_instance = BookRetriever()
    return _retriever_instance
