import { useState } from 'react';
import { ChevronDown, ChevronUp, FileCheck2, ShieldCheck, Quote } from 'lucide-react';
import type { EvidencePassage, VerifiedClaim } from '../types/book';
import { CitationBadge } from './CitationBadge';

interface EvidencePanelProps {
  evidencePassages: EvidencePassage[];
  verifiedClaims?: VerifiedClaim[];
  verification?: {
    status: string;
    verified_claims: number;
    dropped_claims: number;
    quotes_verified: number;
    quotes_unverified?: number;
    unsupported_inline_page_refs?: number[];
  };
  onJumpToPage: (pdfPage: number) => void;
}

export function EvidencePanel({
  evidencePassages,
  verifiedClaims = [],
  verification,
  onJumpToPage,
}: EvidencePanelProps) {
  const [open, setOpen] = useState(false);

  if (!evidencePassages.length && !verifiedClaims.length) return null;

  return (
    <div className="mt-3 rounded-xl border border-gold-500/20 bg-midnight-950/5 dark:bg-midnight-950/50 overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center justify-between px-4 py-2.5 text-xs font-medium
          text-slate-700 dark:text-ivory-200 hover:bg-gold-500/5 transition-colors"
      >
        <div className="flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-emerald-500" />
          <span>
            Evidence &amp; Verification Panel ({evidencePassages.length} retrieved passages
            {verification
              ? ` · ${verification.verified_claims} cited claims · ${verification.quotes_verified} verbatim quotes`
              : ''})
          </span>
        </div>
        {open ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
      </button>

      {open && (
        <div className="px-4 pb-4 pt-2 space-y-4 border-t border-gold-500/15">
          {verification?.unsupported_inline_page_refs && verification.unsupported_inline_page_refs.length > 0 && (
            <div className="text-[11px] p-2 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-700 dark:text-amber-300">
              The explanation mentioned page(s) {verification.unsupported_inline_page_refs.join(', ')} that were not among the
              retrieved evidence; they are marked “[unverified page]” in the text.
            </div>
          )}
          {verifiedClaims.length > 0 && (
            <div className="space-y-2">
              <div className="text-[11px] uppercase tracking-wider font-semibold text-gold-600 dark:text-gold-400 flex items-center gap-1.5">
                <FileCheck2 className="w-3.5 h-3.5" />
                Verified Claim-to-Page Traceability
              </div>
              <div className="space-y-2">
                {verifiedClaims.map((vc, i) => (
                  <div
                    key={i}
                    className="p-3 rounded-lg bg-white/60 dark:bg-midnight-900/70 border border-gold-500/15 space-y-1.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-medium text-slate-800 dark:text-ivory-100">
                        {vc.statement}
                      </span>
                      <CitationBadge
                        chapterNumber={vc.chapter_number}
                        chapterTitle={vc.chapter_title}
                        pdfPage={vc.pdf_page}
                        bookPage={vc.book_page}
                        onJumpToPage={onJumpToPage}
                      />
                    </div>
                    <div className="flex items-start gap-2 text-xs text-slate-600 dark:text-slate-300 italic bg-gold-500/5 p-2 rounded">
                      <Quote className="w-3.5 h-3.5 text-gold-500 shrink-0 mt-0.5" />
                      <span>“{vc.verbatim_quote}”</span>
                    </div>
                    <div
                      className={`text-[10px] font-mono ${
                        vc.quote_verified ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'
                      }`}
                    >
                      {vc.quote_verified
                        ? `Quote found verbatim on the cited page${vc.pdf_verified ? ' · confirmed in the original PDF' : ''}`
                        : "Model's quote was not found verbatim — showing the closest sentence from the cited passage"}
                      {vc.support_level === 'partial' ? ' · partial support' : ''}
                      {vc.notes && vc.notes.length > 0 ? ` · ${vc.notes.join('; ')}` : ''}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="space-y-2">
            <div className="text-[11px] uppercase tracking-wider font-semibold text-slate-500 dark:text-slate-400">
              Raw Retrieved Book Passages (Hybrid Dense + BM25 + Cross-Encoder Reranked)
            </div>
            <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
              {evidencePassages.map((ep) => (
                <div
                  key={ep.chunk_id}
                  className="p-3 rounded-lg bg-white/50 dark:bg-midnight-900/60 border border-slate-200 dark:border-midnight-700 text-xs space-y-1.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <CitationBadge
                        chapterNumber={ep.chapter_number}
                        chapterTitle={ep.chapter_title}
                        pdfPage={ep.pdf_page}
                        bookPage={ep.book_page}
                        onJumpToPage={onJumpToPage}
                      />
                      <span className="text-[11px] text-slate-500 dark:text-slate-400 truncate max-w-[260px]">
                        {ep.section}
                      </span>
                    </div>
                    <span className="font-mono text-[10px] text-slate-400">
                      {ep.chunk_id}
                      {ep.rerank_score !== undefined ? ` · score ${ep.rerank_score.toFixed(2)}` : ''}
                    </span>
                  </div>
                  <p className="text-slate-700 dark:text-slate-300 leading-relaxed whitespace-pre-line">
                    {ep.text}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
