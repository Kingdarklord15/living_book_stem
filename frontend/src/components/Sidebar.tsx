import {
  BookOpen,
  Compass,
  FlaskConical,
  GraduationCap,
  Home,
  Library,
  MessageSquareText,
  Moon,
  Sparkles,
  Sun,
  Workflow,
  Menu,
  X,
} from 'lucide-react';
import type { NavSection } from '../types/book';

interface SidebarProps {
  active: NavSection;
  onNavigate: (sec: NavSection) => void;
  dark: boolean;
  onToggleTheme: () => void;
  pagesReadCount: number;
  totalPages: number;
  mobileOpen: boolean;
  setMobileOpen: (v: boolean) => void;
}

const NAV_ITEMS: { id: NavSection; label: string; sub: string; icon: any }[] = [
  { id: 'home', label: 'Home', sub: 'Book Dashboard', icon: Home },
  { id: 'read', label: 'Read', sub: 'Interactive Reader', icon: BookOpen },
  { id: 'explore', label: 'Explore', sub: 'Knowledge Universe', icon: Compass },
  { id: 'ask', label: 'Ask AI', sub: 'Book Companion', icon: MessageSquareText },
  { id: 'learn', label: 'Learn', sub: 'SRS & Quizzes', icon: GraduationCap },
  { id: 'research', label: 'Research', sub: 'Cross-Chapter Lab', icon: FlaskConical },
  { id: 'studio', label: 'Visual Studio', sub: 'Interactive Diagrams', icon: Workflow },
  { id: 'library', label: 'My Library', sub: 'Notes & Saved', icon: Library },
];

export function Sidebar({
  active,
  onNavigate,
  dark,
  onToggleTheme,
  pagesReadCount,
  totalPages,
  mobileOpen,
  setMobileOpen,
}: SidebarProps) {
  const pct = totalPages > 0 ? Math.min(100, Math.round((pagesReadCount / totalPages) * 100)) : 0;

  const content = (
    <div className="flex flex-col h-full w-64 bg-ivory-100/95 dark:bg-midnight-900/95 border-r border-gold-500/20 backdrop-blur-xl">
      <div className="p-5 border-b border-gold-500/15">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-gold-400 to-gold-600 flex items-center justify-center shadow-lg shadow-gold-500/20">
              <Sparkles className="w-5 h-5 text-midnight-950" />
            </div>
            <div>
              <div className="font-display text-lg font-bold tracking-tight text-slate-900 dark:text-ivory-50 leading-none">
                The Living Book
              </div>
              <div className="text-[11px] font-mono text-gold-600 dark:text-gold-400 mt-1">
                STEM · Pennycook &amp; Nellist
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="lg:hidden p-1.5 rounded-lg text-slate-500 hover:bg-gold-500/10"
          >
            <X className="w-5 h-5" />
          </button>
        </div>
      </div>

      <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const isActive = active === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                onNavigate(item.id);
                setMobileOpen(false);
              }}
              className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-left transition-all ${
                isActive
                  ? 'bg-gradient-to-r from-gold-500/20 to-gold-500/5 border border-gold-500/35 text-slate-900 dark:text-gold-300 shadow-sm'
                  : 'text-slate-600 dark:text-slate-300 hover:bg-gold-500/10 hover:text-slate-900 dark:hover:text-ivory-50 border border-transparent'
              }`}
            >
              <Icon className={`w-4 h-4 shrink-0 ${isActive ? 'text-gold-600 dark:text-gold-400' : 'opacity-75'}`} />
              <div className="min-w-0">
                <div className="text-sm font-semibold leading-tight">{item.label}</div>
                <div className="text-[11px] opacity-65 truncate">{item.sub}</div>
              </div>
            </button>
          );
        })}
      </nav>

      <div className="p-4 border-t border-gold-500/15 space-y-3">
        <div className="p-3 rounded-xl bg-white/60 dark:bg-midnight-850/70 border border-gold-500/15">
          <div className="flex items-center justify-between text-xs mb-1.5">
            <span className="font-medium text-slate-600 dark:text-slate-300">Reading Progress</span>
            <span className="font-mono text-gold-600 dark:text-gold-400">{pct}%</span>
          </div>
          <div className="h-1.5 rounded-full bg-slate-200 dark:bg-midnight-700 overflow-hidden">
            <div
              className="h-full bg-gradient-to-r from-gold-500 to-gold-300 transition-all duration-500"
              style={{ width: `${Math.max(pct, 2)}%` }}
            />
          </div>
          <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-1.5 font-mono">
            {pagesReadCount} / {totalPages} pages explored
          </div>
        </div>

        <button
          type="button"
          onClick={onToggleTheme}
          className="w-full flex items-center justify-between px-3.5 py-2 rounded-xl text-xs font-medium
            bg-white/60 dark:bg-midnight-850/70 border border-gold-500/20
            text-slate-700 dark:text-ivory-100 hover:border-gold-400 transition-colors"
        >
          <span>{dark ? 'Midnight Editorial' : 'Warm Archival Ivory'}</span>
          {dark ? <Sun className="w-4 h-4 text-gold-400" /> : <Moon className="w-4 h-4 text-gold-600" />}
        </button>
      </div>
    </div>
  );

  return (
    <>
      <button
        type="button"
        onClick={() => setMobileOpen(true)}
        className="lg:hidden fixed top-3.5 left-3.5 z-40 p-2 rounded-xl glass-panel shadow-lg"
        aria-label="Open navigation"
      >
        <Menu className="w-5 h-5 text-gold-500" />
      </button>

      <aside className="hidden lg:block shrink-0 h-screen sticky top-0 z-30">{content}</aside>

      {mobileOpen && (
        <div className="lg:hidden fixed inset-0 z-50 flex">
          <div className="fixed inset-0 bg-black/60 backdrop-blur-sm" onClick={() => setMobileOpen(false)} />
          <div className="relative z-10 h-full">{content}</div>
        </div>
      )}
    </>
  );
}
