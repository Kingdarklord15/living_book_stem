import type {
  AskResponse,
  BookManifest,
  BookPage,
  BookmarkItem,
  ChapterIntelligence,
  Flashcard,
  HighlightItem,
  KnowledgeGraphData,
  NoteItem,
  QuizQuestion,
  SavedInsightItem,
  VisualDiagram,
} from '../types/book';

// Requests had no timeout and no diagnostics: if the dev server or backend was not listening, or
// an LLM call hung, the caller's promise never settled and the UI span in its loading state for
// ever with no error. Every call now has a deadline and reports what actually went wrong.
const DEFAULT_TIMEOUT_MS = 30_000;
// Cross-chapter synthesis legitimately takes 15-30s (four retrievals plus one LLM call).
const LONG_TIMEOUT_MS = 180_000;

export const API_DEBUG =
  typeof localStorage !== 'undefined' && localStorage.getItem('living-book-debug') === '1';

function trace(...args: unknown[]) {
  if (API_DEBUG) console.info('[living-book]', ...args);
}

async function apiFetch<T>(path: string, init?: RequestInit, timeoutMs = DEFAULT_TIMEOUT_MS): Promise<T> {
  const started = performance.now();
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  trace('request →', init?.method || 'GET', path);
  let res: Response;
  try {
    res = await fetch(path, {
      headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
      signal: controller.signal,
      ...init,
    });
  } catch (err: any) {
    clearTimeout(timer);
    if (err?.name === 'AbortError') {
      throw new Error(`the request to ${path} timed out after ${Math.round(timeoutMs / 1000)}s`);
    }
    // A failed fetch here means the request never reached a server: the dev server or the backend
    // it proxies to is not listening on the origin this page was loaded from.
    throw new Error(
      `could not reach the API at ${path}. The backend (or the dev server proxying to it) is not ` +
        `responding on ${location.origin}.`
    );
  } finally {
    clearTimeout(timer);
  }
  trace('response ←', res.status, path, `${Math.round(performance.now() - started)}ms`);
  if (!res.ok) {
    const raw = await res.text().catch(() => res.statusText);
    let msg = raw;
    try {
      const j = JSON.parse(raw);
      if (typeof j?.detail === 'string') msg = j.detail;
      else if (Array.isArray(j?.detail)) msg = j.detail.map((d: any) => d?.msg).filter(Boolean).join('; ');
    } catch {
      /* not JSON */
    }
    throw new Error(msg || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => apiFetch<{ status: string; book_title: string; total_pages: number; total_chapters: number }>('/api/health'),
  getManifest: () => apiFetch<BookManifest>('/api/book/manifest'),
  getPage: (pdfPage: number) => apiFetch<BookPage>(`/api/book/pages/${pdfPage}`),
  getChapter: (chapterId: string) => apiFetch<{ chapter: any; pages: BookPage[]; figures: any[]; tables: any[] }>(`/api/book/chapters/${chapterId}`),
  searchBook: (q: string, chapterId?: string) =>
    apiFetch<{ query: string; count: number; results: any[] }>(
      `/api/book/search?q=${encodeURIComponent(q)}${chapterId ? `&chapter_id=${encodeURIComponent(chapterId)}` : ''}`
    ),
  askAI: (payload: {
    question: string;
    chapter_id?: string | null;
    mode?: string;
    history?: { role: string; content: string }[];
    selected_passage?: string | null;
  }) => apiFetch<AskResponse>('/api/ai/ask', { method: 'POST', body: JSON.stringify(payload) }, LONG_TIMEOUT_MS),
  passageAction: (payload: { passage: string; pdf_page: number; chapter_id?: string | null; action: string }) =>
    apiFetch<AskResponse>('/api/ai/passage-action', { method: 'POST', body: JSON.stringify(payload) }, LONG_TIMEOUT_MS),

  getAllChapterIntelligence: () => apiFetch<ChapterIntelligence[]>('/api/intelligence/chapters'),
  getChapterIntelligence: (chapterId: string) => apiFetch<ChapterIntelligence>(`/api/intelligence/chapters/${chapterId}`),
  getKnowledgeGraph: () => apiFetch<KnowledgeGraphData>('/api/intelligence/knowledge-graph'),
  getVisualStudio: () => apiFetch<{ diagrams: VisualDiagram[] }>('/api/intelligence/visual-studio'),

  compareChapters: (topic: string, chapterIds: string[]) =>
    apiFetch<any>(
      '/api/research/compare',
      { method: 'POST', body: JSON.stringify({ topic, chapter_ids: chapterIds }) },
      LONG_TIMEOUT_MS
    ),
  investigateTheme: (theme: string) =>
    apiFetch<any>(
      '/api/research/investigate',
      { method: 'POST', body: JSON.stringify({ theme }) },
      LONG_TIMEOUT_MS
    ),

  getFlashcards: (chapterId?: string, difficulty?: string) => {
    const params = new URLSearchParams();
    if (chapterId) params.set('chapter_id', chapterId);
    if (difficulty) params.set('difficulty', difficulty);
    return apiFetch<Flashcard[]>(`/api/learn/flashcards?${params.toString()}`);
  },
  reviewFlashcard: (cardId: string, quality: number) =>
    apiFetch<any>(`/api/learn/flashcards/${encodeURIComponent(cardId)}/review`, {
      method: 'POST',
      body: JSON.stringify({ quality }),
    }),
  getQuizzes: (chapterId?: string, difficulty?: string) => {
    const params = new URLSearchParams();
    if (chapterId) params.set('chapter_id', chapterId);
    if (difficulty) params.set('difficulty', difficulty);
    return apiFetch<QuizQuestion[]>(`/api/learn/quizzes?${params.toString()}`);
  },
  submitQuiz: (questionId: string, selectedIndex: number) =>
    apiFetch<any>('/api/learn/quizzes/submit', {
      method: 'POST',
      body: JSON.stringify({ question_id: questionId, selected_index: selectedIndex }),
    }),
  generateLearnItems: (payload: {
    kind: 'flashcard' | 'mcq';
    pdf_page?: number;
    topic?: string;
    chapter_id?: string;
    difficulty?: 'foundational' | 'intermediate' | 'advanced';
    count?: number;
  }) =>
    apiFetch<{ kind: string; items: any[]; rejected: { reason: string }[]; model_used: string }>('/api/learn/generate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getLearnAnalytics: () => apiFetch<any>('/api/learn/analytics'),

  getProgress: () =>
    apiFetch<{ last_pdf_page: number; last_chapter_id: string; pages_read: number[]; updated_at: string }>('/api/library/progress'),
  updateProgress: (pdfPage: number, chapterId: string) =>
    apiFetch<any>('/api/library/progress', {
      method: 'POST',
      body: JSON.stringify({ pdf_page: pdfPage, chapter_id: chapterId }),
    }),
  getBookmarks: () => apiFetch<BookmarkItem[]>('/api/library/bookmarks'),
  addBookmark: (payload: { pdf_page: number; book_page: string; chapter_id: string; chapter_title: string; label?: string }) =>
    apiFetch<BookmarkItem>('/api/library/bookmarks', { method: 'POST', body: JSON.stringify(payload) }),
  deleteBookmark: (pdfPage: number) => apiFetch<any>(`/api/library/bookmarks/${pdfPage}`, { method: 'DELETE' }),
  getHighlights: (pdfPage?: number) =>
    apiFetch<HighlightItem[]>(`/api/library/highlights${pdfPage ? `?pdf_page=${pdfPage}` : ''}`),
  createHighlight: (payload: {
    pdf_page: number;
    book_page: string;
    chapter_id: string;
    paragraph_index: number;
    text_excerpt: string;
    color?: string;
    note?: string;
  }) => apiFetch<HighlightItem>('/api/library/highlights', { method: 'POST', body: JSON.stringify(payload) }),
  deleteHighlight: (id: number) => apiFetch<any>(`/api/library/highlights/${id}`, { method: 'DELETE' }),
  getNotes: () => apiFetch<NoteItem[]>('/api/library/notes'),
  createNote: (payload: {
    title: string;
    content: string;
    chapter_id?: string;
    pdf_page?: number | null;
    book_page?: string;
    tags?: string[];
    note_type?: string;
  }) => apiFetch<NoteItem>('/api/library/notes', { method: 'POST', body: JSON.stringify(payload) }),
  updateNote: (id: number, payload: { title?: string; content?: string; tags?: string[] }) =>
    apiFetch<NoteItem>(`/api/library/notes/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
  deleteNote: (id: number) => apiFetch<any>(`/api/library/notes/${id}`, { method: 'DELETE' }),
  getInsights: () => apiFetch<SavedInsightItem[]>('/api/library/insights'),
  saveInsight: (payload: { question: string; answer: string; citations: any[]; confidence: string }) =>
    apiFetch<SavedInsightItem>('/api/library/insights', { method: 'POST', body: JSON.stringify(payload) }),
  deleteInsight: (id: number) => apiFetch<any>(`/api/library/insights/${id}`, { method: 'DELETE' }),

  getLatestEval: () => apiFetch<any>('/api/evaluation/latest'),
};
