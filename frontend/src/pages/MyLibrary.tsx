import { useEffect, useState } from 'react';
import { Bookmark, Highlighter, Library, Pencil, Sparkles, StickyNote, Trash2 } from 'lucide-react';
import { api } from '../api/client';
import type { BookmarkItem, HighlightItem, NoteItem, SavedInsightItem } from '../types/book';
import { CitationBadge } from '../components/CitationBadge';

interface MyLibraryProps {
  onJumpToPage: (pdfPage: number) => void;
}

export function MyLibrary({ onJumpToPage }: MyLibraryProps) {
  const [tab, setTab] = useState<'notes' | 'bookmarks' | 'highlights' | 'insights'>('notes');
  const [notes, setNotes] = useState<NoteItem[]>([]);
  const [bookmarks, setBookmarks] = useState<BookmarkItem[]>([]);
  const [highlights, setHighlights] = useState<HighlightItem[]>([]);
  const [insights, setInsights] = useState<SavedInsightItem[]>([]);

  const [newTitle, setNewTitle] = useState('');
  const [newContent, setNewContent] = useState('');
  const [query, setQuery] = useState('');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [editContent, setEditContent] = useState('');
  const [error, setError] = useState('');

  const refresh = async () => {
    try {
      const [n, b, h, i] = await Promise.all([
        api.getNotes(),
        api.getBookmarks(),
        api.getHighlights(),
        api.getInsights(),
      ]);
      setNotes(n);
      setBookmarks(b);
      setHighlights(h);
      setInsights(i);
      setError('');
    } catch (err: any) {
      setError(`Could not load your library: ${err?.message || 'backend unavailable'}`);
    }
  };

  useEffect(() => {
    refresh();
  }, []);

  /** Run a mutation, surface failures instead of silently swallowing them, then reload. */
  const mutate = async (fn: () => Promise<unknown>, what: string) => {
    try {
      await fn();
      await refresh();
      return true;
    } catch (err: any) {
      setError(`${what} failed: ${err?.message || 'backend unavailable'}`);
      return false;
    }
  };

  const addNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTitle.trim() || !newContent.trim()) return;
    const ok = await mutate(() => api.createNote({ title: newTitle.trim(), content: newContent.trim() }), 'Saving note');
    if (ok) {
      setNewTitle('');
      setNewContent('');
    }
  };

  const q = query.trim().toLowerCase();
  const matches = (...fields: (string | null | undefined)[]) => !q || fields.some((f) => (f || '').toLowerCase().includes(q));
  const shownNotes = notes.filter((n) => matches(n.title, n.content));
  const shownHighlights = highlights.filter((h) => matches(h.text_excerpt, h.note));
  const shownInsights = insights.filter((i) => matches(i.question, i.answer));
  const shownBookmarks = bookmarks.filter((b) => matches(b.label, b.chapter_title));

  return (
    <div className="max-w-6xl mx-auto px-5 py-8 space-y-6">
      <header className="flex items-center gap-3">
        <div className="w-10 h-10 rounded-xl bg-gold-500/15 border border-gold-500/30 flex items-center justify-center">
          <Library className="w-5 h-5 text-gold-500" />
        </div>
        <div>
          <h1 className="font-display text-3xl font-bold text-slate-900 dark:text-ivory-50">
            My Library
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Persistent SQLite Knowledge Base — Notes, Bookmarks, Highlights &amp; Saved AI Insights
          </p>
        </div>
      </header>

      {error && (
        <div role="alert" className="p-3 rounded-xl text-xs bg-red-500/10 border border-red-500/30 text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      <input
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search notes, highlights, bookmarks and saved insights..."
        aria-label="Search my library"
        className="w-full max-w-md px-3 py-2 rounded-xl text-xs bg-white/70 dark:bg-midnight-950 border border-gold-500/20 focus:border-gold-400 outline-none"
      />

      <div className="inline-flex flex-wrap rounded-2xl p-1 glass-panel gap-1">
        {[
          { id: 'notes', label: `Notes (${notes.length})`, icon: StickyNote },
          { id: 'bookmarks', label: `Bookmarks (${bookmarks.length})`, icon: Bookmark },
          { id: 'highlights', label: `Highlights (${highlights.length})`, icon: Highlighter },
          { id: 'insights', label: `Saved Insights (${insights.length})`, icon: Sparkles },
        ].map((t) => {
          const Icon = t.icon;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id as any)}
              className={`px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-2 transition-all ${
                tab === t.id ? 'bg-gold-500 text-midnight-950' : 'text-slate-600 dark:text-slate-300'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {t.label}
            </button>
          );
        })}
      </div>

      {tab === 'notes' && (
        <div className="grid md:grid-cols-3 gap-6">
          <form onSubmit={addNote} className="p-5 rounded-2xl glass-panel space-y-3 h-fit">
            <h2 className="font-display text-xl font-bold">New Study Note</h2>
            <input
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder="Note title..."
              className="w-full px-3 py-2 rounded-xl text-xs bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
            />
            <textarea
              rows={5}
              value={newContent}
              onChange={(e) => setNewContent(e.target.value)}
              placeholder="Write insights, derivations, or questions..."
              className="w-full px-3 py-2 rounded-xl text-xs bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
            />
            <button
              type="submit"
              className="w-full py-2 rounded-xl text-xs font-semibold bg-gold-500 text-midnight-950"
            >
              Save Note
            </button>
          </form>

          <div className="md:col-span-2 space-y-3">
            {shownNotes.length === 0 ? (
              <div className="p-8 rounded-2xl glass-panel text-sm text-slate-400 text-center">
                {q ? 'No notes match your search.' : 'No personal notes saved yet. Add one here or directly while reading any page.'}
              </div>
            ) : (
              shownNotes.map((n) => editingId === n.id ? (
                <form
                  key={n.id}
                  onSubmit={async (e) => {
                    e.preventDefault();
                    if (!editTitle.trim() || !editContent.trim()) return;
                    const ok = await mutate(() => api.updateNote(n.id, { title: editTitle.trim(), content: editContent.trim() }), 'Updating note');
                    if (ok) setEditingId(null);
                  }}
                  className="p-5 rounded-2xl glass-panel space-y-2"
                >
                  <input
                    value={editTitle}
                    onChange={(e) => setEditTitle(e.target.value)}
                    aria-label="Note title"
                    className="w-full px-3 py-2 rounded-xl text-sm bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
                  />
                  <textarea
                    rows={6}
                    value={editContent}
                    onChange={(e) => setEditContent(e.target.value)}
                    aria-label="Note content"
                    className="w-full px-3 py-2 rounded-xl text-xs bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
                  />
                  <div className="flex gap-2 justify-end">
                    <button type="button" onClick={() => setEditingId(null)} className="px-3 py-1.5 rounded-lg text-xs border border-gold-500/25">
                      Cancel
                    </button>
                    <button type="submit" className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-gold-500 text-midnight-950">
                      Save changes
                    </button>
                  </div>
                </form>
              ) : (
                <div key={n.id} className="p-5 rounded-2xl glass-panel space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span className="text-[10px] font-mono uppercase text-gold-500">{n.note_type}</span>
                      <h3 className="font-display text-xl font-bold">{n.title}</h3>
                    </div>
                    <div className="flex items-center gap-2">
                      {n.pdf_page && (
                        <CitationBadge
                          pdfPage={n.pdf_page}
                          bookPage={n.book_page}
                          onJumpToPage={onJumpToPage}
                        />
                      )}
                      <button
                        type="button"
                        onClick={() => {
                          setEditingId(n.id);
                          setEditTitle(n.title);
                          setEditContent(n.content);
                        }}
                        className="text-slate-400 hover:text-gold-400"
                        aria-label={`Edit note ${n.title}`}
                        title="Edit note"
                      >
                        <Pencil className="w-4 h-4" />
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          if (!window.confirm(`Delete the note "${n.title}"? This cannot be undone.`)) return;
                          await mutate(() => api.deleteNote(n.id), 'Deleting note');
                        }}
                        className="text-slate-400 hover:text-rose-400"
                        aria-label={`Delete note ${n.title}`}
                        title="Delete note"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                  <p className="text-xs text-slate-600 dark:text-slate-300 whitespace-pre-line leading-relaxed">
                    {n.content}
                  </p>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {tab === 'bookmarks' && (
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {shownBookmarks.length === 0 ? (
            <div className="col-span-full p-8 rounded-2xl glass-panel text-sm text-slate-400 text-center">
              No bookmarks yet. Click the bookmark icon on any page in the Reader.
            </div>
          ) : (
            shownBookmarks.map((b) => (
              <div key={b.id} className="p-4 rounded-2xl glass-panel space-y-2 flex flex-col justify-between">
                <div>
                  <div className="flex justify-between items-center">
                    <CitationBadge
                      pdfPage={b.pdf_page}
                      bookPage={b.book_page}
                      chapterTitle={b.chapter_title}
                      onJumpToPage={onJumpToPage}
                    />
                    <button
                      type="button"
                      onClick={async () => {
                        await mutate(() => api.deleteBookmark(b.pdf_page), 'Removing bookmark');
                        refresh();
                      }}
                      className="text-slate-400 hover:text-rose-400"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                  <h3 className="font-semibold text-sm mt-2">{b.chapter_title}</h3>
                  <p className="text-xs text-slate-500">{b.label}</p>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {tab === 'highlights' && (
        <div className="space-y-3">
          {shownHighlights.length === 0 ? (
            <div className="p-8 rounded-2xl glass-panel text-sm text-slate-400 text-center">
              No highlights yet. Click any paragraph in Read mode to highlight it.
            </div>
          ) : (
            shownHighlights.map((h) => (
              <div key={h.id} className="p-4 rounded-2xl glass-panel border-l-4 border-l-gold-400 space-y-2">
                <div className="flex justify-between items-center">
                  <CitationBadge pdfPage={h.pdf_page} bookPage={h.book_page} onJumpToPage={onJumpToPage} />
                  <button
                    type="button"
                    onClick={async () => {
                      await mutate(() => api.deleteHighlight(h.id), 'Deleting highlight');
                      refresh();
                    }}
                    className="text-slate-400 hover:text-rose-400"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
                <p className="text-sm italic text-slate-700 dark:text-ivory-100">“{h.text_excerpt}”</p>
              </div>
            ))
          )}
        </div>
      )}

      {tab === 'insights' && (
        <div className="space-y-4">
          {shownInsights.length === 0 ? (
            <div className="p-8 rounded-2xl glass-panel text-sm text-slate-400 text-center">
              No saved AI insights yet. Click “Save Insight” on any grounded answer in Ask AI.
            </div>
          ) : (
            shownInsights.map((ins) => (
              <div key={ins.id} className="p-5 rounded-2xl glass-panel space-y-3">
                <div className="flex justify-between items-start gap-2">
                  <h3 className="font-display text-xl font-bold text-gold-600 dark:text-gold-300">
                    {ins.question}
                  </h3>
                  <button
                    type="button"
                    onClick={async () => {
                      if (!window.confirm('Delete this saved insight?')) return;
                      await mutate(() => api.deleteInsight(ins.id), 'Deleting insight');
                      refresh();
                    }}
                    className="text-slate-400 hover:text-rose-400"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
                <p className="text-xs md:text-sm text-slate-700 dark:text-slate-200 whitespace-pre-line leading-relaxed">
                  {ins.answer}
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {ins.citations.map((c, idx) => (
                    <CitationBadge
                      key={idx}
                      chapterNumber={c.chapter_number}
                      pdfPage={c.pdf_page}
                      bookPage={c.book_page}
                      onJumpToPage={onJumpToPage}
                    />
                  ))}
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
