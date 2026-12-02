import { useEffect, useState } from 'react';
import { api } from './api/client';
import type {
  BookManifest,
  ChapterIntelligence,
  KnowledgeGraphData,
  NavSection,
  VisualDiagram,
} from './types/book';
import { Sidebar } from './components/Sidebar';
import { HomeDashboard } from './pages/HomeDashboard';
import { BookReader } from './pages/BookReader';
import { KnowledgeUniverse } from './pages/KnowledgeUniverse';
import { AskAICompanion } from './pages/AskAICompanion';
import { LearnMode } from './pages/LearnMode';
import { ResearchMode } from './pages/ResearchMode';
import { ErrorBoundary } from './components/ErrorBoundary';
import { VisualStudio } from './pages/VisualStudio';
import { MyLibrary } from './pages/MyLibrary';

export function App() {
  const [active, setActive] = useState<NavSection>('home');
  const [dark, setDark] = useState(true);
  const [mobileOpen, setMobileOpen] = useState(false);

  const [manifest, setManifest] = useState<BookManifest | null>(null);
  const [progress, setProgress] = useState({ last_pdf_page: 12, last_chapter_id: 'ch-1', pages_read: [12] });
  const [currentPdfPage, setCurrentPdfPage] = useState(12);
  const [readerTab, setReaderTab] = useState<'read' | 'intelligence'>('read');

  const [chapterIntel, setChapterIntel] = useState<ChapterIntelligence[]>([]);
  const [knowledgeGraph, setKnowledgeGraph] = useState<KnowledgeGraphData>({ nodes: [], edges: [], topics: [] });
  const [visualDiagrams, setVisualDiagrams] = useState<VisualDiagram[]>([]);
  const [learnAnalytics, setLearnAnalytics] = useState<any>(null);
  const [evalData, setEvalData] = useState<any>(null);
  const [initialAIPrompt, setInitialAIPrompt] = useState<string>('');
  const [loadError, setLoadError] = useState<string>('');

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
  }, [dark]);

  useEffect(() => {
    Promise.all([
      api.getManifest(),
      api.getProgress(),
      api.getAllChapterIntelligence(),
      api.getKnowledgeGraph(),
      api.getVisualStudio(),
      api.getLearnAnalytics(),
      api.getLatestEval(),
    ])
      .then(([m, p, ci, kg, vs, la, ev]) => {
        setManifest(m);
        setProgress(p);
        setCurrentPdfPage(p.last_pdf_page || 12);
        setChapterIntel(ci);
        setKnowledgeGraph(kg);
        setVisualDiagrams(vs.diagrams || []);
        setLearnAnalytics(la);
        setEvalData(ev);
      })
      .catch((err) => {
        setLoadError(err?.message || 'Failed to connect to The Living Book backend API.');
      });
  }, []);

  const handleJumpToPage = (pdfPage: number) => {
    setCurrentPdfPage(pdfPage);
    setReaderTab('read');
    setActive('read');
  };

  const handleChangePage = (pdfPage: number, chapterId: string) => {
    setCurrentPdfPage(pdfPage);
    api.updateProgress(pdfPage, chapterId).then((p) => setProgress(p)).catch(() => {});
  };

  const handleSelectChapterIntel = (chId: string) => {
    const ch = manifest?.chapters.find((c) => c.id === chId);
    if (ch) setCurrentPdfPage(ch.pdf_start_page);
    setReaderTab('intelligence');
    setActive('read');
  };

  if (loadError) {
    return (
      <div className="min-h-screen flex items-center justify-center p-6 bg-midnight-950 text-ivory-50">
        <div className="max-w-md p-6 rounded-2xl glass-panel space-y-3 text-center">
          <h1 className="font-display text-2xl font-bold text-gold-400">Backend Connection Needed</h1>
          <p className="text-xs text-slate-300">{loadError}</p>
          <p className="text-xs font-mono text-slate-400">Ensure FastAPI is running on port 8010.</p>
        </div>
      </div>
    );
  }

  if (!manifest) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-midnight-950 text-gold-300 font-display text-2xl animate-pulse">
        Opening The Living Book...
      </div>
    );
  }

  return (
    <div className="min-h-screen flex bg-ivory-50 dark:bg-midnight-950 text-slate-900 dark:text-ivory-50">
      <Sidebar
        active={active}
        onNavigate={setActive}
        dark={dark}
        onToggleTheme={() => setDark((d) => !d)}
        pagesReadCount={progress.pages_read.length}
        totalPages={manifest.stats.total_pdf_pages}
        mobileOpen={mobileOpen}
        setMobileOpen={setMobileOpen}
      />

      <div className="flex-1 min-w-0 pt-14 lg:pt-0">
        {active === 'home' && (
          <HomeDashboard
            manifest={manifest}
            progress={progress}
            chapterIntel={chapterIntel}
            learnAnalytics={learnAnalytics}
            evalData={evalData}
            onNavigate={setActive}
            onOpenPage={handleJumpToPage}
            onSelectChapterIntel={handleSelectChapterIntel}
          />
        )}

        {active === 'read' && (
          <BookReader
            manifest={manifest}
            currentPdfPage={currentPdfPage}
            onChangePage={handleChangePage}
            chapterIntelList={chapterIntel}
            initialTab={readerTab}
          />
        )}

        {active === 'explore' && (
          <KnowledgeUniverse
            graph={knowledgeGraph}
            manifest={manifest}
            onJumpToPage={handleJumpToPage}
            onAskAboutConcept={(prompt) => {
              setInitialAIPrompt(prompt);
              setActive('ask');
            }}
          />
        )}

        {active === 'ask' && (
          <ErrorBoundary area="Ask AI">
            <AskAICompanion
              manifest={manifest}
              initialPrompt={initialAIPrompt}
              onClearInitialPrompt={() => setInitialAIPrompt('')}
              onJumpToPage={handleJumpToPage}
            />
          </ErrorBoundary>
        )}

        {active === 'learn' && (
          <LearnMode
            manifest={manifest}
            onJumpToPage={handleJumpToPage}
            onAnalyticsUpdated={() => api.getLearnAnalytics().then(setLearnAnalytics)}
          />
        )}

        {active === 'research' && (
          <ErrorBoundary area="Research Mode">
            <ResearchMode manifest={manifest} onJumpToPage={handleJumpToPage} />
          </ErrorBoundary>
        )}

        {active === 'studio' && <VisualStudio diagrams={visualDiagrams} onJumpToPage={handleJumpToPage} />}

        {active === 'library' && <MyLibrary onJumpToPage={handleJumpToPage} />}
      </div>
    </div>
  );
}

export default App;
