import { useEffect, useState } from 'react';
import {
  AlertCircle,
  BarChart3,
  CheckCircle2,
  FlipHorizontal2,
  GraduationCap,
  Layers,
  RotateCcw,
  XCircle,
} from 'lucide-react';
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../api/client';
import type { BookManifest, Flashcard, QuizQuestion } from '../types/book';
import { CitationBadge } from '../components/CitationBadge';

interface LearnModeProps {
  manifest: BookManifest;
  onJumpToPage: (pdfPage: number) => void;
  onAnalyticsUpdated: () => void;
}

export function LearnMode({ manifest, onJumpToPage, onAnalyticsUpdated }: LearnModeProps) {
  const [tab, setTab] = useState<'flashcards' | 'quizzes' | 'analytics'>('flashcards');
  const [chapterFilter, setChapterFilter] = useState<string>('');
  const [difficultyFilter, setDifficultyFilter] = useState<string>('');

  const [flashcards, setFlashcards] = useState<Flashcard[]>([]);
  const [cardIndex, setCardIndex] = useState(0);
  const [flipped, setFlipped] = useState(false);

  const [quizzes, setQuizzes] = useState<QuizQuestion[]>([]);
  const [quizIndex, setQuizIndex] = useState(0);
  const [selectedOpt, setSelectedOpt] = useState<number | null>(null);
  const [quizResult, setQuizResult] = useState<any | null>(null);

  const [analytics, setAnalytics] = useState<any | null>(null);
  const [error, setError] = useState('');

  const [genKind, setGenKind] = useState<'flashcard' | 'mcq'>('flashcard');
  const [genSource, setGenSource] = useState<'topic' | 'page'>('topic');
  const [genTopic, setGenTopic] = useState('');
  const [genPage, setGenPage] = useState('');
  const [genDifficulty, setGenDifficulty] = useState<'foundational' | 'intermediate' | 'advanced'>('intermediate');
  const [generating, setGenerating] = useState(false);
  const [genMessage, setGenMessage] = useState('');

  const loadAll = async () => {
    let fc: Flashcard[], qz: QuizQuestion[], an: any;
    try {
      [fc, qz, an] = await Promise.all([
        api.getFlashcards(chapterFilter || undefined, difficultyFilter || undefined),
        api.getQuizzes(chapterFilter || undefined, difficultyFilter || undefined),
        api.getLearnAnalytics(),
      ]);
      setError('');
    } catch (err: any) {
      setError(`Could not load study material: ${err?.message || 'backend unavailable'}`);
      return;
    }
    setFlashcards(fc);
    setCardIndex(0);
    setFlipped(false);
    setQuizzes(qz);
    setQuizIndex(0);
    setSelectedOpt(null);
    setQuizResult(null);
    setAnalytics(an);
  };

  useEffect(() => {
    loadAll();
  }, [chapterFilter, difficultyFilter]);

  const currentCard = flashcards[cardIndex];
  const currentQuiz = quizzes[quizIndex];

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    const pageNum = parseInt(genPage, 10);
    if (genSource === 'topic' && genTopic.trim().length < 2) return;
    if (genSource === 'page' && !Number.isFinite(pageNum)) return;
    setGenerating(true);
    setGenMessage('');
    try {
      const res = await api.generateLearnItems({
        kind: genKind,
        topic: genSource === 'topic' ? genTopic.trim() : undefined,
        pdf_page: genSource === 'page' ? pageNum : undefined,
        chapter_id: chapterFilter || undefined,
        difficulty: genDifficulty,
        count: 2,
      });
      const n = res.items.length;
      const rej = res.rejected.length;
      setGenMessage(
        n > 0
          ? `Created ${n} ${genKind === 'flashcard' ? 'flashcard' : 'question'}${n > 1 ? 's' : ''}, each backed by a verbatim quote from the book${
              rej ? ` (${rej} discarded: evidence could not be verified)` : ''
            }.`
          : `No items were created: ${rej ? res.rejected.map((r) => r.reason).join('; ') : 'the passages did not support a question'}.`,
      );
      if (n > 0) {
        await loadAll();
        setTab(genKind === 'flashcard' ? 'flashcards' : 'quizzes');
      }
    } catch (err: any) {
      setGenMessage(`Generation failed: ${err?.message || 'backend unavailable'}`);
    } finally {
      setGenerating(false);
    }
  };

  const handleGradeCard = async (quality: number) => {
    if (!currentCard) return;
    try {
      await api.reviewFlashcard(currentCard.id, quality);
    } catch (err: any) {
      setError(`Saving your review failed: ${err?.message || 'backend unavailable'}`);
      return;
    }
    setFlipped(false);
    setCardIndex((prev) => (prev + 1 < flashcards.length ? prev + 1 : 0));
    const an = await api.getLearnAnalytics();
    setAnalytics(an);
    onAnalyticsUpdated();
  };

  const handleSubmitQuiz = async (idx: number) => {
    if (!currentQuiz || quizResult) return;
    setSelectedOpt(idx);
    let res: any;
    try {
      res = await api.submitQuiz(currentQuiz.id, idx);
    } catch (err: any) {
      setSelectedOpt(null);
      setError(`Submitting your answer failed: ${err?.message || 'backend unavailable'}`);
      return;
    }
    setQuizResult(res);
    const an = await api.getLearnAnalytics();
    setAnalytics(an);
    onAnalyticsUpdated();
  };

  const chapters = manifest.chapters.filter((c) => c.number !== null);

  return (
    <div className="max-w-6xl mx-auto px-5 py-8 space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gold-500/15 border border-gold-500/30 flex items-center justify-center">
            <GraduationCap className="w-5 h-5 text-gold-500" />
          </div>
          <div>
            <h1 className="font-display text-3xl font-bold text-slate-900 dark:text-ivory-50">
              Learn Mode
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              SM-2 Spaced Repetition · Adaptive Book Quizzes · Weak-Topic Analytics
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={chapterFilter}
            onChange={(e) => setChapterFilter(e.target.value)}
            className="px-3 py-1.5 rounded-xl text-xs bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
          >
            <option value="">All 18 Chapters</option>
            {chapters.map((c) => (
              <option key={c.id} value={c.id}>
                Ch.{c.number}: {c.title.slice(0, 32)}
              </option>
            ))}
          </select>

          <select
            value={difficultyFilter}
            onChange={(e) => setDifficultyFilter(e.target.value)}
            className="px-3 py-1.5 rounded-xl text-xs bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
          >
            <option value="">All Difficulties</option>
            <option value="foundational">Foundational</option>
            <option value="intermediate">Intermediate</option>
            <option value="advanced">Advanced</option>
          </select>
        </div>
      </header>

      {error && (
        <div role="alert" className="p-3 rounded-xl text-xs bg-red-500/10 border border-red-500/30 text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      {/* Grounded generation */}
      <form onSubmit={handleGenerate} className="p-4 rounded-2xl glass-panel flex flex-wrap items-end gap-2 text-xs">
        <div className="w-full text-[11px] font-mono uppercase tracking-wider text-gold-600 dark:text-gold-400">
          Generate new study items from the book
        </div>
        <select
          value={genKind}
          onChange={(e) => setGenKind(e.target.value as any)}
          aria-label="Item type"
          className="px-3 py-1.5 rounded-xl bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
        >
          <option value="flashcard">Flashcards</option>
          <option value="mcq">Multiple-choice questions</option>
        </select>
        <select
          value={genSource}
          onChange={(e) => setGenSource(e.target.value as any)}
          aria-label="Generate from"
          className="px-3 py-1.5 rounded-xl bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
        >
          <option value="topic">from a topic</option>
          <option value="page">from a PDF page</option>
        </select>
        {genSource === 'topic' ? (
          <input
            value={genTopic}
            onChange={(e) => setGenTopic(e.target.value)}
            placeholder="e.g. Ronchigram aberration measurement"
            aria-label="Topic"
            className="flex-1 min-w-[180px] px-3 py-1.5 rounded-xl bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
          />
        ) : (
          <input
            value={genPage}
            onChange={(e) => setGenPage(e.target.value.replace(/[^0-9]/g, ''))}
            placeholder={`PDF page (1–${manifest.stats.total_pdf_pages})`}
            aria-label="PDF page"
            inputMode="numeric"
            className="w-44 px-3 py-1.5 rounded-xl bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
          />
        )}
        <select
          value={genDifficulty}
          onChange={(e) => setGenDifficulty(e.target.value as any)}
          aria-label="Difficulty"
          className="px-3 py-1.5 rounded-xl bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
        >
          <option value="foundational">Foundational</option>
          <option value="intermediate">Intermediate</option>
          <option value="advanced">Advanced</option>
        </select>
        <button
          type="submit"
          disabled={generating}
          className="px-4 py-1.5 rounded-xl font-semibold bg-gold-500 text-midnight-950 disabled:opacity-50"
        >
          {generating ? 'Generating…' : 'Generate'}
        </button>
        {genMessage && <div className="w-full text-[11px] text-slate-600 dark:text-slate-300">{genMessage}</div>}
      </form>

      {/* Tabs */}
      <div className="inline-flex rounded-2xl p-1 glass-panel">
        {[
          { id: 'flashcards', label: `Flashcards (${flashcards.length})`, icon: Layers },
          { id: 'quizzes', label: `MCQ & Concept Quizzes (${quizzes.length})`, icon: CheckCircle2 },
          { id: 'analytics', label: 'Mastery & Weak Topics', icon: BarChart3 },
        ].map((t) => {
          const Icon = t.icon;
          const active = tab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id as any)}
              className={`px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-2 transition-all ${
                active ? 'bg-gold-500 text-midnight-950 shadow' : 'text-slate-600 dark:text-slate-300'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {t.label}
            </button>
          );
        })}
      </div>

      {tab === 'flashcards' && (
        <div className="max-w-2xl mx-auto space-y-5">
          {currentCard ? (
            <>
              <div className="flex items-center justify-between text-xs font-mono text-slate-400">
                <span>
                  Card {cardIndex + 1} / {flashcards.length} · {currentCard.topic}
                </span>
                <span className="uppercase px-2 py-0.5 rounded bg-gold-500/15 text-gold-500">
                  {currentCard.difficulty}
                </span>
              </div>

              <div
                onClick={() => setFlipped((f) => !f)}
                className="min-h-[280px] p-8 rounded-3xl glass-panel border border-gold-500/30 cursor-pointer flex flex-col justify-between shadow-2xl hover:border-gold-400 transition-all"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-mono text-gold-500">
                    {flipped ? 'GROUNDED ANSWER' : 'PROMPT (CLICK TO FLIP)'}
                  </span>
                  <CitationBadge
                    chapterNumber={currentCard.chapter_number}
                    pdfPage={currentCard.pdf_page}
                pageSupported={(currentCard as { grounding?: { page_supported?: boolean } }).grounding?.page_supported}
                    bookPage={currentCard.book_page}
                    onJumpToPage={onJumpToPage}
                  />
                </div>

                <div className="py-6 text-center">
                  <p className="font-display text-2xl md:text-3xl font-semibold text-slate-900 dark:text-ivory-50 leading-snug">
                    {flipped ? currentCard.back : currentCard.front}
                  </p>
                  {flipped && currentCard.evidence_quote && (
                    <p className="mt-4 text-xs italic text-slate-500 dark:text-slate-400 max-w-xl mx-auto">
                      Book: “{currentCard.evidence_quote}”
                    </p>
                  )}
                </div>

                <div className="flex items-center justify-between text-xs text-slate-400">
                  <span>
                    Interval: {currentCard.srs.interval_days}d · Reviews: {currentCard.srs.times_reviewed}
                  </span>
                  <span className="inline-flex items-center gap-1 text-gold-500">
                    <FlipHorizontal2 className="w-3.5 h-3.5" /> Flip
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-4 gap-2.5">
                {[
                  { label: 'Again', sub: '1d', q: 1, cls: 'border-rose-500/30 hover:bg-rose-500/15 text-rose-400' },
                  { label: 'Hard', sub: 'Soon', q: 3, cls: 'border-amber-500/30 hover:bg-amber-500/15 text-amber-400' },
                  { label: 'Good', sub: 'SM-2', q: 4, cls: 'border-emerald-500/30 hover:bg-emerald-500/15 text-emerald-400' },
                  { label: 'Easy', sub: 'Boost', q: 5, cls: 'border-sky-500/30 hover:bg-sky-500/15 text-sky-400' },
                ].map((btn) => (
                  <button
                    key={btn.label}
                    type="button"
                    onClick={() => handleGradeCard(btn.q)}
                    className={`p-3 rounded-xl glass-panel border text-center transition-all ${btn.cls}`}
                  >
                    <div className="text-xs font-bold">{btn.label}</div>
                    <div className="text-[10px] opacity-70 font-mono">{btn.sub}</div>
                  </button>
                ))}
              </div>
            </>
          ) : (
            <div className="p-8 rounded-2xl glass-panel text-center text-sm text-slate-400">
              No flashcards match the current filter.
            </div>
          )}
        </div>
      )}

      {tab === 'quizzes' && (
        <div className="max-w-2xl mx-auto space-y-5">
          {currentQuiz ? (
            <div className="p-6 md:p-8 rounded-3xl glass-panel space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-mono text-gold-500">
                  Question {quizIndex + 1} / {quizzes.length} · {currentQuiz.type.toUpperCase()} · {currentQuiz.difficulty}
                </span>
                <CitationBadge
                  chapterNumber={currentQuiz.chapter_number}
                  pdfPage={currentQuiz.pdf_page}
                pageSupported={(currentQuiz as { grounding?: { page_supported?: boolean } }).grounding?.page_supported}
                  bookPage={currentQuiz.book_page}
                  onJumpToPage={onJumpToPage}
                />
              </div>

              <h2 className="font-display text-2xl font-bold text-slate-900 dark:text-ivory-50 leading-snug">
                {currentQuiz.question}
              </h2>

              <div className="space-y-2.5">
                {currentQuiz.options.map((opt, idx) => {
                  const answered = quizResult !== null;
                  const isCorrectOpt = idx === currentQuiz.correct_index;
                  const isChosen = idx === selectedOpt;
                  let style = 'border-gold-500/20 hover:border-gold-400 bg-white/50 dark:bg-midnight-950/60';
                  if (answered) {
                    if (isCorrectOpt) style = 'border-emerald-500 bg-emerald-500/15 text-emerald-300';
                    else if (isChosen) style = 'border-rose-500 bg-rose-500/15 text-rose-300';
                  }
                  return (
                    <button
                      key={idx}
                      type="button"
                      disabled={answered}
                      onClick={() => handleSubmitQuiz(idx)}
                      className={`w-full text-left p-4 rounded-xl border text-sm transition-all flex items-center justify-between gap-3 ${style}`}
                    >
                      <span>{opt}</span>
                      {answered && isCorrectOpt && <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />}
                      {answered && isChosen && !isCorrectOpt && <XCircle className="w-4 h-4 text-rose-500 shrink-0" />}
                    </button>
                  );
                })}
              </div>

              {quizResult && (
                <div className="p-4 rounded-xl bg-gold-500/10 border border-gold-500/25 space-y-2">
                  <div className="text-xs font-bold text-gold-500">
                    {quizResult.is_correct ? 'Correct' : `Incorrect — the answer is option ${String.fromCharCode(65 + quizResult.correct_index)}`}
                  </div>
                  <p className="text-xs text-slate-700 dark:text-slate-200 leading-relaxed">
                    {quizResult.explanation}
                  </p>
                  {currentQuiz?.evidence_quote && (
                    <p className="text-xs italic text-slate-500 dark:text-slate-400">Book: “{currentQuiz.evidence_quote}”</p>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      setQuizResult(null);
                      setSelectedOpt(null);
                      setQuizIndex((prev) => (prev + 1 < quizzes.length ? prev + 1 : 0));
                    }}
                    className="mt-2 px-4 py-2 rounded-xl text-xs font-semibold bg-gold-500 text-midnight-950 inline-flex items-center gap-1.5"
                  >
                    Next Question <RotateCcw className="w-3.5 h-3.5" />
                  </button>
                </div>
              )}
            </div>
          ) : (
            <div className="p-8 rounded-2xl glass-panel text-center text-sm text-slate-400">
              No quiz questions match the current filter.
            </div>
          )}
        </div>
      )}

      {tab === 'analytics' && analytics && (
        <div className="space-y-6">
          <div className="grid sm:grid-cols-4 gap-4">
            <div className="p-5 rounded-2xl glass-panel">
              <div className="text-xs text-slate-400">Reviewed Flashcards</div>
              <div className="text-3xl font-display font-bold mt-1">
                {analytics.reviewed_flashcards} / {analytics.total_flashcards}
              </div>
            </div>
            <div className="p-5 rounded-2xl glass-panel">
              <div className="text-xs text-slate-400">Quiz Attempts</div>
              <div className="text-3xl font-display font-bold mt-1">{analytics.total_quiz_attempts}</div>
            </div>
            <div className="p-5 rounded-2xl glass-panel">
              <div className="text-xs text-slate-400">Overall Accuracy</div>
              <div className="text-3xl font-display font-bold text-emerald-500 mt-1">
                {analytics.quiz_accuracy_pct}%
              </div>
            </div>
            <div className="p-5 rounded-2xl glass-panel">
              <div className="text-xs text-slate-400">Weak Topics (&lt;75%)</div>
              <div className="text-3xl font-display font-bold text-amber-500 mt-1">
                {analytics.weak_topics.length}
              </div>
            </div>
          </div>

          {analytics.topic_breakdown.length > 0 ? (
            <div className="p-6 rounded-2xl glass-panel space-y-4">
              <h3 className="font-display text-xl font-bold">Topic Mastery Breakdown (%)</h3>
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={analytics.topic_breakdown}>
                    <XAxis dataKey="topic" tick={{ fill: '#94a3b8', fontSize: 11 }} />
                    <YAxis domain={[0, 100]} tick={{ fill: '#94a3b8', fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{ backgroundColor: '#0c1220', borderColor: '#dfb65f', borderRadius: 12 }}
                    />
                    <Bar dataKey="accuracy_pct" fill="#dfb65f" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          ) : (
            <div className="p-8 rounded-2xl glass-panel flex items-center gap-3 text-sm text-slate-400">
              <AlertCircle className="w-5 h-5 text-gold-500" />
              Complete a few flashcards or quiz questions to generate your personalized weak-topic mastery profile.
            </div>
          )}
        </div>
      )}
    </div>
  );
}
