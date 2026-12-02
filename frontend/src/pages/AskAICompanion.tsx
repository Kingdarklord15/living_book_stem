import { useEffect, useRef, useState } from 'react';
import {
  BookmarkPlus,
  CheckCircle2,
  Image as ImageIcon,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { api } from '../api/client';
import type { AskResponse, BookManifest } from '../types/book';
import { CitationBadge } from '../components/CitationBadge';
import { EvidencePanel } from '../components/EvidencePanel';

const CHAT_STORAGE_KEY = 'livingbook.askai.conversation.v1';

interface ChatTurn {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  response?: AskResponse;
  saved?: boolean;
}

interface AskAICompanionProps {
  manifest: BookManifest;
  initialPrompt?: string;
  onClearInitialPrompt?: () => void;
  onJumpToPage: (pdfPage: number) => void;
}

const STARTER_PROMPTS = [
  'How does the Principle of Reciprocity connect TEM and STEM imaging in Chapter 2?',
  'What is the electron Ronchigram and how does the Nion method measure aberrations?',
  'Compare EELS spectrum-imaging and X-ray energy-dispersive spectrometry (EDXS).',
  'Why did Manfred von Ardenne abandon his 1938 STEM and what innovations enabled Crewe to resolve single atoms?',
  'What are the advantages and beam-damage trade-offs of atomic-resolution STEM at low primary energies (60 keV)?',
  'What is fluctuation electron microscopy (FEM) and how does it measure medium-range order?',
];

export function AskAICompanion({
  manifest,
  initialPrompt,
  onClearInitialPrompt,
  onJumpToPage,
}: AskAICompanionProps) {
  // Conversation survives a page refresh (per-browser convenience; capped to the last 40 turns).
  const [turns, setTurns] = useState<ChatTurn[]>(() => {
    try {
      const raw = localStorage.getItem(CHAT_STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify(turns.slice(-40)));
    } catch {
      /* storage unavailable (private mode / quota) — conversation stays in memory only */
    }
  }, [turns]);
  const [input, setInput] = useState('');
  const [chapterScope, setChapterScope] = useState<string>('');
  const [mode, setMode] = useState<'intuitive_and_technical' | 'concise'>('intuitive_and_technical');
  const [loading, setLoading] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (initialPrompt) {
      sendQuestion(initialPrompt);
      onClearInitialPrompt?.();
    }
  }, [initialPrompt]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [turns, loading]);

  const sendQuestion = async (qText: string) => {
    const question = qText.trim();
    if (!question || loading) return;
    setInput('');

    const userTurn: ChatTurn = { id: `u-${Date.now()}`, role: 'user', content: question };
    const historyPayload = turns
      .filter((t) => !t.id.startsWith('e-'))
      .slice(-6)
      .map((t) => ({ role: t.role, content: t.content }));
    setTurns((prev) => [...prev, userTurn]);
    setLoading(true);

    try {
      const res = await api.askAI({
        question,
        chapter_id: chapterScope || null,
        mode,
        history: historyPayload,
      });
      const botTurn: ChatTurn = {
        id: `a-${Date.now()}`,
        role: 'assistant',
        content: res.answer,
        response: res,
      };
      setTurns((prev) => [...prev, botTurn]);
    } catch (err: any) {
      setTurns((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: 'assistant',
          content: `Error querying book RAG pipeline: ${err?.message || 'Unknown error'}`,
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleSaveInsight = async (turnIdx: number) => {
    const bot = turns[turnIdx];
    const prevUser = turns[turnIdx - 1];
    if (!bot?.response) return;
    try {
      await api.saveInsight({
        question: prevUser?.content || 'Book Inquiry',
        answer: bot.response.answer,
        citations: bot.response.citations,
        confidence: bot.response.confidence,
      });
      setTurns((prev) => prev.map((t, i) => (i === turnIdx ? { ...t, saved: true } : t)));
    } catch (err: any) {
      window.alert(`Saving to My Library failed: ${err?.message || 'backend unavailable'}`);
    }
  };

  const chapters = manifest.chapters.filter((c) => c.number !== null);

  return (
    <div className="h-[calc(100vh-3.5rem)] lg:h-screen flex flex-col max-w-5xl mx-auto px-4 md:px-8 py-5">
      {/* Header Controls */}
      <header className="p-4 rounded-2xl glass-panel flex flex-wrap items-center justify-between gap-3 shrink-0 mb-4">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-gold-500/15 border border-gold-500/30 flex items-center justify-center">
            <Sparkles className="w-4 h-4 text-gold-500" />
          </div>
          <div>
            <h1 className="font-display text-xl font-bold text-slate-900 dark:text-ivory-50">
              AI Book Companion
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Hybrid Dense + BM25 + Cross-Encoder Reranking · Page-Verified Citations
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={chapterScope}
            onChange={(e) => setChapterScope(e.target.value)}
            className="px-3 py-1.5 rounded-xl text-xs bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
          >
            <option value="">Scope: Entire Book (18 Chapters)</option>
            {chapters.map((c) => (
              <option key={c.id} value={c.id}>
                Ch.{c.number}: {c.title.slice(0, 34)}
              </option>
            ))}
          </select>

          <select
            value={mode}
            onChange={(e) => setMode(e.target.value as any)}
            className="px-3 py-1.5 rounded-xl text-xs bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
          >
            <option value="intuitive_and_technical">Intuitive → Technical</option>
            <option value="concise">Direct &amp; Concise</option>
          </select>

          {turns.length > 0 && (
            <button
              type="button"
              onClick={() => setTurns([])}
              className="p-1.5 rounded-xl border border-gold-500/20 text-slate-400 hover:text-rose-400"
              title="Clear conversation"
            >
              <Trash2 className="w-4 h-4" />
            </button>
          )}
        </div>
      </header>

      {/* Conversation Thread */}
      <div className="flex-1 overflow-y-auto space-y-5 pr-1">
        {turns.length === 0 && (
          <div className="py-10 space-y-6">
            <div className="text-center max-w-xl mx-auto space-y-2">
              <h2 className="font-display text-3xl font-bold text-slate-900 dark:text-ivory-50">
                Interrogate the Text with Zero Hallucinations
              </h2>
              <p className="text-sm text-slate-500 dark:text-slate-400">
                Every claim is verified against retrieved passages from Pennycook &amp; Nellist (2011).
                If the book does not contain sufficient evidence, the companion explicitly abstains.
              </p>
            </div>

            <div className="grid md:grid-cols-2 gap-3">
              {STARTER_PROMPTS.map((p, i) => (
                <button
                  key={i}
                  type="button"
                  onClick={() => sendQuestion(p)}
                  className="text-left p-4 rounded-2xl glass-panel hover:border-gold-400 transition-all text-xs md:text-sm text-slate-700 dark:text-ivory-100"
                >
                  {p}
                </button>
              ))}
            </div>
          </div>
        )}

        {turns.map((turn, idx) => (
          <div
            key={turn.id}
            className={`flex ${turn.role === 'user' ? 'justify-end' : 'justify-start'}`}
          >
            {turn.role === 'user' ? (
              <div className="max-w-xl px-4 py-3 rounded-2xl rounded-br-sm bg-gold-500 text-midnight-950 font-medium text-sm shadow-lg">
                {turn.content}
              </div>
            ) : (
              <div className="w-full max-w-3xl p-5 rounded-2xl glass-panel space-y-4">
                {turn.response ? (
                  <>
                    {/* Confidence & Verification Strip */}
                    <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-gold-500/15">
                      <div className="flex items-center gap-2 text-xs">
                        {turn.response.llm_unavailable ? (
                          <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-amber-500/15 text-amber-500 font-medium">
                            <ShieldAlert className="w-3.5 h-3.5" />
                            AI generator unavailable — retrieved passages only
                          </span>
                        ) : turn.response.has_sufficient_evidence ? (
                          <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-500 font-medium">
                            <ShieldCheck className="w-3.5 h-3.5" />
                            Grounded in the book · confidence: {turn.response.confidence}
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-amber-500/15 text-amber-500 font-medium">
                            <ShieldAlert className="w-3.5 h-3.5" />
                            Insufficient Evidence in Book
                          </span>
                        )}
                        <span className="font-mono text-[11px] text-slate-400">
                          {turn.response.verification.verified_claims} cited claims ·{' '}
                          {turn.response.verification.quotes_verified} verbatim quotes · {turn.response.model_used}
                        </span>
                      </div>

                      {turn.response.has_sufficient_evidence && (
                        <button
                          type="button"
                          onClick={() => handleSaveInsight(idx)}
                          disabled={turn.saved}
                          className="inline-flex items-center gap-1 text-xs font-medium text-gold-600 dark:text-gold-300 hover:underline disabled:opacity-60"
                        >
                          {turn.saved ? (
                            <>
                              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" /> Saved
                            </>
                          ) : (
                            <>
                              <BookmarkPlus className="w-3.5 h-3.5" /> Save Insight
                            </>
                          )}
                        </button>
                      )}
                    </div>

                    {turn.response.direct_answer && (
                      <p className="text-sm font-semibold text-slate-900 dark:text-ivory-50 leading-relaxed">
                        {turn.response.direct_answer}
                      </p>
                    )}

                    {turn.response.misconception_correction && (
                      <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-sm text-slate-800 dark:text-ivory-100">
                        <div className="text-[11px] font-mono uppercase tracking-wider text-rose-600 dark:text-rose-300 mb-1">
                          Correction to the question's premise
                        </div>
                        {turn.response.misconception_correction}
                      </div>
                    )}

                    {/* Intuitive + Technical Blocks */}
                    {turn.response.intuitive_summary && (
                      <div className="p-3.5 rounded-xl bg-gold-500/10 border border-gold-500/20 space-y-1">
                        <div className="text-[11px] font-mono uppercase tracking-wider text-gold-600 dark:text-gold-300">
                          Intuitive Explanation
                        </div>
                        <p className="text-sm text-slate-800 dark:text-ivory-50 leading-relaxed">
                          {turn.response.intuitive_summary}
                        </p>
                      </div>
                    )}

                    <div className="text-sm text-slate-800 dark:text-slate-100 leading-relaxed whitespace-pre-line">
                      {turn.response.technical_answer || turn.content}
                    </div>

                    {turn.response.equations_and_definitions && (
                      <div className="p-3 rounded-xl bg-slate-500/5 border border-slate-400/20 text-xs space-y-1">
                        <div className="text-[11px] font-mono uppercase tracking-wider text-slate-500">Equations &amp; definitions</div>
                        <div className="font-mono whitespace-pre-line text-slate-700 dark:text-slate-200">
                          {turn.response.equations_and_definitions}
                        </div>
                      </div>
                    )}

                    {(turn.response.figure_explanations || []).map((fe, fIdx) => (
                      <div key={fIdx} className="p-3 rounded-xl border border-gold-500/25 bg-white/40 dark:bg-midnight-950/40 text-xs space-y-1.5">
                        <div className="text-[11px] font-mono uppercase tracking-wider text-gold-600 dark:text-gold-300">
                          {fe.figure_id.replace('-', '–')} · PDF p.{fe.pdf_page} (Bk p.{fe.book_page})
                        </div>
                        {fe.from_caption && (
                          <p>
                            <span className="font-semibold">Stated in the caption: </span>
                            {fe.from_caption}
                            {fe.caption_confirmed === false && (
                              <span className="text-amber-600 dark:text-amber-400"> (not confirmed by the caption text)</span>
                            )}
                          </p>
                        )}
                        {fe.from_text && (
                          <p>
                            <span className="font-semibold">Stated in the surrounding text: </span>
                            {fe.from_text}
                          </p>
                        )}
                        {fe.inferred && (
                          <p className="text-slate-500 dark:text-slate-400">
                            <span className="font-semibold">Inferred, not stated in the book (the image itself is not analysed): </span>
                            {fe.inferred}
                          </p>
                        )}
                      </div>
                    ))}

                    {(turn.response.verification_notes || []).length > 0 && (
                      <div className="text-xs text-amber-700 dark:text-amber-300 bg-amber-500/10 border border-amber-500/30 px-3 py-2 rounded-lg space-y-1">
                        <div className="font-semibold">Verification notes</div>
                        <ul className="list-disc pl-4 space-y-0.5">
                          {turn.response.verification_notes!.map((n, i) => (
                            <li key={i}>{n}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {turn.response.uncertainty_note && (
                      <div className="text-xs text-amber-600 dark:text-amber-300 bg-amber-500/10 px-3 py-2 rounded-lg">
                        Note: {turn.response.uncertainty_note}
                      </div>
                    )}

                    {/* Clickable Page Citations */}
                    {turn.response.citations.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {turn.response.citations.map((c, cIdx) => (
                          <CitationBadge
                            key={cIdx}
                            chapterNumber={c.chapter_number}
                            chapterTitle={c.chapter_title}
                            pdfPage={c.pdf_page}
                            bookPage={c.book_page}
                            onJumpToPage={onJumpToPage}
                          />
                        ))}
                      </div>
                    )}

                    {/* Related Figures from Cited Pages */}
                    {turn.response.related_figures?.length > 0 && (
                      <div className="grid sm:grid-cols-2 gap-3 pt-2">
                        {turn.response.related_figures.slice(0, 2).map((fig, fIdx) => (
                          <div
                            key={fIdx}
                            onClick={() => onJumpToPage(fig.pdf_page)}
                            className="p-2.5 rounded-xl bg-white/50 dark:bg-midnight-950/60 border border-gold-500/20 cursor-pointer hover:border-gold-400 space-y-1.5"
                          >
                            <div className="flex items-center gap-1.5 text-[11px] font-mono text-gold-500">
                              <ImageIcon className="w-3 h-3" /> {fig.figure_id} · PDF p.{fig.pdf_page}
                            </div>
                            {fig.image_filename && (
                              <img
                                src={`/figures/${fig.image_filename}`}
                                alt={fig.figure_id}
                                className="h-28 w-full object-contain bg-white rounded-lg p-1"
                              />
                            )}
                            <p className="text-[11px] text-slate-500 dark:text-slate-400 line-clamp-2">
                              {fig.caption}
                            </p>
                          </div>
                        ))}
                      </div>
                    )}

                    <EvidencePanel
                      evidencePassages={turn.response.evidence_passages}
                      verifiedClaims={turn.response.verified_claims}
                      verification={turn.response.verification}
                      onJumpToPage={onJumpToPage}
                    />
                  </>
                ) : (
                  <p className="text-sm text-rose-400">{turn.content}</p>
                )}
              </div>
            )}
          </div>
        ))}

        {loading && (
          <div className="max-w-xl p-4 rounded-2xl glass-panel text-xs text-gold-500 animate-pulse">
            Running Hybrid Retrieval (ChromaDB + BM25) → Cross-Encoder Reranking → Verifying Page Citations...
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input Bar */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendQuestion(input);
        }}
        className="mt-4 p-2 rounded-2xl glass-panel flex items-center gap-2 shrink-0"
      >
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask any question about STEM imaging, aberrations, EELS, EDXS, tomography, or applications..."
          className="flex-1 bg-transparent px-3 py-2 text-sm outline-none text-slate-900 dark:text-ivory-50"
        />
        <button
          type="submit"
          disabled={loading || input.trim().length < 2}
          className="px-4 py-2.5 rounded-xl bg-gradient-to-r from-gold-500 to-gold-400 text-midnight-950 font-semibold text-xs
            inline-flex items-center gap-1.5 disabled:opacity-40 hover:brightness-105 transition-all"
        >
          <Send className="w-3.5 h-3.5" />
          Ask Book
        </button>
      </form>
    </div>
  );
}
