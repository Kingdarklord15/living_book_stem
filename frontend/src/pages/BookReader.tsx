import { useEffect, useState } from 'react';
import {
  Bookmark,
  BookmarkCheck,
  BrainCircuit,
  ChevronLeft,
  ChevronRight,
  Eye,
  FileText,
  Highlighter,
  Image as ImageIcon,
  ListTree,
  MessageSquarePlus,
  Quote,
  Search,
  Sparkles,
  StickyNote,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  AskResponse,
  BookManifest,
  BookPage,
  BookmarkItem,
  ChapterIntelligence,
  HighlightItem,
} from '../types/book';
import { CitationBadge } from '../components/CitationBadge';
import { EvidencePanel } from '../components/EvidencePanel';

interface BookReaderProps {
  manifest: BookManifest;
  currentPdfPage: number;
  onChangePage: (pdfPage: number, chapterId: string) => void;
  chapterIntelList: ChapterIntelligence[];
  initialTab?: 'read' | 'intelligence';
}

export function BookReader({
  manifest,
  currentPdfPage,
  onChangePage,
  chapterIntelList,
  initialTab = 'read',
}: BookReaderProps) {
  const [pageData, setPageData] = useState<BookPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [viewMode, setViewMode] = useState<'editorial' | 'original'>('editorial');
  const [activeTab, setActiveTab] = useState<'read' | 'intelligence'>(initialTab);
  // TOC starts open only on wide screens; on phones/tablets it overlays the page instead of
  // squeezing the reading column (it used to leave ~87px for text at 375px width).
  const isWide = () => typeof window !== 'undefined' && window.innerWidth >= 1024;
  const [tocOpen, setTocOpen] = useState(isWide);
  // Notes & passage-AI panel: always visible on xl screens, a toggleable bottom sheet below that.
  const [panelOpen, setPanelOpen] = useState(false);
  const closeTocIfNarrow = () => {
    if (!isWide()) setTocOpen(false);
  };

  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState<any[] | null>(null);
  const [searching, setSearching] = useState(false);

  const [bookmarks, setBookmarks] = useState<BookmarkItem[]>([]);
  const [highlights, setHighlights] = useState<HighlightItem[]>([]);
  const [noteTitle, setNoteTitle] = useState('');
  const [noteContent, setNoteContent] = useState('');
  const [noteSavedMsg, setNoteSavedMsg] = useState('');

  const [selectedParagraph, setSelectedParagraph] = useState<{ index: number; text: string } | null>(null);
  const [aiQuestion, setAiQuestion] = useState('');
  const [aiResponse, setAiResponse] = useState<AskResponse | null>(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [revealedAnswers, setRevealedAnswers] = useState<Record<number, boolean>>({});
  const [zoom, setZoom] = useState(1);
  const [pageError, setPageError] = useState('');
  const [actionError, setActionError] = useState('');
  const [gotoValue, setGotoValue] = useState('');
  const totalPages = manifest.stats.total_pdf_pages;

  useEffect(() => {
    setActiveTab(initialTab);
  }, [initialTab]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setPageError('');
    setSelectedParagraph(null);
    setAiResponse(null);
    api
      .getPage(currentPdfPage)
      .then((data) => {
        if (!cancelled) {
          setPageData(data);
          onChangePage(data.pdf_page, data.chapter_id);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setPageData(null);
          setPageError(`Could not load PDF page ${currentPdfPage}: ${err?.message || 'backend unavailable'}`);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    api.getHighlights(currentPdfPage).then((h) => !cancelled && setHighlights(h)).catch(() => {});
    api.getBookmarks().then((b) => !cancelled && setBookmarks(b)).catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [currentPdfPage]);

  const isBookmarked = bookmarks.some((b) => b.pdf_page === currentPdfPage);

  const toggleBookmark = async () => {
    if (!pageData) return;
    setActionError('');
    try {
    if (isBookmarked) {
      await api.deleteBookmark(currentPdfPage);
      setBookmarks((prev) => prev.filter((b) => b.pdf_page !== currentPdfPage));
    } else {
      const created = await api.addBookmark({
        pdf_page: pageData.pdf_page,
        book_page: pageData.book_page,
        chapter_id: pageData.chapter_id,
        chapter_title: pageData.chapter_title,
        label: pageData.section || pageData.chapter_title,
      });
      setBookmarks((prev) => [...prev, created]);
    }
    } catch (err: any) {
      setActionError(`Bookmark failed: ${err?.message || 'backend unavailable'}`);
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (searchQuery.trim().length < 2) return;
    setSearching(true);
    setActionError('');
    try {
      const res = await api.searchBook(searchQuery.trim());
      setSearchResults(res.results);
    } catch (err: any) {
      setSearchResults([]);
      setActionError(`Search failed: ${err?.message || 'backend unavailable'}`);
    } finally {
      setSearching(false);
    }
  };

  const handleHighlightParagraph = async (index: number, text: string) => {
    if (!pageData) return;
    try {
    const h = await api.createHighlight({
      pdf_page: pageData.pdf_page,
      book_page: pageData.book_page,
      chapter_id: pageData.chapter_id,
      paragraph_index: index,
      text_excerpt: text.slice(0, 600),
      color: 'gold',
    });
    setHighlights((prev) => [h, ...prev]);
    } catch (err: any) {
      setActionError(`Highlight failed: ${err?.message || 'backend unavailable'}`);
    }
  };

  const runPassageAI = async (action: 'explain' | 'summarize' | 'simplify' | 'custom', customQ?: string) => {
    if (!pageData || !selectedParagraph) return;
    setAiLoading(true);
    try {
      const res =
        action === 'custom' && customQ
          ? await api.askAI({
              question: customQ,
              chapter_id: pageData.chapter_id,
              selected_passage: selectedParagraph.text,
            })
          : await api.passageAction({
              passage: selectedParagraph.text,
              pdf_page: pageData.pdf_page,
              chapter_id: pageData.chapter_id,
              action,
            });
      setAiResponse(res);
    } catch (err: any) {
      setActionError(`AI request failed: ${err?.message || 'backend unavailable'}`);
    } finally {
      setAiLoading(false);
    }
  };

  const savePageNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pageData || !noteContent.trim()) return;
    try {
    await api.createNote({
      title: noteTitle.trim() || `Note on PDF p.${pageData.pdf_page}`,
      content: noteContent.trim(),
      chapter_id: pageData.chapter_id,
      pdf_page: pageData.pdf_page,
      book_page: pageData.book_page,
      note_type: 'reading_note',
    });
    setNoteTitle('');
    setNoteContent('');
    setNoteSavedMsg('Saved to My Library');
    } catch (err: any) {
      setNoteSavedMsg(`Save failed: ${err?.message || 'backend unavailable'}`);
    }
    setTimeout(() => setNoteSavedMsg(''), 3500);
  };

  const currentChapterIntel = chapterIntelList.find((c) => c.chapter_id === pageData?.chapter_id);

  return (
    <div className="h-[calc(100vh-3.5rem)] lg:h-screen flex flex-col">
      {/* Top Reader Bar */}
      <header className="px-4 md:px-6 py-3 border-b border-gold-500/15 glass-panel flex flex-wrap items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => setTocOpen((o) => !o)}
            className="p-2 rounded-lg border border-gold-500/20 hover:border-gold-400 text-slate-600 dark:text-ivory-100"
            title="Toggle Table of Contents"
          >
            <ListTree className="w-4 h-4" />
          </button>
          <div>
            <div className="text-xs font-mono text-gold-600 dark:text-gold-400">
              {pageData?.chapter_number != null ? `Chapter ${pageData.chapter_number}` : pageData?.chapter_title || 'Book'}
              {pageData?.section ? ` · ${pageData.section}` : ''}
            </div>
            <div className="text-sm font-semibold text-slate-900 dark:text-ivory-50 truncate max-w-md">
              {pageData?.chapter_title || 'Loading...'}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-xl p-0.5 bg-slate-200/70 dark:bg-midnight-950/70 border border-gold-500/20">
            <button
              type="button"
              onClick={() => setActiveTab('read')}
              className={`px-3 py-1 rounded-lg text-xs font-semibold transition-all ${
                activeTab === 'read' ? 'bg-gold-500 text-midnight-950' : 'text-slate-600 dark:text-slate-300'
              }`}
            >
              Book Reader
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('intelligence')}
              className={`px-3 py-1 rounded-lg text-xs font-semibold transition-all flex items-center gap-1 ${
                activeTab === 'intelligence' ? 'bg-gold-500 text-midnight-950' : 'text-slate-600 dark:text-slate-300'
              }`}
            >
              <BrainCircuit className="w-3.5 h-3.5" />
              Chapter Intelligence
            </button>
          </div>

          {activeTab === 'read' && (
            <>
              <div className="inline-flex rounded-xl p-0.5 bg-slate-200/70 dark:bg-midnight-950/70 border border-gold-500/20">
                <button
                  type="button"
                  onClick={() => setViewMode('editorial')}
                  className={`px-2.5 py-1 rounded-lg text-xs font-medium flex items-center gap-1 ${
                    viewMode === 'editorial' ? 'bg-white dark:bg-midnight-800 text-gold-600 dark:text-gold-300 shadow-sm' : 'text-slate-500'
                  }`}
                >
                  <FileText className="w-3.5 h-3.5" /> Clean Text
                </button>
                <button
                  type="button"
                  onClick={() => setViewMode('original')}
                  className={`px-2.5 py-1 rounded-lg text-xs font-medium flex items-center gap-1 ${
                    viewMode === 'original' ? 'bg-white dark:bg-midnight-800 text-gold-600 dark:text-gold-300 shadow-sm' : 'text-slate-500'
                  }`}
                >
                  <Eye className="w-3.5 h-3.5" /> Original PDF
                </button>
              </div>

              <div className="flex items-center gap-1 border border-gold-500/25 rounded-xl px-2 py-1 bg-white/60 dark:bg-midnight-900/60">
                <button
                  type="button"
                  disabled={currentPdfPage <= 1}
                  onClick={() => onChangePage(Math.max(1, currentPdfPage - 1), pageData?.chapter_id || 'ch-1')}
                  className="p-1 rounded hover:bg-gold-500/15 disabled:opacity-30"
                  aria-label="Previous page"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const n = parseInt(gotoValue, 10);
                    if (Number.isFinite(n) && n >= 1 && n <= totalPages) onChangePage(n, pageData?.chapter_id || 'ch-1');
                    setGotoValue('');
                  }}
                >
                  <input
                    value={gotoValue}
                    onChange={(e) => setGotoValue(e.target.value.replace(/[^0-9]/g, ''))}
                    placeholder="Go"
                    aria-label="Go to PDF page"
                    inputMode="numeric"
                    className="w-10 px-1 py-0.5 rounded text-xs font-mono bg-transparent border border-gold-500/20 focus:border-gold-400 outline-none"
                  />
                </form>
                <span className="text-xs font-mono px-1.5">
                  PDF {currentPdfPage}/{totalPages}
                  {pageData && !pageData.book_page.startsWith('fm-') ? ` · Bk ${pageData.book_page}` : ''}
                </span>
                <button
                  type="button"
                  disabled={currentPdfPage >= totalPages}
                  onClick={() => onChangePage(Math.min(totalPages, currentPdfPage + 1), pageData?.chapter_id || 'ch-1')}
                  className="p-1 rounded hover:bg-gold-500/15 disabled:opacity-30"
                >
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>

              <button
                type="button"
                onClick={toggleBookmark}
                className={`p-2 rounded-xl border transition-all ${
                  isBookmarked
                    ? 'bg-gold-500/20 border-gold-400 text-gold-500'
                    : 'border-gold-500/20 text-slate-500 hover:border-gold-400'
                }`}
                title="Bookmark this page"
              >
                {isBookmarked ? <BookmarkCheck className="w-4 h-4" /> : <Bookmark className="w-4 h-4" />}
              </button>
            </>
          )}
        </div>
      </header>

      {(pageError || actionError) && (
        <div role="alert" className="px-4 md:px-6 py-2 text-xs bg-red-500/10 border-b border-red-500/30 text-red-700 dark:text-red-300 flex justify-between gap-3">
          <span>{pageError || actionError}</span>
          {actionError && (
            <button type="button" onClick={() => setActionError('')} className="underline">
              Dismiss
            </button>
          )}
        </div>
      )}

      {/* Main Split Workspace */}
      <div className="relative flex-1 flex min-h-0 overflow-hidden">
        {/* Left TOC & Search Drawer (overlay below lg) */}
        {tocOpen && (
          <aside className="absolute lg:static inset-y-0 left-0 z-30 lg:z-auto w-72 max-w-[85vw] shrink-0 border-r border-gold-500/15 bg-ivory-50 dark:bg-midnight-900 lg:bg-ivory-50/70 lg:dark:bg-midnight-900/60 shadow-2xl lg:shadow-none flex flex-col min-h-0">
            <form onSubmit={handleSearch} className="p-3 border-b border-gold-500/15">
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
                <input
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search entire book..."
                  className="w-full pl-8 pr-8 py-1.5 rounded-lg text-xs bg-white dark:bg-midnight-950 border border-gold-500/20 focus:border-gold-400 outline-none"
                />
                {searchResults && (
                  <button
                    type="button"
                    onClick={() => {
                      setSearchResults(null);
                      setSearchQuery('');
                    }}
                    className="absolute right-2.5 top-2 text-slate-400 hover:text-slate-200"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            </form>

            <div className="flex-1 overflow-y-auto p-3 space-y-2">
              {searchResults ? (
                <div className="space-y-2">
                  <div className="text-[11px] font-mono text-gold-600 dark:text-gold-400">
                    {searching ? 'Searching...' : `${searchResults.length} matching pages`}
                  </div>
                  {searchResults.map((r, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() => {
                        setActiveTab('read');
                        onChangePage(r.pdf_page, r.chapter_id);
                        closeTocIfNarrow();
                      }}
                      className="w-full text-left p-2.5 rounded-xl bg-white/70 dark:bg-midnight-850/70 border border-gold-500/15 hover:border-gold-400 space-y-1"
                    >
                      <div className="flex justify-between text-[11px] font-mono text-gold-600 dark:text-gold-300">
                        <span>{r.chapter_number ? `Ch.${r.chapter_number}` : r.chapter_title}</span>
                        <span>PDF p.{r.pdf_page}</span>
                      </div>
                      <p className="text-[11px] text-slate-600 dark:text-slate-300 line-clamp-3">
                        {r.snippet}
                      </p>
                    </button>
                  ))}
                </div>
              ) : (
                manifest.chapters.map((ch) => {
                  const isCurrent = pageData?.chapter_id === ch.id;
                  return (
                    <div key={ch.id} className="space-y-1">
                      <button
                        type="button"
                        onClick={() => {
                          onChangePage(ch.pdf_start_page, ch.id);
                          closeTocIfNarrow();
                        }}
                        className={`w-full text-left px-3 py-2 rounded-xl text-xs transition-all ${
                          isCurrent
                            ? 'bg-gold-500/15 text-slate-900 dark:text-gold-300 border border-gold-500/30 font-semibold'
                            : 'text-slate-600 dark:text-slate-300 hover:bg-gold-500/10'
                        }`}
                      >
                        <div className="flex justify-between items-center gap-1">
                          <span className="truncate">
                            {ch.number !== null ? `${ch.number}. ${ch.title}` : ch.title}
                          </span>
                          <span className="font-mono text-[10px] opacity-60 shrink-0">p.{ch.pdf_start_page}</span>
                        </div>
                      </button>

                      {isCurrent && ch.sections.length > 0 && (
                        <div className="pl-3 space-y-0.5 border-l border-gold-500/20 ml-3">
                          {ch.sections.map((s, idx) => (
                            <button
                              key={idx}
                              type="button"
                              onClick={() => {
                                setActiveTab('read');
                                onChangePage(s.pdf_page, ch.id);
                                closeTocIfNarrow();
                              }}
                              className="w-full text-left px-2 py-1 rounded text-[11px] text-slate-500 dark:text-slate-400 hover:text-gold-400 flex justify-between gap-2"
                            >
                              <span className="truncate">{s.title}</span>
                              <span className="font-mono text-[10px] opacity-60">{s.pdf_page}</span>
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          </aside>
        )}

        {/* Center Reading / Chapter Intelligence Canvas */}
        <main className="flex-1 overflow-y-auto px-5 md:px-10 py-8">
          {activeTab === 'intelligence' ? (
            currentChapterIntel ? (
              <div className="max-w-4xl mx-auto space-y-6">
                <div className="p-6 rounded-2xl glass-panel space-y-3">
                  <div className="text-xs font-mono text-gold-600 dark:text-gold-400">
                    CHAPTER {currentChapterIntel.chapter_number} INTELLIGENCE DOSSIER · {currentChapterIntel.authors}
                  </div>
                  <h2 className="font-display text-3xl font-bold text-slate-900 dark:text-ivory-50">
                    {currentChapterIntel.title}
                  </h2>
                  <p className="text-sm md:text-base text-slate-700 dark:text-slate-200 leading-relaxed">
                    {currentChapterIntel.executive_summary}
                  </p>
                </div>

                <div className="grid md:grid-cols-2 gap-4">
                  <div className="p-5 rounded-2xl glass-panel space-y-3">
                    <h3 className="font-display text-xl font-bold text-gold-600 dark:text-gold-300">
                      Important Concepts
                    </h3>
                    <div className="space-y-3">
                      {currentChapterIntel.important_concepts.map((c, i) => (
                        <div key={i} className="p-3 rounded-xl bg-white/50 dark:bg-midnight-950/50 border border-gold-500/15 space-y-1">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-sm font-semibold">{c.name}</span>
                            <CitationBadge
                              chapterNumber={currentChapterIntel.chapter_number}
                              pdfPage={c.pdf_page}
                pageSupported={(c as { grounding?: { page_supported?: boolean } }).grounding?.page_supported}
                              bookPage={c.book_page}
                              onJumpToPage={(p) => {
                                setActiveTab('read');
                                onChangePage(p, currentChapterIntel.chapter_id);
                              }}
                            />
                          </div>
                          <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">{c.explanation}</p>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="p-5 rounded-2xl glass-panel space-y-3">
                    <h3 className="font-display text-xl font-bold text-gold-600 dark:text-gold-300">
                      Key Arguments &amp; Definitions
                    </h3>
                    <div className="space-y-2.5">
                      {currentChapterIntel.key_arguments.map((a, i) => (
                        <div key={i} className="p-3 rounded-xl bg-white/50 dark:bg-midnight-950/50 border border-gold-500/15 space-y-1">
                          <p className="text-xs text-slate-700 dark:text-slate-200">{a.argument}</p>
                          <CitationBadge
                            chapterNumber={currentChapterIntel.chapter_number}
                            pdfPage={a.pdf_page}
                pageSupported={(a as { grounding?: { page_supported?: boolean } }).grounding?.page_supported}
                            bookPage={a.book_page}
                            onJumpToPage={(p) => {
                              setActiveTab('read');
                              onChangePage(p, currentChapterIntel.chapter_id);
                            }}
                          />
                        </div>
                      ))}
                      {currentChapterIntel.important_definitions.map((d, i) => (
                        <div key={i} className="p-3 rounded-xl bg-gold-500/5 border border-gold-500/20 space-y-1">
                          <div className="flex justify-between items-center gap-2">
                            <span className="text-xs font-bold text-gold-600 dark:text-gold-300">{d.term}</span>
                            <CitationBadge
                              chapterNumber={currentChapterIntel.chapter_number}
                              pdfPage={d.pdf_page}
                pageSupported={(d as { grounding?: { page_supported?: boolean } }).grounding?.page_supported}
                              bookPage={d.book_page}
                              onJumpToPage={(p) => {
                                setActiveTab('read');
                                onChangePage(p, currentChapterIntel.chapter_id);
                              }}
                            />
                          </div>
                          <p className="text-xs text-slate-600 dark:text-slate-300">{d.definition}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>

                <div className="grid md:grid-cols-2 gap-4">
                  <div className="p-5 rounded-2xl glass-panel space-y-3">
                    <h3 className="font-display text-xl font-bold text-gold-600 dark:text-gold-300">
                      Examples &amp; Applications
                    </h3>
                    {currentChapterIntel.examples_and_applications.map((ex, i) => (
                      <div key={i} className="p-3 rounded-xl bg-white/50 dark:bg-midnight-950/50 border border-gold-500/15 space-y-1">
                        <div className="flex justify-between items-center gap-2">
                          <span className="text-xs font-semibold">{ex.title}</span>
                          <CitationBadge
                            chapterNumber={currentChapterIntel.chapter_number}
                            pdfPage={ex.pdf_page}
                pageSupported={(ex as { grounding?: { page_supported?: boolean } }).grounding?.page_supported}
                            bookPage={ex.book_page}
                            onJumpToPage={(p) => {
                              setActiveTab('read');
                              onChangePage(p, currentChapterIntel.chapter_id);
                            }}
                          />
                        </div>
                        <p className="text-xs text-slate-600 dark:text-slate-300">{ex.detail}</p>
                      </div>
                    ))}
                  </div>

                  <div className="p-5 rounded-2xl glass-panel space-y-3">
                    <h3 className="font-display text-xl font-bold text-gold-600 dark:text-gold-300">
                      Verbatim Quotations &amp; Cross-Chapter Links
                    </h3>
                    {currentChapterIntel.important_quotations.map((q, i) => (
                      <div key={i} className="p-3 rounded-xl bg-gold-500/5 border border-gold-500/20 space-y-1.5">
                        <div className="flex gap-2 items-start text-xs italic text-slate-700 dark:text-ivory-100">
                          <Quote className="w-3.5 h-3.5 text-gold-500 shrink-0 mt-0.5" />
                          <span>“{q.quote}”</span>
                        </div>
                        <div className="flex justify-between items-center gap-2">
                          <span className="text-[11px] text-slate-500">{q.context}</span>
                          <CitationBadge
                            chapterNumber={currentChapterIntel.chapter_number}
                            pdfPage={q.pdf_page}
                pageSupported={(q as { grounding?: { page_supported?: boolean } }).grounding?.page_supported}
                            bookPage={q.book_page}
                            onJumpToPage={(p) => {
                              setActiveTab('read');
                              onChangePage(p, currentChapterIntel.chapter_id);
                            }}
                          />
                        </div>
                      </div>
                    ))}
                    <div className="pt-2 space-y-1.5">
                      {currentChapterIntel.connections_to_other_chapters.map((conn, i) => (
                        <div key={i} className="text-xs flex items-center justify-between gap-2 p-2 rounded-lg bg-white/40 dark:bg-midnight-950/40">
                          <span>
                            <strong className="text-gold-500">→ Ch.{conn.target_chapter_number}:</strong> {conn.relationship}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>

                <div className="p-5 rounded-2xl glass-panel space-y-3">
                  <h3 className="font-display text-xl font-bold text-gold-600 dark:text-gold-300">
                    5 Intelligent Questions to Test Understanding
                  </h3>
                  <div className="space-y-3">
                    {currentChapterIntel.study_questions.map((sq, i) => (
                      <div key={i} className="p-4 rounded-xl bg-white/50 dark:bg-midnight-950/50 border border-gold-500/15 space-y-2">
                        <div className="flex flex-wrap justify-between items-center gap-2">
                          <span className="text-sm font-semibold">
                            {i + 1}. {sq.question}
                          </span>
                          <div className="flex items-center gap-2">
                            <span className="text-[10px] font-mono uppercase px-2 py-0.5 rounded bg-gold-500/15 text-gold-500">
                              {sq.difficulty}
                            </span>
                            <CitationBadge
                              chapterNumber={currentChapterIntel.chapter_number}
                              pdfPage={sq.pdf_page}
                pageSupported={(sq as { grounding?: { page_supported?: boolean } }).grounding?.page_supported}
                              bookPage={sq.book_page}
                              onJumpToPage={(p) => {
                                setActiveTab('read');
                                onChangePage(p, currentChapterIntel.chapter_id);
                              }}
                            />
                          </div>
                        </div>
                        {revealedAnswers[i] ? (
                          <div className="text-xs text-slate-700 dark:text-slate-200 bg-emerald-500/10 border border-emerald-500/25 p-3 rounded-lg">
                            {sq.grounded_answer}
                          </div>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setRevealedAnswers((prev) => ({ ...prev, [i]: true }))}
                            className="text-xs font-semibold text-gold-500 hover:underline"
                          >
                            Reveal Book-Grounded Answer
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              <div className="max-w-xl mx-auto text-center py-16 glass-panel rounded-2xl p-6">
                <p className="text-sm text-slate-500">
                  Select a numbered chapter (Chapters 1–18) from the Table of Contents to view its full Chapter Intelligence dossier.
                </p>
              </div>
            )
          ) : loading ? (
            <div className="max-w-3xl mx-auto py-16 text-center text-sm text-slate-500">Loading page {currentPdfPage}...</div>
          ) : viewMode === 'original' ? (
            <div className="mx-auto space-y-3" style={{ maxWidth: `${48 * zoom}rem` }}>
              <div className="flex items-center justify-end gap-2 text-xs font-mono">
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.max(0.6, +(z - 0.2).toFixed(1)))}
                  className="px-2 py-1 rounded border border-gold-500/25 hover:border-gold-400"
                  aria-label="Zoom out"
                >
                  −
                </button>
                <span>{Math.round(zoom * 100)}%</span>
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.min(2.4, +(z + 0.2).toFixed(1)))}
                  className="px-2 py-1 rounded border border-gold-500/25 hover:border-gold-400"
                  aria-label="Zoom in"
                >
                  +
                </button>
              </div>
              <div className="rounded-2xl overflow-auto border border-gold-500/25 shadow-2xl bg-white">
                <img
                  src={`/api/book/page-image/${currentPdfPage}?zoom=${zoom >= 1.4 ? 2 : 1}`}
                  alt={`Original PDF page ${currentPdfPage}`}
                  className="w-full h-auto"
                />
              </div>
            </div>
          ) : (
            <article className="max-w-3xl mx-auto space-y-5">
              {/* Extracted Figures on this page */}
              {pageData?.figures && pageData.figures.length > 0 && (
                <div className="space-y-4 mb-6">
                  {pageData.figures.map((fig, idx) => (
                    <figure
                      key={idx}
                      className="rounded-2xl glass-panel p-4 space-y-3 border border-gold-500/25"
                    >
                      <div className="flex items-center gap-2 text-xs font-mono text-gold-600 dark:text-gold-400">
                        <ImageIcon className="w-3.5 h-3.5" />
                        <span>{fig.figure_id} · PDF p.{fig.pdf_page}</span>
                      </div>
                      {fig.image_filename && (
                        <div className="rounded-xl overflow-hidden bg-white p-2 border border-slate-200 dark:border-midnight-700">
                          <img
                            src={`/figures/${fig.image_filename}`}
                            alt={fig.figure_id}
                            className="max-h-96 mx-auto object-contain"
                          />
                        </div>
                      )}
                      <figcaption className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
                        {fig.caption}
                      </figcaption>
                    </figure>
                  ))}
                </div>
              )}

              {/* Editorial Paragraphs (Click any paragraph to Ask AI / Highlight) */}
              {pageData?.blocks.map((block, bIdx) => {
                const isSelected = selectedParagraph?.index === bIdx;
                const isHighlighted = highlights.some((h) => h.paragraph_index === bIdx);

                if (block.type === 'heading') {
                  return (
                    <h2
                      key={bIdx}
                      className="font-display text-2xl font-bold text-slate-900 dark:text-gold-300 pt-3"
                    >
                      {block.text}
                    </h2>
                  );
                }

                if (block.type === 'equation') {
                  return (
                    <div
                      key={bIdx}
                      onClick={() => {
                        setSelectedParagraph({ index: bIdx, text: block.text });
                        if (window.innerWidth < 1280) setPanelOpen(true);
                      }}
                      className={`p-4 rounded-xl font-mono text-sm text-center cursor-pointer transition-all border ${
                        isSelected
                          ? 'border-gold-400 bg-gold-500/15'
                          : 'border-gold-500/20 bg-ivory-100/80 dark:bg-midnight-900/80'
                      }`}
                    >
                      {block.text}
                    </div>
                  );
                }

                return (
                  <div
                    key={bIdx}
                    onClick={() => {
                        setSelectedParagraph({ index: bIdx, text: block.text });
                        if (window.innerWidth < 1280) setPanelOpen(true);
                      }}
                    className={`group relative p-3.5 -mx-3.5 rounded-xl cursor-pointer transition-all ${
                      isSelected
                        ? 'bg-gold-500/15 ring-1 ring-gold-400/60'
                        : isHighlighted
                        ? 'bg-amber-400/15 border-l-2 border-gold-400'
                        : 'hover:bg-gold-500/5'
                    }`}
                  >
                    <p
                      className={`editorial-prose text-[17px] ${
                        block.type === 'reference'
                          ? 'text-xs font-sans text-slate-500 dark:text-slate-400 leading-relaxed'
                          : 'text-slate-800 dark:text-ivory-100'
                      }`}
                    >
                      {block.text}
                    </p>
                    <span className="opacity-0 group-hover:opacity-100 transition-opacity absolute right-3 top-2 text-[10px] font-mono text-gold-500">
                      Click to Ask AI / Highlight
                    </span>
                  </div>
                );
              })}
            </article>
          )}
        </main>

        {/* Right Contextual AI & Annotation Drawer (bottom sheet below xl) */}
        {!panelOpen && (
          <button
            type="button"
            onClick={() => setPanelOpen(true)}
            className="xl:hidden absolute bottom-4 right-4 z-20 px-3 py-2 rounded-xl text-xs font-semibold bg-gold-500 text-midnight-950 shadow-lg"
          >
            Notes &amp; Passage AI
          </button>
        )}
        <aside
          className={`${
            panelOpen ? 'flex fixed inset-x-0 bottom-0 max-h-[70vh] z-40 border-t shadow-2xl bg-ivory-50 dark:bg-midnight-900' : 'hidden'
          } xl:static xl:flex xl:max-h-none xl:z-auto xl:shadow-none w-full xl:w-96 shrink-0 border-gold-500/15 xl:border-t-0 xl:border-l xl:bg-ivory-50/70 xl:dark:bg-midnight-900/60 flex-col min-h-0`}
        >
          {panelOpen && (
            <button
              type="button"
              onClick={() => setPanelOpen(false)}
              className="xl:hidden self-end m-2 px-2 py-1 rounded-lg text-xs border border-gold-500/25"
              aria-label="Close notes and passage AI panel"
            >
              Close
            </button>
          )}
          <div className="p-4 border-b border-gold-500/15 flex items-center justify-between">
            <div className="flex items-center gap-2 text-xs font-semibold text-gold-600 dark:text-gold-300">
              <Sparkles className="w-4 h-4" />
              Contextual Passage AI &amp; Notes
            </div>
            <span className="text-[11px] font-mono text-slate-500">PDF p.{currentPdfPage}</span>
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-5">
            {selectedParagraph ? (
              <div className="p-3.5 rounded-xl bg-gold-500/10 border border-gold-500/30 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-mono uppercase text-gold-600 dark:text-gold-300">
                    Selected Passage
                  </span>
                  <button
                    type="button"
                    onClick={() => setSelectedParagraph(null)}
                    className="text-slate-400 hover:text-slate-200"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
                <p className="text-xs text-slate-700 dark:text-slate-200 line-clamp-4 italic">
                  “{selectedParagraph.text}”
                </p>
                <div className="flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    onClick={() => runPassageAI('simplify')}
                    className="px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-gold-500 text-midnight-950"
                  >
                    Explain Simply
                  </button>
                  <button
                    type="button"
                    onClick={() => runPassageAI('summarize')}
                    className="px-2.5 py-1 rounded-lg text-[11px] font-semibold glass-panel hover:border-gold-400"
                  >
                    Summarize
                  </button>
                  <button
                    type="button"
                    onClick={() => handleHighlightParagraph(selectedParagraph.index, selectedParagraph.text)}
                    className="px-2.5 py-1 rounded-lg text-[11px] font-semibold glass-panel hover:border-gold-400 inline-flex items-center gap-1"
                  >
                    <Highlighter className="w-3 h-3 text-gold-500" /> Highlight
                  </button>
                </div>

                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (aiQuestion.trim()) runPassageAI('custom', aiQuestion.trim());
                  }}
                  className="flex gap-1.5"
                >
                  <input
                    value={aiQuestion}
                    onChange={(e) => setAiQuestion(e.target.value)}
                    placeholder="Ask about this paragraph..."
                    className="flex-1 px-2.5 py-1.5 rounded-lg text-xs bg-white dark:bg-midnight-950 border border-gold-500/20 outline-none"
                  />
                  <button
                    type="submit"
                    className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-gold-500/20 text-gold-600 dark:text-gold-300"
                  >
                    Ask
                  </button>
                </form>
              </div>
            ) : (
              <div className="p-3.5 rounded-xl border border-dashed border-gold-500/25 text-xs text-slate-500 dark:text-slate-400 flex items-center gap-2.5">
                <MessageSquarePlus className="w-4 h-4 text-gold-500 shrink-0" />
                <span>Click any paragraph on the page to explain, summarize, ask AI, or highlight it.</span>
              </div>
            )}

            {aiLoading && (
              <div className="p-4 rounded-xl glass-panel text-xs text-gold-500 animate-pulse">
                Retrieving book evidence &amp; verifying page citations...
              </div>
            )}

            {aiResponse && !aiLoading && (
              <div className="p-4 rounded-xl glass-panel space-y-3">
                <div className="flex items-center justify-between text-[11px] font-mono">
                  <span className="text-emerald-500">Confidence: {aiResponse.confidence}</span>
                  <span className="text-slate-400">{aiResponse.model_used}</span>
                </div>
                {aiResponse.intuitive_summary && (
                  <div className="text-xs text-slate-700 dark:text-ivory-100 leading-relaxed bg-gold-500/10 p-2.5 rounded-lg">
                    <strong className="text-gold-600 dark:text-gold-300 block mb-1">Intuition:</strong>
                    {aiResponse.intuitive_summary}
                  </div>
                )}
                <div className="text-xs text-slate-700 dark:text-slate-200 leading-relaxed">
                  {aiResponse.technical_answer}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {aiResponse.citations.map((c, idx) => (
                    <CitationBadge
                      key={idx}
                      chapterNumber={c.chapter_number}
                      chapterTitle={c.chapter_title}
                      pdfPage={c.pdf_page}
                pageSupported={(c as { grounding?: { page_supported?: boolean } }).grounding?.page_supported}
                      bookPage={c.book_page}
                      onJumpToPage={(p) => onChangePage(p, c.chapter_id)}
                    />
                  ))}
                </div>
                <EvidencePanel
                  evidencePassages={aiResponse.evidence_passages}
                  verifiedClaims={aiResponse.verified_claims}
                  verification={aiResponse.verification}
                  onJumpToPage={(p) => onChangePage(p, pageData?.chapter_id || 'ch-1')}
                />
              </div>
            )}

            {/* Page Note Creator */}
            <form onSubmit={savePageNote} className="p-4 rounded-xl glass-panel space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold flex items-center gap-1.5">
                  <StickyNote className="w-3.5 h-3.5 text-gold-500" />
                  Personal Note for PDF p.{currentPdfPage}
                </span>
                {noteSavedMsg && <span className="text-[11px] text-emerald-500">{noteSavedMsg}</span>}
              </div>
              <input
                value={noteTitle}
                onChange={(e) => setNoteTitle(e.target.value)}
                placeholder="Note title (optional)"
                className="w-full px-3 py-1.5 rounded-lg text-xs bg-white dark:bg-midnight-950 border border-gold-500/20 outline-none"
              />
              <textarea
                rows={3}
                value={noteContent}
                onChange={(e) => setNoteContent(e.target.value)}
                placeholder="Write a personal note or synthesis..."
                className="w-full px-3 py-1.5 rounded-lg text-xs bg-white dark:bg-midnight-950 border border-gold-500/20 outline-none resize-none"
              />
              <button
                type="submit"
                className="w-full py-1.5 rounded-lg text-xs font-semibold bg-gold-500/20 text-gold-600 dark:text-gold-300 hover:bg-gold-500/30 transition-colors"
              >
                Save Note to My Library
              </button>
            </form>

            {highlights.length > 0 && (
              <div className="space-y-2">
                <div className="text-[11px] font-mono uppercase text-slate-400">
                  Highlights on this page ({highlights.length})
                </div>
                {highlights.map((h) => (
                  <div key={h.id} className="p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/25 text-xs">
                    “{h.text_excerpt.slice(0, 140)}...”
                  </div>
                ))}
              </div>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
