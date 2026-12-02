import { motion } from 'framer-motion';
import {
  ArrowRight,
  BookOpen,
  Compass,
  FileText,
  GraduationCap,
  Image as ImageIcon,
  Layers,
  MessageSquareText,
  ShieldCheck,
  Sparkles,
  Workflow,
  AlertTriangle,
} from 'lucide-react';
import type { BookManifest, ChapterIntelligence, NavSection } from '../types/book';

interface HomeDashboardProps {
  manifest: BookManifest;
  progress: { last_pdf_page: number; last_chapter_id: string; pages_read: number[] };
  chapterIntel: ChapterIntelligence[];
  learnAnalytics: any;
  evalData: any;
  onNavigate: (sec: NavSection) => void;
  onOpenPage: (pdfPage: number) => void;
  onSelectChapterIntel: (chId: string) => void;
}

export function HomeDashboard({
  manifest,
  progress,
  chapterIntel,
  learnAnalytics,
  evalData,
  onNavigate,
  onOpenPage,
  onSelectChapterIntel,
}: HomeDashboardProps) {
  const chapters = manifest.chapters.filter((c) => c.number !== null);
  const pct = Math.min(100, Math.round((progress.pages_read.length / manifest.stats.total_pdf_pages) * 100));

  return (
    <div className="max-w-7xl mx-auto px-5 py-8 space-y-8">
      {/* Editorial Hero */}
      <motion.section
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        className="relative overflow-hidden rounded-3xl glass-panel p-7 md:p-10 shadow-2xl"
      >
        <div className="absolute -right-24 -top-24 w-80 h-80 rounded-full bg-gold-500/10 blur-3xl pointer-events-none" />
        <div className="absolute -left-20 -bottom-24 w-72 h-72 rounded-full bg-sky-500/10 blur-3xl pointer-events-none" />

        <div className="relative z-10 grid lg:grid-cols-3 gap-8 items-center">
          <div className="lg:col-span-2 space-y-4">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-mono bg-gold-500/15 text-gold-600 dark:text-gold-300 border border-gold-500/30">
              <Sparkles className="w-3.5 h-3.5" />
              <span>SPRINGER · E-ISBN {manifest.book.e_isbn} · {manifest.book.year}</span>
            </div>

            <h1 className="font-display text-3xl md:text-5xl font-bold tracking-tight text-slate-900 dark:text-ivory-50 leading-[1.08]">
              {manifest.book.title}
            </h1>

            <p className="text-base md:text-lg text-slate-600 dark:text-slate-300 max-w-2xl">
              Edited by <span className="font-semibold text-slate-900 dark:text-ivory-100">Stephen J. Pennycook</span> &amp;{' '}
              <span className="font-semibold text-slate-900 dark:text-ivory-100">Peter D. Nellist</span>.
              Explore all 18 chapters through hybrid semantic + BM25 retrieval, page-verified citations,
              interactive concept maps, and spaced-repetition mastery.
            </p>

            <div className="flex flex-wrap gap-3 pt-2">
              <button
                type="button"
                onClick={() => onOpenPage(progress.last_pdf_page || 12)}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold
                  bg-gradient-to-r from-gold-500 to-gold-400 text-midnight-950 shadow-lg shadow-gold-500/20
                  hover:brightness-105 transition-all"
              >
                <BookOpen className="w-4 h-4" />
                Continue Reading (PDF p.{progress.last_pdf_page || 12})
                <ArrowRight className="w-4 h-4" />
              </button>

              <button
                type="button"
                onClick={() => onNavigate('ask')}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold
                  glass-panel hover:border-gold-400 text-slate-800 dark:text-ivory-100 transition-all"
              >
                <MessageSquareText className="w-4 h-4 text-gold-500" />
                Ask AI Companion
              </button>

              <button
                type="button"
                onClick={() => onNavigate('explore')}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold
                  glass-panel hover:border-gold-400 text-slate-800 dark:text-ivory-100 transition-all"
              >
                <Compass className="w-4 h-4 text-gold-500" />
                Knowledge Universe
              </button>
            </div>
          </div>

          {/* Right Telemetry Card */}
          <div className="rounded-2xl bg-white/60 dark:bg-midnight-950/65 border border-gold-500/20 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono uppercase tracking-wider text-gold-600 dark:text-gold-400">
                Corpus Telemetry
              </span>
              <span className="inline-flex items-center gap-1 text-xs text-emerald-500 font-medium">
                <ShieldCheck className="w-3.5 h-3.5" /> Grounded
              </span>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="p-3 rounded-xl bg-ivory-100/80 dark:bg-midnight-900/80 border border-gold-500/10">
                <div className="text-2xl font-display font-bold text-slate-900 dark:text-ivory-50">
                  {manifest.stats.total_chapters}
                </div>
                <div className="text-xs text-slate-500 dark:text-slate-400 flex items-center gap-1 mt-0.5">
                  <Layers className="w-3 h-3 text-gold-500" /> Chapters
                </div>
              </div>
              <div className="p-3 rounded-xl bg-ivory-100/80 dark:bg-midnight-900/80 border border-gold-500/10">
                <div className="text-2xl font-display font-bold text-slate-900 dark:text-ivory-50">
                  {manifest.stats.total_pdf_pages}
                </div>
                <div className="text-xs text-slate-500 dark:text-slate-400 flex items-center gap-1 mt-0.5">
                  <FileText className="w-3 h-3 text-gold-500" /> PDF Pages
                </div>
              </div>
              <div className="p-3 rounded-xl bg-ivory-100/80 dark:bg-midnight-900/80 border border-gold-500/10">
                <div className="text-2xl font-display font-bold text-slate-900 dark:text-ivory-50">
                  {manifest.stats.total_figures}
                </div>
                <div className="text-xs text-slate-500 dark:text-slate-400 flex items-center gap-1 mt-0.5">
                  <ImageIcon className="w-3 h-3 text-gold-500" /> Figures
                </div>
              </div>
              <div className="p-3 rounded-xl bg-ivory-100/80 dark:bg-midnight-900/80 border border-gold-500/10">
                <div className="text-2xl font-display font-bold text-slate-900 dark:text-ivory-50">
                  {pct}%
                </div>
                <div className="text-xs text-slate-500 dark:text-slate-400 flex items-center gap-1 mt-0.5">
                  <BookOpen className="w-3 h-3 text-gold-500" /> Explored
                </div>
              </div>
            </div>

            {evalData?.status === 'ok' && (
              <div
                className="pt-2 border-t border-gold-500/15 text-xs space-y-1"
                title={`Measured by backend/scripts/rag_eval.py against ${evalData.n_answerable} gold-labelled questions${
                  evalData.generated_at ? ` on ${String(evalData.generated_at).slice(0, 10)}` : ''
                }`}
              >
                <div className="flex justify-between">
                  <span className="text-slate-500 dark:text-slate-400">Retrieval Recall@5 (gold pages)</span>
                  <span className="font-mono font-semibold text-slate-800 dark:text-ivory-100">
                    {evalData.retrieval?.['recall@5_pct'] ?? '—'}%
                  </span>
                </div>
                {evalData.e2e && (
                  <>
                    <div className="flex justify-between">
                      <span className="text-slate-500 dark:text-slate-400">Citations on a gold page</span>
                      <span className="font-mono font-semibold text-slate-800 dark:text-ivory-100">
                        {evalData.e2e.citation_page_accuracy_vs_gold_pct}%
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-500 dark:text-slate-400">Claim quotes found verbatim</span>
                      <span className="font-mono font-semibold text-slate-800 dark:text-ivory-100">
                        {evalData.e2e.claim_quote_verbatim_pct}%
                      </span>
                    </div>
                  </>
                )}
                <div className="text-[10px] text-slate-400">
                  Independent eval · {evalData.n_answerable} gold questions
                </div>
              </div>
            )}
          </div>
        </div>
      </motion.section>

      {/* Quick Studio & Learn Cards */}
      <div className="grid md:grid-cols-3 gap-4">
        <button
          type="button"
          onClick={() => onNavigate('studio')}
          className="text-left p-5 rounded-2xl glass-panel hover:border-gold-400 transition-all group"
        >
          <div className="flex items-center justify-between mb-2">
            <Workflow className="w-5 h-5 text-gold-500" />
            <ArrowRight className="w-4 h-4 opacity-40 group-hover:translate-x-1 transition-transform" />
          </div>
          <h3 className="font-display text-xl font-bold text-slate-900 dark:text-ivory-50">
            Visual Learning Studio
          </h3>
          <p className="text-xs text-slate-600 dark:text-slate-300 mt-1 leading-relaxed">
            Interactive STEM probe-formation flowcharts, Ronchigram tuning loops, EELS/ELNES pipelines, and historical timelines.
          </p>
        </button>

        <button
          type="button"
          onClick={() => onNavigate('learn')}
          className="text-left p-5 rounded-2xl glass-panel hover:border-gold-400 transition-all group"
        >
          <div className="flex items-center justify-between mb-2">
            <GraduationCap className="w-5 h-5 text-gold-500" />
            <span className="text-xs font-mono text-gold-500">
              {learnAnalytics ? `${learnAnalytics.total_flashcards} cards · ${learnAnalytics.total_quiz_questions} quizzes` : '—'}
            </span>
          </div>
          <h3 className="font-display text-xl font-bold text-slate-900 dark:text-ivory-50">
            Adaptive Learn Mode
          </h3>
          <p className="text-xs text-slate-600 dark:text-slate-300 mt-1 leading-relaxed">
            SM-2 spaced repetition flashcards, multi-difficulty MCQs, and automated weak-topic detection grounded in the book.
          </p>
        </button>

        <button
          type="button"
          onClick={() => onNavigate('research')}
          className="text-left p-5 rounded-2xl glass-panel hover:border-gold-400 transition-all group"
        >
          <div className="flex items-center justify-between mb-2">
            <ShieldCheck className="w-5 h-5 text-gold-500" />
            <ArrowRight className="w-4 h-4 opacity-40 group-hover:translate-x-1 transition-transform" />
          </div>
          <h3 className="font-display text-xl font-bold text-slate-900 dark:text-ivory-50">
            Cross-Chapter Research Lab
          </h3>
          <p className="text-xs text-slate-600 dark:text-slate-300 mt-1 leading-relaxed">
            Compare methodologies across chapters, uncover recurring themes, and inspect verbatim page-level evidence.
          </p>
        </button>
      </div>

      {learnAnalytics?.weak_topics?.length > 0 && (
        <div className="p-4 rounded-2xl bg-amber-500/10 border border-amber-500/30 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <AlertTriangle className="w-5 h-5 text-amber-500 shrink-0" />
            <div className="text-sm">
              <span className="font-semibold text-slate-900 dark:text-ivory-50">Weak topics detected: </span>
              <span className="text-slate-600 dark:text-slate-300">
                {learnAnalytics.weak_topics.map((w: any) => `${w.topic} (${w.accuracy_pct}%)`).join(', ')}
              </span>
            </div>
          </div>
          <button
            type="button"
            onClick={() => onNavigate('learn')}
            className="px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-amber-500 text-midnight-950"
          >
            Review Now
          </button>
        </div>
      )}

      {/* 18-Chapter Atlas */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2 className="font-display text-2xl md:text-3xl font-bold text-slate-900 dark:text-ivory-50">
              Book Atlas — All 18 Chapters
            </h2>
            <p className="text-sm text-slate-500 dark:text-slate-400">
              Select any chapter to read its pages or inspect its AI-verified Chapter Intelligence dossier.
            </p>
          </div>
          <span className="text-xs font-mono text-gold-600 dark:text-gold-400">
            {chapterIntel.length}/18 Chapter Dossiers Ready
          </span>
        </div>

        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {chapters.map((ch) => {
            const intel = chapterIntel.find((x) => x.chapter_id === ch.id);
            const isNellist = ch.authors.toLowerCase().includes('nellist');
            return (
              <div
                key={ch.id}
                className="p-5 rounded-2xl glass-panel hover:border-gold-400/60 transition-all flex flex-col justify-between gap-4"
              >
                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-mono px-2.5 py-0.5 rounded-full bg-gold-500/15 text-gold-600 dark:text-gold-300 border border-gold-500/25">
                      Chapter {ch.number}
                    </span>
                    <span className="text-[11px] font-mono text-slate-500 dark:text-slate-400">
                      PDF pp.{ch.pdf_start_page}–{ch.pdf_end_page}
                    </span>
                  </div>
                  <h3 className="font-display text-xl font-bold text-slate-900 dark:text-ivory-50 leading-snug">
                    {ch.title}
                  </h3>
                  <div className="text-xs text-slate-500 dark:text-slate-400">
                    {ch.authors}
                    {isNellist && (
                      <span className="ml-2 inline-block px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-500 font-mono text-[10px]">
                        Peter D. Nellist
                      </span>
                    )}
                  </div>
                  {intel && (
                    <p className="text-xs text-slate-600 dark:text-slate-300 line-clamp-3 leading-relaxed pt-1">
                      {intel.executive_summary}
                    </p>
                  )}
                </div>

                <div className="flex items-center gap-2 pt-2 border-t border-gold-500/10">
                  <button
                    type="button"
                    onClick={() => onOpenPage(ch.pdf_start_page)}
                    className="flex-1 px-3 py-1.5 rounded-lg text-xs font-semibold bg-gold-500/15 text-gold-600 dark:text-gold-300 hover:bg-gold-500/25 transition-colors"
                  >
                    Read Chapter
                  </button>
                  <button
                    type="button"
                    onClick={() => onSelectChapterIntel(ch.id)}
                    className="flex-1 px-3 py-1.5 rounded-lg text-xs font-semibold border border-gold-500/25 text-slate-700 dark:text-ivory-100 hover:border-gold-400 transition-colors"
                  >
                    Intelligence
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
