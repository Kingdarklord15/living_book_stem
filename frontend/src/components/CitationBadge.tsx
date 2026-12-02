import { AlertTriangle, BookOpen } from 'lucide-react';

interface CitationBadgeProps {
  chapterNumber?: number | null;
  chapterTitle?: string;
  pdfPage: number;
  bookPage?: string;
  onJumpToPage: (pdfPage: number) => void;
  /** false = an audit could not confirm this page discusses the item (shown in amber). */
  pageSupported?: boolean;
}

export function CitationBadge({
  chapterNumber,
  chapterTitle,
  pdfPage,
  bookPage,
  onJumpToPage,
  pageSupported,
}: CitationBadgeProps) {
  const chLabel = chapterNumber != null ? `Ch. ${chapterNumber}` : chapterTitle || 'Book';
  const unverified = pageSupported === false;
  const title = `${chapterTitle ? `${chapterTitle} — ` : ''}Jump to PDF p.${pdfPage}${
    unverified ? ' (page support not verified by audit — check the page yourself)' : ''
  }`;
  return (
    <button
      type="button"
      onClick={() => onJumpToPage(pdfPage)}
      title={title}
      aria-label={title}
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-mono font-medium transition-all cursor-pointer border ${
        unverified
          ? 'bg-amber-500/10 text-amber-600 dark:text-amber-300 border-amber-500/40 hover:bg-amber-500/20'
          : 'bg-gold-500/10 text-gold-600 dark:text-gold-300 border-gold-500/30 hover:bg-gold-500/20 hover:border-gold-400'
      }`}
    >
      {unverified ? <AlertTriangle className="w-3 h-3" /> : <BookOpen className="w-3 h-3" />}
      <span>{chLabel}</span>
      <span className="opacity-60">·</span>
      <span>PDF p.{pdfPage}</span>
      {bookPage && !bookPage.startsWith('fm-') && <span className="opacity-70">(Bk p.{bookPage})</span>}
    </button>
  );
}
