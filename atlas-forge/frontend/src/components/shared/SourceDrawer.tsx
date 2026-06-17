import { useEffect } from 'react';
import { X, ExternalLink, FileText, Terminal, AlertTriangle, BarChart2, StickyNote, BookOpen, Building2 } from 'lucide-react';
import { AnimatePresence, motion } from 'framer-motion';
import { SourceTypeBadge, ScorePill } from './Badge';
import type { SourceCard } from '../../types/chat';

interface SourceDrawerProps {
  source: SourceCard | null;
  onClose: () => void;
}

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
  for (const [key, Icon] of TYPE_ICONS) {
    if (t.includes(key)) return Icon;
  }
  return BookOpen;
}

function getTypeColor(type: string) {
  const t = type.toLowerCase();
  if (t.includes('incident')) return 'text-red-500 bg-red-50';
  if (t.includes('runbook')) return 'text-green-600 bg-green-50';
  if (t.includes('doc') || t.includes('product')) return 'text-brand-600 bg-brand-50';
  if (t.includes('report')) return 'text-cyan-600 bg-cyan-50';
  if (t.includes('policy') || t.includes('note') || t.includes('internal')) return 'text-amber-600 bg-amber-50';
  if (t.includes('ticket')) return 'text-violet-600 bg-violet-50';
  return 'text-slate-600 bg-slate-100';
}

export function SourceDrawer({ source, onClose }: SourceDrawerProps) {
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose();
    }
    if (source) {
      document.addEventListener('keydown', onKey);
      return () => document.removeEventListener('keydown', onKey);
    }
  }, [source, onClose]);

  const Icon = source ? getTypeIcon(source.type) : FileText;
  const iconColor = source ? getTypeColor(source.type) : '';

  return (
    <AnimatePresence>
      {source && (
        <>
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.15 }}
            className="fixed inset-0 z-40 bg-black/20 backdrop-blur-[1px]"
            onClick={onClose}
            aria-hidden="true"
          />
          <motion.aside
            initial={{ x: '100%' }}
            animate={{ x: 0 }}
            exit={{ x: '100%' }}
            transition={{ type: 'spring', stiffness: 320, damping: 32 }}
            className="fixed inset-y-0 right-0 z-50 flex w-[480px] max-w-full flex-col border-l border-[#E2E8F0] bg-white shadow-[0_10px_30px_rgba(15,23,42,0.12)]"
            role="dialog"
            aria-modal="true"
            aria-label={`Source: ${source.title}`}
          >
            {/* Header */}
            <div className="flex items-start justify-between gap-4 border-b border-[#E2E8F0] px-6 py-5">
              <div className="flex items-start gap-3">
                <div className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] ${iconColor}`}>
                  <Icon size={17} />
                </div>
                <div>
                  <h2 className="text-[15px] font-semibold leading-snug text-[#0F172A]">{source.title}</h2>
                  <div className="mt-1.5 flex flex-wrap items-center gap-2">
                    <SourceTypeBadge type={source.type} />
                    <ScorePill score={source.score} />
                    {source.department && (
                      <span className="inline-flex items-center gap-1 text-[11px] text-[#94A3B8]">
                        <Building2 size={10} /> {source.department}
                      </span>
                    )}
                  </div>
                </div>
              </div>
              <button
                onClick={onClose}
                className="rounded-[10px] p-2 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
                aria-label="Close source preview"
              >
                <X size={18} />
              </button>
            </div>

            {/* Body */}
            <div className="flex-1 overflow-y-auto px-6 py-5">
              {/* Excerpt / snippet */}
              <div>
                <div className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#94A3B8]">
                  Excerpt
                </div>
                <p className="mt-3 rounded-[10px] border border-[#E2E8F0] bg-[#F7F8FA] px-4 py-3.5 text-[14px] leading-7 text-[#0F172A]">
                  {source.snippet}
                </p>
              </div>

              {/* Metadata */}
              <div className="mt-6">
                <div className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#94A3B8]">
                  Metadata
                </div>
                <dl className="mt-3 divide-y divide-[#E2E8F0] rounded-[10px] border border-[#E2E8F0] bg-white">
                  {[
                    { label: 'Source ID', value: source.id },
                    { label: 'Type', value: source.type },
                    ...(source.department ? [{ label: 'Department', value: source.department }] : []),
                    { label: 'Relevance score', value: source.score.toFixed(4) },
                  ].map(({ label, value }) => (
                    <div key={label} className="flex items-center justify-between gap-4 px-4 py-3">
                      <dt className="text-[13px] text-[#475569]">{label}</dt>
                      <dd className="text-[13px] font-medium text-[#0F172A]">{value}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            </div>

            {/* Footer */}
            <div className="border-t border-[#E2E8F0] px-6 py-4">
              <button className="inline-flex w-full items-center justify-center gap-2 rounded-[10px] border border-[#E2E8F0] bg-white px-4 py-2.5 text-[13px] font-medium text-[#475569] transition hover:bg-[#F7F8FA] hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500">
                <ExternalLink size={14} />
                Open in Knowledge
              </button>
            </div>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}
