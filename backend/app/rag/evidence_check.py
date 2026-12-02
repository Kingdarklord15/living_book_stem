"""Post-generation evidence verification for the AI Book Companion.

Everything here is deterministic and checks the model's output against text that was actually
retrieved, plus the ORIGINAL PDF text layer (independent of the processed pages.json):

* exact quotation matching (typography/whitespace-insensitive, otherwise character-exact)
* raw-PDF confirmation of quotes (cached PyMuPDF text of the source file)
* scientific "specifics" (numbers with units, percentages, years, chemical formulas, acronyms,
  Greek symbols in equations) must appear in the cited passage or at least in the evidence
* sentence-level support of the prose (semantic + lexical) to separate book-supported
  statements from general knowledge
* page-reference validation: PDF pages must be among the evidence; printed "Book p." values must
  equal the PDF page label of the PDF page they are paired with
* evidence-based confidence calibration
"""
from __future__ import annotations

import logging
import re
import threading
from typing import Any, Callable, Iterable

from ..config import BOOK_PDF_PATH

logger = logging.getLogger("living_book.evidence")

_TYPO = {
    "ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl",
    "‘": "'", "’": "'", "‚": "'", "“": '"', "”": '"',
    "–": "-", "—": "-", "−": "-", "­": "", " ": " ", " ": " ",
}


def typo_normalize(t: str) -> str:
    for a, b in _TYPO.items():
        t = t.replace(a, b)
    return t


def squash(t: str) -> str:
    """Whitespace-free, typography-normalised, case-folded form used for exact matching."""
    t = typo_normalize(t)
    t = re.sub(r"(?<=[a-z])-\s*\n\s*(?=[a-z])", "", t)  # end-of-line hyphenation (raw PDF)
    return re.sub(r"\s+", "", t).lower()


def squash_loose(t: str) -> str:
    """squash() without hyphens, quotes and control glyphs — used only to CONFIRM a quote that
    already matched the extracted text against the raw PDF layer, whose line-break hyphenation
    ("Z-
contrast" vs "inco-
herent") and unmapped math glyphs differ from the extraction."""
    return re.sub(r"[-'\"\x00-\x1f]", "", squash(t))


# --------------------------------------------------------------------------------------------
# Exact quotes
# --------------------------------------------------------------------------------------------
def locate_exact_quote(quote: str, source: str) -> str | None:
    """Return the matching span of `source` if `quote` occurs in it exactly (ignoring whitespace,
    case and typographic variants such as curly quotes, dashes and ligatures); otherwise None.
    Unlike the previous verifier, a near (fuzzy) match is NOT accepted as verbatim."""
    q = squash(quote).strip("\"'.,; ")
    if len(q) < 15:
        return None
    src_norm = typo_normalize(source)
    if q not in squash(src_norm):
        return None
    pattern = r"\s*".join(re.escape(ch) for ch in q)
    m = re.search(pattern, src_norm, re.IGNORECASE)
    return m.group(0).strip() if m else None


class PdfText:
    """Squashed text of every page of the ORIGINAL PDF, loaded once (thread-safe)."""

    _lock = threading.Lock()
    _pages: dict[int, str] | None = None
    _labels: dict[int, str] | None = None

    @classmethod
    def _load(cls) -> None:
        with cls._lock:
            if cls._pages is not None:
                return
            pages: dict[int, str] = {}
            labels: dict[int, str] = {}
            try:
                import pymupdf

                with pymupdf.open(str(BOOK_PDF_PATH)) as doc:
                    for i in range(len(doc)):
                        pages[i + 1] = squash_loose(doc[i].get_text())
                        labels[i + 1] = doc[i].get_label() or ""
            except Exception as exc:  # missing PDF: degrade gracefully, never crash answering
                logger.warning("Raw PDF text unavailable for quote confirmation: %s", exc)
            cls._pages, cls._labels = pages, labels

    @classmethod
    def available(cls) -> bool:
        cls._load()
        return bool(cls._pages)

    @classmethod
    def contains(cls, pdf_page: int, quote: str) -> bool | None:
        """True/False if the quote is (not) on that PDF page (or running onto the next page);
        None if the PDF is unavailable."""
        cls._load()
        if not cls._pages:
            return None
        q = squash_loose(quote).strip(".,; ")
        if len(q) < 15:
            return False
        here = cls._pages.get(pdf_page, "")
        return q in here or q in here + cls._pages.get(pdf_page + 1, "")

    @classmethod
    def label(cls, pdf_page: int) -> str | None:
        cls._load()
        return (cls._labels or {}).get(pdf_page)


# --------------------------------------------------------------------------------------------
# Scientific specifics
# --------------------------------------------------------------------------------------------
_UNIT_ALIASES = {
    "kev": ["kev", "kv"], "kv": ["kv", "kev"], "mrad": ["mrad", "mr"], "mr": ["mr", "mrad"],
    "°": ["°", "◦", "degrees", "degree", "deg"], "degrees": ["°", "◦", "degrees", "deg"],
    "deg": ["°", "◦", "degrees", "deg"], "å": ["å", "angstrom"], "angstrom": ["å", "angstrom"],
    "%": ["%", "percent"], "percent": ["%", "percent"],
}
_UNITS = r"(?:keV|kV|MeV|eV|meV|mrad|mr|nm|pm|μm|um|mm|Å|angstroms?|K|°|◦|degrees?|%|percent|nA|pA|Hz|kHz|MHz|ms|μs|s)"
_NUM_UNIT_RE = re.compile(rf"(?<![\w.])(\d+(?:[.,]\d+)?)(?:\s*[–-]\s*(\d+(?:[.,]\d+)?))?\s*({_UNITS})(?![A-Za-z])")
_YEAR_RE = re.compile(r"(?<!\d)(1[89]\d{2}|20[0-2]\d)(?!\d)")
_DECIMAL_RE = re.compile(r"(?<![\w.])(\d+\.\d+)(?![\w.])")
_FORMULA_RE = re.compile(r"\b(?=[A-Za-z0-9]*\d)(?:[A-Z][a-z]?\d*(?:\.\d+)?){2,}\b")
_ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,7}s?\b")
_REF_STRIP_RE = re.compile(
    r"\((?:[^()]*?(?:PDF|Book|Ch\.|Chapter)[^()]*?)\)|(?:PDF|Book)\s*p(?:p|age)?\.?\s*[\dxivlc]+(?:\s*[–-]\s*\d+)?"
    r"|\b(?:Ch\.|Chapter|Figure|Fig\.|Eq\.|Equation|Table|Section)\s*\(?\d+(?:[.–-]\d+)*\)?",
    re.IGNORECASE,
)
_ACRONYM_STOP = {"AI", "PDF", "OK", "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII", "USA", "UK", "OR", "AND", "THE", "NOTE"}
_GREEK = "αβγδεζηθικλμνξπρσςτυφχψωΓΔΘΛΞΠΣΦΨΩϕχ"


def _strip_refs(text: str) -> str:
    return _REF_STRIP_RE.sub(" ", text)


def extract_specifics(text: str) -> list[dict[str, Any]]:
    """Checkable scientific specifics in a piece of generated text."""
    text = _strip_refs(text)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(kind: str, display: str, variants: list[str]) -> None:
        key = kind + "|" + display.lower()
        if key not in seen:
            seen.add(key)
            out.append({"kind": kind, "text": display, "variants": list(dict.fromkeys(squash(v) for v in variants))})

    for m in _NUM_UNIT_RE.finditer(text):
        a, b, unit = m.group(1), m.group(2), m.group(3)
        u = unit.lower().rstrip("s") if unit.lower() not in {"%", "ms", "μs", "s"} else unit.lower()
        aliases = _UNIT_ALIASES.get(u, [unit])
        nums = [a] if not b else [f"{a}-{b}", f"{a}–{b}", a]
        add("quantity", m.group(0).strip(), [n + al for n in nums for al in aliases])
    for m in _YEAR_RE.finditer(text):
        add("year", m.group(0), [m.group(0)])
    for m in _DECIMAL_RE.finditer(text):
        if not any(m.group(1) in s["text"] for s in out):
            add("number", m.group(1), [m.group(1)])
    for m in _FORMULA_RE.finditer(text):
        tok = m.group(0)
        if len(tok) >= 3:
            add("formula", tok, [tok])
    for m in _ACRONYM_RE.finditer(text):
        tok = m.group(0)
        base = tok[:-1] if tok.endswith("s") and tok[:-1].isupper() else tok
        if base not in _ACRONYM_STOP and not base.isdigit() and not re.fullmatch(r"[IVXLC]+", base):
            add("acronym", base, [base])
    return out


def enrich_acronym_variants(specifics: list[dict[str, Any]], acronyms: dict[str, list[str]]) -> list[dict[str, Any]]:
    """Let an acronym be matched by its long form and vice versa, using the acronym map mined
    from the book's own definitions. Without this, an answer writing "TDS" while the passage
    spells out "thermal diffuse scattering" would be reported as unsupported."""
    long_to_ac = {lf: ac for ac, lfs in acronyms.items() for lf in lfs}
    for s in specifics:
        if s["kind"] != "acronym":
            continue
        extra = list(acronyms.get(s["text"], []))
        extra += [ac for lf, ac in long_to_ac.items() if squash(lf) == squash(s["text"])]
        s["variants"] = list(dict.fromkeys(s["variants"] + [squash(v) for v in extra]))
    return specifics


def specifics_support(specifics: list[dict[str, Any]], cited_text: str, evidence_text: str) -> dict[str, list[str]]:
    """Classify specifics as found in the cited passage, elsewhere in the evidence, or nowhere."""
    cited_sq, ev_sq = squash(cited_text), squash(evidence_text)
    res: dict[str, list[str]] = {"in_cited": [], "in_other_evidence": [], "unsupported": []}
    for s in specifics:
        if any(v and v in cited_sq for v in s["variants"]):
            res["in_cited"].append(s["text"])
        elif any(v and v in ev_sq for v in s["variants"]):
            res["in_other_evidence"].append(s["text"])
        else:
            res["unsupported"].append(s["text"])
    return res


def equation_symbol_support(equations: str, evidence_text: str) -> dict[str, Any]:
    """Greek symbols used in the equations section that never occur in the evidence text."""
    syms = sorted({ch for ch in equations if ch in _GREEK})
    missing = [s for s in syms if s not in evidence_text]
    return {"symbols": syms, "missing": missing, "ratio": round(1 - len(missing) / len(syms), 2) if syms else None}


# --------------------------------------------------------------------------------------------
# Lexical / semantic support
# --------------------------------------------------------------------------------------------
_STOP = set(
    """the and for with that this from are was were into such also which used using book chapter these those
    their there than then they them have has had been being can could would should will may might must not
    its it's into onto over under about above below between within without when where what why how who whom
    each other more most less least very much many some any all both either neither only just even still""".split()
)


def content_tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", typo_normalize(text).lower()) if w not in _STOP}


def lexical_overlap(statement: str, source: str) -> float:
    st = content_tokens(statement)
    return len(st & content_tokens(source)) / max(1, len(st))


_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\"'])")


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"^#+ .*$", " ", text, flags=re.MULTILINE)
    return [s.strip() for s in _SENT_SPLIT.split(re.sub(r"\s+", " ", text)) if len(s.strip()) >= 25]


def sentence_support(
    sentences: list[str],
    evidence_texts: list[str],
    embed: Callable[[list[str]], Any] | None,
    sim_threshold: float = 0.55,
    overlap_threshold: float = 0.5,
) -> list[dict[str, Any]]:
    """For each answer sentence, the best-matching evidence sentence by cosine similarity (MiniLM)
    and the lexical overlap with it. A sentence is 'supported' if either signal is strong."""
    ev_sents = [s for t in evidence_texts for s in split_sentences(t)] or [t for t in evidence_texts if t]
    if not sentences or not ev_sents:
        return []
    sims = None
    if embed is not None:
        try:
            import numpy as np

            vecs = embed(sentences + ev_sents)
            a, b = np.asarray(vecs[: len(sentences)]), np.asarray(vecs[len(sentences):])
            sims = a @ b.T
        except Exception as exc:  # embedding failure must not break answering
            logger.warning("sentence embedding failed: %s", exc)
    out = []
    for i, s in enumerate(sentences):
        if sims is not None:
            j = int(sims[i].argmax())
            sim = float(sims[i][j])
        else:
            j, sim = max(((k, lexical_overlap(s, e)) for k, e in enumerate(ev_sents)), key=lambda x: x[1])
        ov = max(lexical_overlap(s, e) for e in ev_sents)
        out.append({
            "sentence": s,
            "best_evidence": ev_sents[j][:240],
            "similarity": round(sim, 3),
            "overlap": round(ov, 3),
            "supported": sim >= sim_threshold or ov >= overlap_threshold,
        })
    return out


# --------------------------------------------------------------------------------------------
# Page references
# --------------------------------------------------------------------------------------------
_PAIR_RE = re.compile(r"(PDF\s*p(?:p|age)?\.?\s*)(\d{1,3})(\s*[/,;]\s*Book\s*p(?:p|age)?\.?\s*)([0-9xivlc]+)", re.IGNORECASE)
_PDF_RE = re.compile(r"PDF\s*p(?:p|age)?\.?\s*(\d{1,3})(?!\d)(?!\s*\[unverified)", re.IGNORECASE)
_BOOK_ONLY_RE = re.compile(r"(?<!/\s)(?<!/)\bBook\s*p(?:p|age)?\.?\s*(\d{1,3})(?!\d)", re.IGNORECASE)


def validate_page_refs(
    text: str, allowed_pdf_pages: set[int], label_of: Callable[[int], str | None], pdf_of_label: dict[str, int]
) -> tuple[str, dict[str, Any]]:
    """Validate and repair page references written by the model.

    * "PDF p.N / Book p.M": M must equal the PDF label of N. The PDF page is authoritative (it is
      what the evidence carries), so a wrong printed page is corrected and recorded.
    * "PDF p.N": N must be a page whose text was retrieved; otherwise it is marked
      "[unverified page]".
    * A bare "Book p.M" is checked by mapping M back to its PDF page.
    """
    report: dict[str, Any] = {"unsupported_pdf_pages": [], "corrected_book_pages": [], "unsupported_book_pages": []}

    def fix_pair(m: re.Match[str]) -> str:
        pdf_p, book_p = int(m.group(2)), m.group(4)
        real = label_of(pdf_p)
        if real and real.lower() != book_p.lower():
            report["corrected_book_pages"].append({"pdf_page": pdf_p, "claimed_book_page": book_p, "actual_book_page": real})
            return f"{m.group(1)}{m.group(2)}{m.group(3)}{real}"
        return m.group(0)

    text = _PAIR_RE.sub(fix_pair, text)

    def flag_pdf(m: re.Match[str]) -> str:
        p = int(m.group(1))
        if p in allowed_pdf_pages:
            return m.group(0)
        report["unsupported_pdf_pages"].append(p)
        return f"{m.group(0)} [unverified page]"

    text = _PDF_RE.sub(flag_pdf, text)

    def flag_book(m: re.Match[str]) -> str:
        pdf_p = pdf_of_label.get(m.group(1))
        if pdf_p is not None and pdf_p in allowed_pdf_pages:
            return m.group(0)
        report["unsupported_book_pages"].append(m.group(1))
        return f"{m.group(0)} [unverified page]"

    text = _BOOK_ONLY_RE.sub(flag_book, text)
    report["unsupported_pdf_pages"] = sorted(set(report["unsupported_pdf_pages"]))
    return text, report


# --------------------------------------------------------------------------------------------
# Confidence
# --------------------------------------------------------------------------------------------
def calibrate_confidence(
    *,
    top_relevance_logit: float,
    n_claims: int,
    n_verbatim: int,
    n_supported_claims: int,
    unsupported_specifics: int,
    unsupported_sentences: int,
    total_sentences: int,
    bad_page_refs: int,
    partial_answer: bool,
    model_confidence: str,
) -> tuple[str, dict[str, Any]]:
    """Confidence from evidence, not from how many passages were retrieved.

    score = 0.25·relevance + 0.30·verbatim-quote rate + 0.25·claim-support rate
            + 0.20·sentence-support rate − penalties
    high   : score ≥ 0.80 and ≥ 2 claims, every quote verbatim, no unsupported specifics,
             no bad page refs, not a partial answer
    medium : score ≥ 0.55
    low    : otherwise
    The model's self-rating can only lower the result, never raise it.
    """
    relevance = max(0.0, min(1.0, (top_relevance_logit + 4.0) / 10.0))
    verbatim_rate = n_verbatim / n_claims if n_claims else 0.0
    support_rate = n_supported_claims / n_claims if n_claims else 0.0
    sent_rate = 1 - unsupported_sentences / total_sentences if total_sentences else 1.0
    penalty = 0.07 * min(3, unsupported_specifics) + (0.15 if bad_page_refs else 0.0) + (0.05 if partial_answer else 0.0)
    score = 0.25 * relevance + 0.30 * verbatim_rate + 0.25 * support_rate + 0.20 * sent_rate - penalty
    if (score >= 0.80 and n_claims >= 2 and n_verbatim == n_claims and unsupported_specifics == 0
            and not bad_page_refs and not partial_answer):
        level = "high"
    elif score >= 0.55:
        level = "medium"
    else:
        level = "low"
    order = ["low", "medium", "high"]
    mc = model_confidence if model_confidence in order else "high"
    if order.index(mc) < order.index(level):
        level = mc
    return level, {
        "score": round(score, 3),
        "relevance": round(relevance, 3),
        "verbatim_quote_rate": round(verbatim_rate, 3),
        "claim_support_rate": round(support_rate, 3),
        "sentence_support_rate": round(sent_rate, 3),
        "unsupported_specifics": unsupported_specifics,
        "bad_page_refs": bad_page_refs,
        "partial_answer": partial_answer,
        "model_self_rating": model_confidence,
    }


def iter_unique(xs: Iterable[Any]) -> list[Any]:
    return list(dict.fromkeys(xs))
