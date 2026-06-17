import { type ReactNode } from 'react';

type BadgeVariant = 'default' | 'success' | 'warning' | 'danger' | 'info' | 'muted' | 'purple';

interface BadgeProps {
  children: ReactNode;
  variant?: BadgeVariant;
  className?: string;
}

const VARIANT_CLASSES: Record<BadgeVariant, string> = {
  default: 'bg-brand-50 text-brand-700 border border-brand-100',
  success: 'bg-green-50 text-green-700 border border-green-100',
  warning: 'bg-amber-50 text-amber-700 border border-amber-100',
  danger: 'bg-red-50 text-red-700 border border-red-100',
  info: 'bg-cyan-50 text-cyan-700 border border-cyan-100',
  muted: 'bg-slate-100 text-slate-600 border border-slate-200',
  purple: 'bg-violet-50 text-violet-700 border border-violet-100',
};

export function Badge({ children, variant = 'default', className = '' }: BadgeProps) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium leading-none ${VARIANT_CLASSES[variant]} ${className}`}
    >
      {children}
    </span>
  );
}

export function ConfidenceBadge({ value }: { value: string }) {
  const isHigh = value.toLowerCase().startsWith('high');
  const isMed = value.toLowerCase().startsWith('medium') || value.toLowerCase().startsWith('med');
  const variant: BadgeVariant = isHigh ? 'success' : isMed ? 'warning' : 'danger';
  return <Badge variant={variant}>{value}</Badge>;
}

export function SourceTypeBadge({ type }: { type: string }) {
  const t = type.toLowerCase();
  let variant: BadgeVariant = 'muted';
  if (t.includes('incident')) variant = 'danger';
  else if (t.includes('runbook') || t.includes('run')) variant = 'success';
  else if (t.includes('doc') || t.includes('product')) variant = 'default';
  else if (t.includes('report')) variant = 'info';
  else if (t.includes('note') || t.includes('internal')) variant = 'warning';
  else if (t.includes('policy')) variant = 'warning';
  else if (t.includes('ticket')) variant = 'purple';
  return <Badge variant={variant}>{type}</Badge>;
}

export function ScorePill({ score }: { score: number }) {
  const color =
    score >= 0.9
      ? 'text-green-700 bg-green-50 border-green-100'
      : score >= 0.8
        ? 'text-brand-700 bg-brand-50 border-brand-100'
        : 'text-slate-600 bg-slate-100 border-slate-200';
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold tabular-nums ${color}`}
    >
      {score.toFixed(2)}
    </span>
  );
}

const QUERY_TYPE_LABELS: Record<string, string> = {
  simple: 'Simple',
  multi_hop: 'Multi-hop',
  graph_heavy: 'Graph',
  policy_sensitive: 'Policy',
  tool_required: 'Tool Use',
  latency_sensitive: 'Fast',
  global_analytic: 'Analytic',
};

export function QueryTypeBadge({ queryType }: { queryType: string }) {
  const label = QUERY_TYPE_LABELS[queryType] ?? queryType.replace(/_/g, ' ');
  const isGraph = queryType === 'graph_heavy';
  const isTool = queryType === 'tool_required';
  const variant: BadgeVariant = isGraph ? 'purple' : isTool ? 'warning' : 'default';
  return <Badge variant={variant}>{label}</Badge>;
}

export function CacheTypeBadge({ cacheType }: { cacheType: string }) {
  if (cacheType === 'exact') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-green-50 px-2 py-0.5 text-[11px] font-medium text-green-700 border border-green-100">
        <span className="h-1.5 w-1.5 rounded-full bg-green-500" />
        Cache hit (exact)
      </span>
    );
  }
  if (cacheType === 'semantic') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-cyan-50 px-2 py-0.5 text-[11px] font-medium text-cyan-700 border border-cyan-100">
        <span className="h-1.5 w-1.5 rounded-full bg-cyan-500" />
        Cache hit (semantic)
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-500 border border-slate-200">
      <span className="h-1.5 w-1.5 rounded-full bg-slate-400" />
      Cache miss
    </span>
  );
}
