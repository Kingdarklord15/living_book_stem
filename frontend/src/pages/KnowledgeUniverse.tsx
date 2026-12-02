import { useEffect, useMemo, useState } from 'react';
import {
  Background,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  type Edge,
  type Node,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { Compass, Filter, MessageSquareText, Search, Sparkles } from 'lucide-react';
import type { BookManifest, KGNode, KnowledgeGraphData } from '../types/book';
import { CitationBadge } from '../components/CitationBadge';

interface KnowledgeUniverseProps {
  graph: KnowledgeGraphData;
  manifest: BookManifest;
  onJumpToPage: (pdfPage: number) => void;
  onAskAboutConcept: (conceptName: string) => void;
}

const TOPIC_COLORS: Record<string, string> = {
  'Imaging & Optics': '#dfb65f',
  'Aberrations & Ronchigram': '#38bdf8',
  'Spectroscopy (EELS / ELNES / EDXS)': '#34d399',
  '3D, Diffraction & Fluctuation Methods': '#c084fc',
  'Materials Applications': '#fb7185',
};

export function KnowledgeUniverse({
  graph,
  manifest,
  onJumpToPage,
  onAskAboutConcept,
}: KnowledgeUniverseProps) {
  const [selectedTopic, setSelectedTopic] = useState<string>('ALL');
  const [selectedChapter, setSelectedChapter] = useState<number | 'ALL'>('ALL');
  const [searchTerm, setSearchTerm] = useState('');
  const [activeNode, setActiveNode] = useState<KGNode | null>(null);

  useEffect(() => {
    if (!activeNode && graph.nodes.length > 0) {
      setActiveNode(graph.nodes[0]);
    }
  }, [graph.nodes, activeNode]);

  const filteredNodes = useMemo(() => {
    return graph.nodes.filter((n) => {
      if (selectedTopic !== 'ALL' && n.topic !== selectedTopic) return false;
      if (selectedChapter !== 'ALL' && n.chapter_number !== selectedChapter) return false;
      if (searchTerm.trim() && !n.label.toLowerCase().includes(searchTerm.toLowerCase())) return false;
      return true;
    });
  }, [graph.nodes, selectedTopic, selectedChapter, searchTerm]);

  const visibleIds = useMemo(() => new Set(filteredNodes.map((n) => n.id)), [filteredNodes]);

  const flowNodes: Node[] = useMemo(() => {
    // Group by topic column or circular/grid layout for clean non-overlapping topology
    const topics = graph.topics.length ? graph.topics : Object.keys(TOPIC_COLORS);
    const topicIdxMap = new Map(topics.map((t, i) => [t, i]));
    const perTopicCount = new Map<string, number>();

    return filteredNodes.map((n) => {
      const col = topicIdxMap.get(n.topic) ?? 0;
      const row = perTopicCount.get(n.topic) ?? 0;
      perTopicCount.set(n.topic, row + 1);
      const color = TOPIC_COLORS[n.topic] || '#dfb65f';
      const isSelected = activeNode?.id === n.id;

      return {
        id: n.id,
        position: { x: col * 310 + (row % 2) * 35, y: row * 125 + 30 },
        data: {
          label: (
            <div className="text-left">
              <div className="flex items-center justify-between gap-2 mb-1">
                <span
                  className="text-[10px] font-mono px-1.5 py-0.5 rounded"
                  style={{ backgroundColor: `${color}22`, color }}
                >
                  Ch.{n.chapter_number} · p.{n.pdf_page}
                </span>
              </div>
              <div className="font-semibold text-xs leading-snug text-ivory-50">{n.label}</div>
            </div>
          ),
        },
        style: {
          width: 225,
          borderRadius: 14,
          padding: 10,
          background: isSelected ? '#16223B' : '#0C1220',
          border: isSelected ? `2px solid ${color}` : `1px solid ${color}55`,
          boxShadow: isSelected ? `0 0 24px ${color}40` : '0 8px 20px rgba(0,0,0,0.35)',
          color: '#f7f4ec',
          cursor: 'pointer',
        },
      };
    });
  }, [filteredNodes, graph.topics, activeNode]);

  const flowEdges: Edge[] = useMemo(() => {
    return graph.edges
      .filter((e) => visibleIds.has(e.source) && visibleIds.has(e.target))
      .map((e) => {
        const connected = activeNode && (e.source === activeNode.id || e.target === activeNode.id);
        return {
          id: e.id,
          source: e.source,
          target: e.target,
          label: connected ? e.label : undefined,
          animated: Boolean(connected),
          markerEnd: {
            type: MarkerType.ArrowClosed,
            color: connected ? '#dfb65f' : '#475569',
          },
          style: {
            stroke: connected ? '#dfb65f' : 'rgba(148, 163, 184, 0.35)',
            strokeWidth: connected ? 2.2 : 1.1,
          },
          labelStyle: { fill: '#f0d38e', fontSize: 10, fontWeight: 600 },
          labelBgStyle: { fill: '#070b14', fillOpacity: 0.85 },
        };
      });
  }, [graph.edges, visibleIds, activeNode]);

  const activeConnections = useMemo(() => {
    if (!activeNode) return { incoming: [], outgoing: [] };
    const nodeMap = new Map(graph.nodes.map((n) => [n.id, n]));
    const incoming = graph.edges
      .filter((e) => e.target === activeNode.id && nodeMap.has(e.source))
      .map((e) => ({ edge: e, node: nodeMap.get(e.source)! }));
    const outgoing = graph.edges
      .filter((e) => e.source === activeNode.id && nodeMap.has(e.target))
      .map((e) => ({ edge: e, node: nodeMap.get(e.target)! }));
    return { incoming, outgoing };
  }, [activeNode, graph]);

  const chapters = manifest.chapters.filter((c) => c.number !== null);

  return (
    <div className="h-[calc(100vh-3.5rem)] lg:h-screen flex flex-col">
      {/* Top Filter Bar */}
      <header className="px-5 py-3.5 border-b border-gold-500/15 glass-panel flex flex-wrap items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-2.5">
          <Compass className="w-5 h-5 text-gold-500" />
          <div>
            <h1 className="font-display text-xl font-bold text-slate-900 dark:text-ivory-50">
              Knowledge Universe
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {filteredNodes.length} concepts · {flowEdges.length} cross-chapter relationships
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
            <input
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="Filter concepts..."
              className="pl-8 pr-3 py-1.5 rounded-xl text-xs bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
            />
          </div>

          <div className="flex items-center gap-1.5">
            <Filter className="w-3.5 h-3.5 text-gold-500" />
            <select
              value={selectedTopic}
              onChange={(e) => setSelectedTopic(e.target.value)}
              className="px-2.5 py-1.5 rounded-xl text-xs bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
            >
              <option value="ALL">All Topic Clusters</option>
              {graph.topics.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>

            <select
              value={selectedChapter}
              onChange={(e) => setSelectedChapter(e.target.value === 'ALL' ? 'ALL' : Number(e.target.value))}
              className="px-2.5 py-1.5 rounded-xl text-xs bg-white/70 dark:bg-midnight-950 border border-gold-500/20 outline-none"
            >
              <option value="ALL">All 18 Chapters</option>
              {chapters.map((c) => (
                <option key={c.id} value={c.number!}>
                  Ch.{c.number}: {c.title.slice(0, 32)}
                </option>
              ))}
            </select>
          </div>
        </div>
      </header>

      <div className="flex-1 flex min-h-0 overflow-hidden">
        {/* Interactive React Flow Canvas */}
        <div className="flex-1 bg-midnight-950 relative">
          <ReactFlow
            nodes={flowNodes}
            edges={flowEdges}
            fitView
            onNodeClick={(_, node) => {
              const found = graph.nodes.find((n) => n.id === node.id);
              if (found) setActiveNode(found);
            }}
          >
            <Background color="#1e2d4d" gap={24} />
            <Controls className="!bg-midnight-900 !border-gold-500/30" />
            <MiniMap
              nodeColor={(n) => {
                const kn = graph.nodes.find((x) => x.id === n.id);
                return kn ? TOPIC_COLORS[kn.topic] || '#dfb65f' : '#dfb65f';
              }}
              maskColor="rgba(7, 11, 20, 0.75)"
              className="!bg-midnight-900 !border !border-gold-500/20"
            />
          </ReactFlow>
        </div>

        {/* Concept Inspector Panel */}
        <aside className="w-80 md:w-96 shrink-0 border-l border-gold-500/15 glass-panel overflow-y-auto p-5 space-y-5">
          {activeNode ? (
            <>
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span
                    className="text-[11px] font-mono px-2.5 py-0.5 rounded-full"
                    style={{
                      backgroundColor: `${TOPIC_COLORS[activeNode.topic] || '#dfb65f'}22`,
                      color: TOPIC_COLORS[activeNode.topic] || '#dfb65f',
                    }}
                  >
                    {activeNode.topic}
                  </span>
                  <CitationBadge
                    chapterNumber={activeNode.chapter_number}
                    pdfPage={activeNode.pdf_page}
                pageSupported={(activeNode as { grounding?: { page_supported?: boolean } }).grounding?.page_supported}
                    bookPage={activeNode.book_page}
                    onJumpToPage={onJumpToPage}
                  />
                </div>
                <h2 className="font-display text-2xl font-bold text-slate-900 dark:text-ivory-50">
                  {activeNode.label}
                </h2>
              </div>

              <p className="text-sm text-slate-700 dark:text-slate-200 leading-relaxed">
                {activeNode.summary}
              </p>

              <div className="p-3.5 rounded-xl bg-gold-500/10 border border-gold-500/25 space-y-1">
                <div className="text-[11px] font-mono uppercase text-gold-600 dark:text-gold-300 flex items-center gap-1.5">
                  <Sparkles className="w-3.5 h-3.5" /> Key Physical Insight
                </div>
                <p className="text-xs text-slate-700 dark:text-ivory-100 leading-relaxed">
                  {activeNode.key_takeaway}
                </p>
              </div>

              <button
                type="button"
                onClick={() => onAskAboutConcept(`Explain "${activeNode.label}" from Chapter ${activeNode.chapter_number} and how it relates to STEM imaging.`)}
                className="w-full py-2.5 px-4 rounded-xl text-xs font-semibold bg-gradient-to-r from-gold-500 to-gold-400 text-midnight-950 flex items-center justify-center gap-2 hover:brightness-105"
              >
                <MessageSquareText className="w-4 h-4" />
                Explore Concept in AI Companion
              </button>

              {activeConnections.incoming.length > 0 && (
                <div className="space-y-2">
                  <div className="text-[11px] font-mono uppercase text-slate-400">
                    Foundations Leading Here
                  </div>
                  {activeConnections.incoming.map(({ edge, node }) => (
                    <button
                      key={edge.id}
                      type="button"
                      onClick={() => setActiveNode(node)}
                      className="w-full text-left p-2.5 rounded-xl bg-white/50 dark:bg-midnight-950/50 border border-gold-500/15 hover:border-gold-400 text-xs"
                    >
                      <div className="font-semibold text-slate-900 dark:text-ivory-50">{node.label}</div>
                      <div className="text-[11px] text-gold-500 font-mono">
                        Ch.{node.chapter_number} · {edge.label} →
                      </div>
                    </button>
                  ))}
                </div>
              )}

              {activeConnections.outgoing.length > 0 && (
                <div className="space-y-2">
                  <div className="text-[11px] font-mono uppercase text-slate-400">
                    Leads To / Enables
                  </div>
                  {activeConnections.outgoing.map(({ edge, node }) => (
                    <button
                      key={edge.id}
                      type="button"
                      onClick={() => setActiveNode(node)}
                      className="w-full text-left p-2.5 rounded-xl bg-white/50 dark:bg-midnight-950/50 border border-gold-500/15 hover:border-gold-400 text-xs"
                    >
                      <div className="text-[11px] text-gold-500 font-mono">→ {edge.label}</div>
                      <div className="font-semibold text-slate-900 dark:text-ivory-50">
                        {node.label} (Ch.{node.chapter_number})
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </>
          ) : (
            <p className="text-xs text-slate-400">Click any node in the universe to inspect its book grounding.</p>
          )}
        </aside>
      </div>
    </div>
  );
}
