import { FileText, Terminal, AlertTriangle, BarChart2, StickyNote, BookOpen, GitBranch, Network, ArrowRight, Building2, Zap } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import { Badge, ConfidenceBadge, ScorePill, SourceTypeBadge, CacheTypeBadge } from '../shared/Badge';
import { InsightsSkeleton } from '../shared/SkeletonLoader';
import { useUIStore } from '../../store/ui';
import { useConversationById } from '../../store/conversations';
import type { SourceCard, QueryAnalysis, RetrievalStats } from '../../types/chat';

const TYPE_ICONS: Array<[string, React.ComponentType<{ size?: number; className?: string }>]> = [
  ['incident', AlertTriangle],
  ['runbook', Terminal],
  ['documentation', FileText],
  ['product', FileText],
  ['report', BarChart2],
  ['internal note', StickyNote],
  ['policy', StickyNote],
  ['ticket', Building2],
];

function getTypeIcon(type: string) {
  const t = type.toLowerCase();
  for (const [key, Icon] of TYPE_ICONS) { if (t.includes(key)) return Icon; }
  return BookOpen;
}
function getTypeIconColor(type: string) {
  const t = type.toLowerCase();
  if (t.includes('incident')) return 'text-red-500';
  if (t.includes('runbook')) return 'text-green-600';
  if (t.includes('doc') || t.includes('product')) return 'text-brand-600';
  if (t.includes('report')) return 'text-cyan-600';
  if (t.includes('policy') || t.includes('note') || t.includes('internal')) return 'text-amber-600';
  if (t.includes('ticket')) return 'text-violet-600';
  return 'text-slate-500';
}

function SectionCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-[14px] border border-[#E2E8F0] bg-white shadow-[0_2px_8px_rgba(15,23,42,0.04)]">
      <div className="border-b border-[#F1F5F9] px-4 py-3.5">
        <h3 className="text-[13px] font-semibold text-[#0F172A]">{title}</h3>
      </div>
      <div className="p-4">{children}</div>
    </section>
  );
}

function TopSourcesList({ sources }: { sources: SourceCard[] }) {
  const { openSourceDrawer } = useUIStore();
  if (sources.length === 0) return <p className="text-[13px] text-[#94A3B8]">No sources available.</p>;
  return (
    <div className="space-y-2">
      {sources.map((s, i) => {
        const Icon = getTypeIcon(s.type);
        const iconColor = getTypeIconColor(s.type);
        return (
          <button key={s.id} onClick={() => openSourceDrawer(s.id)} className="group flex w-full items-start gap-3 rounded-[10px] p-2.5 text-left transition hover:bg-[#F7F8FA] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500" aria-label={`View source: ${s.title}`}>
            <span className="mt-0.5 text-[11px] font-semibold tabular-nums text-[#94A3B8]">{(i + 1).toString().padStart(2, '0')}</span>
            <div className="min-w-0 flex-1">
              <div className="flex items-start justify-between gap-2">
                <p className="line-clamp-2 text-[12px] font-medium leading-snug text-[#0F172A]">{s.title}</p>
                <ScorePill score={s.score} />
              </div>
              <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                <SourceTypeBadge type={s.type} />
                {s.department && <span className="text-[10px] text-[#94A3B8]">{s.department}</span>}
              </div>
            </div>
            <Icon size={14} className={`mt-0.5 shrink-0 ${iconColor} opacity-60 group-hover:opacity-100`} aria-hidden="true" />
          </button>
        );
      })}
      {sources.length > 0 && (
        <button className="mt-1 flex w-full items-center justify-center gap-1.5 rounded-[10px] py-2 text-[12px] font-medium text-brand-600 transition hover:bg-brand-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500">
          View all sources <ArrowRight size={11} />
        </button>
      )}
    </div>
  );
}

function QueryAnalysisCard({ analysis }: { analysis: QueryAnalysis }) {
  return (
    <dl className="space-y-3">
      {[
        { label: 'Query Type', value: <span className="font-medium text-[#0F172A]">{analysis.queryType}</span> },
        { label: 'Routing', value: <span className="font-medium text-[#0F172A]">{analysis.routing}</span> },
        {
          label: 'Entities',
          value: analysis.entities.length > 0
            ? <div className="flex flex-wrap gap-1.5">{analysis.entities.map((e) => <Badge key={e} variant="muted">{e}</Badge>)}</div>
            : <span className="text-[12px] text-[#94A3B8]">—</span>,
          vertical: analysis.entities.length > 0,
        },
        { label: 'Intent', value: <span className="font-medium text-[#0F172A]">{analysis.intent}</span> },
        { label: 'Confidence', value: <ConfidenceBadge value={analysis.confidence} /> },
        ...(analysis.cacheType ? [{ label: 'Cache', value: <CacheTypeBadge cacheType={analysis.cacheType} /> }] : []),
      ].map(({ label, value, vertical }) => (
        <div key={label} className={vertical ? 'space-y-1.5' : 'flex items-center justify-between gap-3'}>
          <dt className="text-[12px] text-[#94A3B8]">{label}</dt>
          <dd className={vertical ? undefined : 'text-right text-[12px]'}>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function RetrievalStatsCard({ stats }: { stats: RetrievalStats }) {
  return (
    <dl className="space-y-3">
      {[
        { label: 'Total Retrieved', value: stats.totalRetrieved.toLocaleString() },
        { label: 'Reranked', value: stats.reranked.toLocaleString() },
        { label: 'Final Context Tokens', value: stats.finalContextTokens.toLocaleString() },
        { label: 'Latency', value: stats.latency },
      ].map(({ label, value }) => (
        <div key={label} className="flex items-center justify-between gap-4">
          <dt className="text-[12px] text-[#94A3B8]">{label}</dt>
          <dd className="text-[12px] font-semibold tabular-nums text-[#0F172A]">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function GraphTab({ analysis }: { analysis: QueryAnalysis }) {
  return (
    <div className="space-y-4">
      <SectionCard title="Knowledge Graph">
        <div className="flex flex-col items-center justify-center rounded-[10px] bg-[#F7F8FA] py-10">
          <Network size={32} className="text-slate-300" />
          <p className="mt-3 text-[13px] font-medium text-[#475569]">Graph traversal view</p>
          <p className="mt-1 text-[12px] text-[#94A3B8]">{analysis.entities.length} entities · {analysis.routing}</p>
        </div>
        {analysis.entities.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-2">
            {analysis.entities.map((e) => (
              <button key={e} className="flex items-center gap-1.5 rounded-full border border-brand-100 bg-brand-50 px-3 py-1 text-[12px] font-medium text-brand-700 transition hover:bg-brand-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500">
                <span className="h-1.5 w-1.5 rounded-full bg-brand-500" /> {e}
              </button>
            ))}
          </div>
        )}
      </SectionCard>
      <SectionCard title="Graph Stats">
        <dl className="space-y-3">
          {[
            { label: 'Routing Strategy', value: analysis.routing },
            { label: 'Hops', value: analysis.queryType === 'multi-hop' ? '2' : '1' },
            { label: 'Entity Count', value: String(analysis.entities.length) },
          ].map(({ label, value }) => (
            <div key={label} className="flex items-center justify-between gap-4">
              <dt className="text-[12px] text-[#94A3B8]">{label}</dt>
              <dd className="text-[12px] font-medium text-[#0F172A]">{value}</dd>
            </div>
          ))}
        </dl>
      </SectionCard>
    </div>
  );
}

function DetailsTab({ sources }: { sources: SourceCard[] }) {
  const { openSourceDrawer } = useUIStore();
  return (
    <div className="space-y-4">
      <SectionCard title="All Retrieved Sources">
        <div className="space-y-2">
          {sources.length === 0
            ? <p className="text-[13px] text-[#94A3B8]">No sources retrieved.</p>
            : sources.map((s, i) => {
              const Icon = getTypeIcon(s.type);
              const iconColor = getTypeIconColor(s.type);
              return (
                <button key={s.id} onClick={() => openSourceDrawer(s.id)} className="flex w-full items-start gap-3 rounded-[10px] p-2.5 text-left transition hover:bg-[#F7F8FA] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500">
                  <Icon size={14} className={`mt-0.5 shrink-0 ${iconColor}`} />
                  <div className="min-w-0 flex-1">
                    <p className="text-[12px] font-medium text-[#0F172A]">{s.title}</p>
                    <p className="mt-1 line-clamp-2 text-[11px] leading-5 text-[#94A3B8]">{s.snippet}</p>
                  </div>
                  <div className="flex shrink-0 flex-col items-end gap-1">
                    <span className="text-[10px] font-semibold tabular-nums text-[#94A3B8]">#{i + 1}</span>
                    <ScorePill score={s.score} />
                  </div>
                </button>
              );
            })}
        </div>
      </SectionCard>
      <SectionCard title="Pipeline Trace">
        <ol className="space-y-2">
          {[
            'Cache check',
            'Dense retrieval (Qdrant)',
            'Sparse retrieval (BM25)',
            'Graph traversal (Neo4j)',
            'RRF/DBSF fusion',
            'Cross-encoder reranking',
            'CLaRa context compression',
            'Synthesis',
          ].map((step, i) => (
            <li key={step} className="flex items-center gap-3">
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[#F1F5F9] text-[10px] font-semibold text-[#475569]">{i + 1}</span>
              <span className="text-[12px] text-[#475569]">{step}</span>
              <span className="ml-auto text-[10px] text-green-600">✓</span>
            </li>
          ))}
        </ol>
      </SectionCard>
    </div>
  );
}

interface InsightsPanelProps {
  convId: string | null;
}

export function InsightsPanel({ convId }: InsightsPanelProps) {
  const { insightsTab, insightsPanelOpen } = useUIStore();
  const conversation = useConversationById(convId);

  if (!insightsPanelOpen) return null;

  return (
    <aside className="hidden w-[360px] shrink-0 flex-col border-l border-[#E2E8F0] bg-[#F7F8FA] xl:flex" aria-label="Insights panel">
      {!conversation ? (
        <div className="flex flex-1 flex-col items-center justify-center px-6 py-12">
          <GitBranch size={28} className="text-slate-300" />
          <p className="mt-3 text-[13px] text-[#94A3B8]">Start a conversation to see insights.</p>
        </div>
      ) : (
        <AnimatePresence mode="wait">
          <motion.div key={insightsTab} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.15 }} className="flex flex-1 flex-col overflow-y-auto">
            {insightsTab === 'Context' && (
              <div className="space-y-4 p-4">
                <SectionCard title="Top Sources"><TopSourcesList sources={conversation.sourceCards} /></SectionCard>
                <SectionCard title="Query Analysis"><QueryAnalysisCard analysis={conversation.queryAnalysis} /></SectionCard>
                <SectionCard title="Retrieval Stats"><RetrievalStatsCard stats={conversation.retrievalStats} /></SectionCard>
              </div>
            )}
            {insightsTab === 'Graph' && (
              <div className="p-4"><GraphTab analysis={conversation.queryAnalysis} /></div>
            )}
            {insightsTab === 'Details' && (
              <div className="p-4"><DetailsTab sources={conversation.sourceCards} /></div>
            )}
          </motion.div>
        </AnimatePresence>
      )}
    </aside>
  );
}
