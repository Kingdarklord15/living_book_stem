import { useState } from 'react';
import { BookmarkPlus, CheckCircle2, FlaskConical, GitCompareArrows, Search } from 'lucide-react';
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { API_DEBUG, api } from '../api/client';
import type { BookManifest } from '../types/book';
import { CitationBadge } from '../components/CitationBadge';
import { EvidencePanel } from '../components/EvidencePanel';

interface ResearchModeProps {
  manifest: BookManifest;
  onJumpToPage: (pdfPage: number) => void;
}

// Stage trace for diagnosing a non-responding feature. Enable in the browser console with
//   localStorage.setItem('living-book-debug', '1')
// then reload. Errors are always logged, debug or not.
function trace(stage: string, detail?: unknown) {
  if (API_DEBUG) console.info(`[living-book] ${stage}`, detail ?? '');
}

export function ResearchMode({ manifest, onJumpToPage }: ResearchModeProps) {
  const [mode, setMode] = useState<'compare' | 'theme'>('compare');
  const [topic, setTopic] = useState('');
  const [selectedChapters, setSelectedChapters] = useState<string[]>(['ch-1', 'ch-2', 'ch-3']);
  const [themeQuery, setThemeQuery] = useState('');

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [compareResult, setCompareResult] = useState<any | null>(null);
  const [themeResult, setThemeResult] = useState<any | null>(null);
  const [savedFlag, setSavedFlag] = useState(false);

  const chapters = manifest.chapters.filter((c) => c.number !== null);

  const toggleChapter = (cid: string) => {
    setSelectedChapters((prev) =>
      prev.includes(cid) ? prev.filter((x) => x !== cid) : prev.length < 4 ? [...prev, cid] : prev
    );
  };

  const runCompare = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    // Previously these guards returned silently, so a click with an empty box or one chapter
    // selected looked identical to a broken button.
    if (!topic.trim()) {
      setError('Enter a research question or concept to compare.');
      return;
    }
    if (selectedChapters.length < 2) {
      setError('Select at least two chapters to compare.');
      return;
    }
    trace('Compare: click received', { topic: topic.trim(), chapter_ids: selectedChapters });
    setLoading(true);
    setSavedFlag(false);
    try {
      const res = await api.compareChapters(topic.trim(), selectedChapters);
      trace('Compare: response received', {
        has_sufficient_evidence: res?.has_sufficient_evidence,
        perspectives: res?.chapter_perspectives?.length ?? 0,
        citations: res?.citations?.length ?? 0,
        evidence_passages: res?.evidence_passages?.length ?? 0,
        model_used: res?.model_used,
      });
      setCompareResult(res);
      trace('Compare: rendering complete');
    } catch (err: any) {
      setError(`Comparison failed: ${err?.message || 'backend unavailable'}`);
      console.error('[living-book] Compare Chapters failed', err);
    } finally {
      setLoading(false);
    }
  };

  const runTheme = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    if (!themeQuery.trim()) {
      setError('Enter a theme to investigate across the book.');
      return;
    }
    trace('Theme: click received', { theme: themeQuery.trim() });
    setLoading(true);
    setSavedFlag(false);
    try {
      const res = await api.investigateTheme(themeQuery.trim());
      trace('Theme: response received', {
        has_sufficient_evidence: res?.has_sufficient_evidence,
        threads: res?.recurring_threads?.length ?? 0,
        chapters: res?.chapter_distribution?.length ?? 0,
        evidence_passages: res?.evidence_passages?.length ?? 0,
        model_used: res?.model_used,
      });
      setThemeResult(res);
      trace('Theme: rendering complete');
    } catch (err: any) {
      setError(`Investigation failed: ${err?.message || 'backend unavailable'}`);
      console.error('[living-book] Theme Investigator failed', err);
    } finally {
      setLoading(false);
    }
  };

  const saveResearchNote = async (title: string, content: string) => {
    try {
      await api.createNote({
        title,
        content,
        tags: ['research-mode'],
        note_type: 'research_note',
      });
      setSavedFlag(true);
    } catch (err: any) {
      setError(`Saving the research note failed: ${err?.message || 'backend unavailable'}`);
    }
  };

  return (
    <div className="max-w-6xl mx-auto px-5 py-8 space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gold-500/15 border border-gold-500/30 flex items-center justify-center">
            <FlaskConical className="w-5 h-5 text-gold-500" />
          </div>
          <div>
            <h1 className="font-display text-3xl font-bold text-slate-900 dark:text-ivory-50">
              Research Mode
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Cross-Chapter Investigation · Supporting Evidence · Differences &amp; Contradictions
            </p>
          </div>
        </div>

        <div className="inline-flex rounded-2xl p-1 glass-panel">
          <button
            type="button"
            onClick={() => {
              setMode('compare');
              setError('');
            }}
            className={`px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-2 ${
              mode === 'compare' ? 'bg-gold-500 text-midnight-950' : 'text-slate-600 dark:text-slate-300'
            }`}
          >
            <GitCompareArrows className="w-3.5 h-3.5" />
            Compare Chapters
          </button>
          <button
            type="button"
            onClick={() => {
              setMode('theme');
              setError('');
            }}
            className={`px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-2 ${
              mode === 'theme' ? 'bg-gold-500 text-midnight-950' : 'text-slate-600 dark:text-slate-300'
            }`}
          >
            <Search className="w-3.5 h-3.5" />
            Theme Investigator
          </button>
        </div>
      </header>

      {error && (
        <div role="alert" className="p-3 rounded-xl text-xs bg-red-500/10 border border-red-500/30 text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      {mode === 'compare' ? (
        <div className="space-y-6">
          <form onSubmit={runCompare} className="p-6 rounded-2xl glass-panel space-y-4">
            <div>
              <label className="text-xs font-mono uppercase text-gold-500 block mb-2">
                1. Research Question or Concept to Compare
              </label>
              <input
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                className="w-full px-4 py-2.5 rounded-xl text-sm bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
                placeholder="e.g. Spatial resolution limits and lens aberration correction"
              />
            </div>

            <div>
              <label className="text-xs font-mono uppercase text-gold-500 block mb-2">
                2. Select 2–4 Chapters ({selectedChapters.length} selected)
              </label>
              <div className="flex flex-wrap gap-1.5">
                {chapters.map((c) => {
                  const active = selectedChapters.includes(c.id);
                  return (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => toggleChapter(c.id)}
                      className={`px-2.5 py-1.5 rounded-lg text-xs border transition-all ${
                        active
                          ? 'bg-gold-500 text-midnight-950 border-gold-400 font-semibold'
                          : 'border-gold-500/20 text-slate-600 dark:text-slate-300 hover:border-gold-400'
                      }`}
                    >
                      Ch.{c.number}: {c.title.slice(0, 26)}
                    </button>
                  );
                })}
              </div>
            </div>

            <button
              type="submit"
              disabled={loading || selectedChapters.length < 2}
              className="px-5 py-2.5 rounded-xl text-xs font-semibold bg-gradient-to-r from-gold-500 to-gold-400 text-midnight-950 disabled:opacity-40"
            >
              {loading ? 'Analyzing Chapters & Verifying Citations...' : 'Run Cross-Chapter Comparison'}
            </button>
          </form>

          {compareResult && (
            <div className="p-6 rounded-2xl glass-panel space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-display text-2xl font-bold">Cross-Chapter Synthesis</h2>
                <button
                  type="button"
                  disabled={savedFlag}
                  onClick={() =>
                    saveResearchNote(
                      `Comparison: ${compareResult.topic}`,
                      `${compareResult.synthesis}\n\nDifferences:\n- ${(compareResult.differences_or_tensions || []).join('\n- ')}`
                    )
                  }
                  className="px-3 py-1.5 rounded-lg text-xs font-semibold border border-gold-500/30 text-gold-500 inline-flex items-center gap-1.5"
                >
                  {savedFlag ? <CheckCircle2 className="w-3.5 h-3.5" /> : <BookmarkPlus className="w-3.5 h-3.5" />}
                  {savedFlag ? 'Saved to My Library' : 'Save Structured Note'}
                </button>
              </div>

              {compareResult.has_sufficient_evidence === false && (
                <div className="p-3 rounded-xl text-xs bg-amber-500/10 border border-amber-500/30 text-amber-700 dark:text-amber-300">
                  {compareResult.llm_unavailable
                    ? 'No synthesis was generated. The retrieved textbook passages are shown below unchanged.'
                    : 'The selected chapters did not yield enough evidence for this comparison. Try different chapters or a broader question.'}
                </div>
              )}

              <p className="text-sm text-slate-700 dark:text-slate-200 leading-relaxed">
                {compareResult.synthesis}
              </p>

              {compareResult.chapter_perspectives?.length > 0 && (
                <div className="grid md:grid-cols-2 gap-4">
                  {compareResult.chapter_perspectives.map((cp: any, i: number) => (
                    <div key={i} className="p-4 rounded-xl bg-white/50 dark:bg-midnight-950/50 border border-gold-500/20 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-bold text-gold-500">
                          Ch.{cp.chapter_number || cp.chapter_id}
                        </span>
                        {cp.pdf_page && (
                          <CitationBadge
                            chapterNumber={cp.chapter_number}
                            pdfPage={cp.pdf_page}
                            bookPage={cp.book_page}
                            onJumpToPage={onJumpToPage}
                          />
                        )}
                      </div>
                      <p className="text-xs font-medium">{cp.focus}</p>
                      {cp.verbatim_quote && (
                        <p className="text-[11px] italic text-slate-500 dark:text-slate-400">Book: “{cp.verbatim_quote}”</p>
                      )}
                      {cp.evidence_verified === false && (
                        <p className="text-[11px] text-amber-600 dark:text-amber-400">
                          The model cited a passage that was not among the retrieved evidence; no page is shown.
                        </p>
                      )}
                      <ul className="list-disc pl-4 text-xs text-slate-600 dark:text-slate-300 space-y-1">
                        {(cp.key_findings || []).map((kf: string, k: number) => (
                          <li key={k}>{kf}</li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              )}

              {compareResult.differences_or_tensions?.length > 0 && (
                <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/25 space-y-1.5">
                  <div className="text-xs font-bold text-amber-500">Distinct Regimes, Assumptions &amp; Tensions</div>
                  <ul className="list-disc pl-4 text-xs text-slate-700 dark:text-slate-200 space-y-1">
                    {compareResult.differences_or_tensions.map((d: string, i: number) => (
                      <li key={i}>{d}</li>
                    ))}
                  </ul>
                </div>
              )}

              <EvidencePanel
                evidencePassages={compareResult.evidence_passages || []}
                onJumpToPage={onJumpToPage}
              />
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-6">
          <form onSubmit={runTheme} className="p-6 rounded-2xl glass-panel flex flex-wrap gap-3">
            <input
              value={themeQuery}
              onChange={(e) => setThemeQuery(e.target.value)}
              className="flex-1 min-w-[260px] px-4 py-2.5 rounded-xl text-sm bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
              placeholder="e.g. Thermal diffuse scattering and incoherent Z-contrast imaging"
            />
            <button
              type="submit"
              disabled={loading}
              className="px-5 py-2.5 rounded-xl text-xs font-semibold bg-gradient-to-r from-gold-500 to-gold-400 text-midnight-950"
            >
              {loading ? 'Investigating...' : 'Investigate Across Book'}
            </button>
          </form>

          {themeResult && (
            <div className="p-6 rounded-2xl glass-panel space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-display text-2xl font-bold">Theme Investigation: {themeResult.theme}</h2>
                <button
                  type="button"
                  disabled={savedFlag}
                  onClick={() =>
                    saveResearchNote(
                      `Theme Note: ${themeResult.theme}`,
                      `${themeResult.executive_finding}\n\nThreads:\n- ${(themeResult.recurring_threads || []).join('\n- ')}`
                    )
                  }
                  className="px-3 py-1.5 rounded-lg text-xs font-semibold border border-gold-500/30 text-gold-500 inline-flex items-center gap-1.5"
                >
                  {savedFlag ? <CheckCircle2 className="w-3.5 h-3.5" /> : <BookmarkPlus className="w-3.5 h-3.5" />}
                  {savedFlag ? 'Saved' : 'Save Research Note'}
                </button>
              </div>

              {themeResult.has_sufficient_evidence === false && (
                <div className="p-3 rounded-xl text-xs bg-amber-500/10 border border-amber-500/30 text-amber-700 dark:text-amber-300">
                  {themeResult.llm_unavailable
                    ? 'No synthesis was generated. The retrieved textbook passages are shown below unchanged.'
                    : 'The book did not yield enough evidence for this theme. Try different wording or a broader theme.'}
                </div>
              )}

              <p className="text-sm text-slate-700 dark:text-slate-200 leading-relaxed">
                {themeResult.executive_finding}
              </p>

              {themeResult.chapter_distribution?.length > 0 && (
                <div className="h-56 p-4 rounded-xl bg-white/40 dark:bg-midnight-950/40 border border-gold-500/15">
                  <div className="text-xs font-mono text-gold-500 mb-2">Evidence Density by Chapter</div>
                  <ResponsiveContainer width="100%" height="85%">
                    <BarChart
                      data={themeResult.chapter_distribution.map((d: any) => ({
                        name: `Ch.${d.chapter_number}`,
                        hits: d.hits,
                      }))}
                    >
                      <XAxis dataKey="name" tick={{ fill: '#94a3b8', fontSize: 11 }} />
                      <YAxis allowDecimals={false} tick={{ fill: '#94a3b8', fontSize: 11 }} />
                      <Tooltip contentStyle={{ backgroundColor: '#0c1220', borderColor: '#dfb65f' }} />
                      <Bar dataKey="hits" fill="#dfb65f" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}

              {themeResult.recurring_threads?.length > 0 && (
                <ul className="list-disc pl-5 text-sm text-slate-700 dark:text-slate-200 space-y-1.5">
                  {themeResult.recurring_threads.map((t: string, i: number) => (
                    <li key={i}>{t}</li>
                  ))}
                </ul>
              )}

              {/* The backend already returned these; the UI had nowhere to show them. */}
              {themeResult.contradictions_or_limits?.length > 0 && (
                <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/25 space-y-1.5">
                  <div className="text-xs font-bold text-amber-500">Contradictions &amp; Stated Limits</div>
                  <ul className="list-disc pl-4 text-xs text-slate-700 dark:text-slate-200 space-y-1">
                    {themeResult.contradictions_or_limits.map((c: string, i: number) => (
                      <li key={i}>{c}</li>
                    ))}
                  </ul>
                </div>
              )}

              <EvidencePanel
                evidencePassages={themeResult.evidence_passages || []}
                onJumpToPage={onJumpToPage}
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
