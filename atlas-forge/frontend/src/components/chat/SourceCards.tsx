import { motion } from 'framer-motion';
import { FileText, Terminal, AlertTriangle, BarChart2, StickyNote, BookOpen, ArrowRight, Building2 } from 'lucide-react';
import { SourceTypeBadge, ScorePill } from '../shared/Badge';
import type { SourceCard } from '../../types/chat';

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

function getSourceIcon(type: string) {
  const t = type.toLowerCase();
  for (const [key, Icon] of TYPE_ICONS) {
    if (t.includes(key)) return Icon;
  }
  return BookOpen;
}

function getIconColor(type: string) {
  const t = type.toLowerCase();
  if (t.includes('incident')) return 'text-red-500 bg-red-50 border-red-100';
  if (t.includes('runbook')) return 'text-green-600 bg-green-50 border-green-100';
  if (t.includes('doc') || t.includes('product')) return 'text-brand-600 bg-brand-50 border-brand-100';
  if (t.includes('report')) return 'text-cyan-600 bg-cyan-50 border-cyan-100';
  if (t.includes('policy') || t.includes('note') || t.includes('internal')) return 'text-amber-600 bg-amber-50 border-amber-100';
  if (t.includes('ticket')) return 'text-violet-600 bg-violet-50 border-violet-100';
  return 'text-slate-500 bg-slate-100 border-slate-200';
}

function SourceCardView({ source, onClick }: { source: SourceCard; onClick: (id: string) => void }) {
  const Icon = getSourceIcon(source.type);
  const iconColor = getIconColor(source.type);
  return (
    <motion.button whileHover={{ y: -1 }} transition={{ duration: 0.12 }} onClick={() => onClick(source.id)} className="group w-full rounded-[14px] border border-[#E2E8F0] bg-white p-4 text-left shadow-[0_2px_8px_rgba(15,23,42,0.04)] transition-shadow hover:shadow-[0_6px_20px_rgba(15,23,42,0.08)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2" aria-label={`View source: ${source.title}`}>
      <div className="flex items-start gap-3">
        <div className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-[8px] border ${iconColor}`}>
          <Icon size={14} aria-hidden="true" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-2">
            <p className="line-clamp-2 text-[13px] font-medium leading-snug text-[#0F172A]">{source.title}</p>
            <ScorePill score={source.score} />
          </div>
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
            <SourceTypeBadge type={source.type} />
            {source.department && <span className="text-[11px] text-[#94A3B8]">{source.department}</span>}
          </div>
        </div>
      </div>
      <p className="mt-3 line-clamp-2 text-[12px] leading-5 text-[#94A3B8]">{source.snippet}</p>
      <div className="mt-3 flex items-center gap-1 text-[11px] text-brand-600 opacity-0 transition-opacity group-hover:opacity-100">
        <span>View source</span><ArrowRight size={11} />
      </div>
    </motion.button>
  );
}

export function SourceCards({ cards, onCardClick }: { cards: SourceCard[]; onCardClick: (id: string) => void }) {
  if (cards.length === 0) return null;
  const visible = cards.slice(0, 4);
  const hiddenCount = Math.max(0, cards.length - 4);
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25, delay: 0.1 }} className="rounded-[14px] border border-[#E2E8F0] bg-white p-5 shadow-[0_2px_8px_rgba(15,23,42,0.04)]">
      <div className="mb-4 flex items-center justify-between">
        <div className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#94A3B8]">Sources Used</div>
        {hiddenCount > 0 && <button className="text-[12px] font-medium text-brand-600 transition hover:text-brand-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500">+{hiddenCount} more</button>}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {visible.map((s) => <SourceCardView key={s.id} source={s} onClick={onCardClick} />)}
      </div>
    </motion.div>
  );
}
