export function SkeletonLine({ width = 'w-full', height = 'h-3' }: { width?: string; height?: string }) {
  return <div className={`${width} ${height} animate-pulse rounded-full bg-slate-200`} />;
}

export function MessageSkeleton() {
  return (
    <div className="flex gap-4 rounded-[14px] border border-slate-200 bg-white p-5" aria-busy="true" aria-label="Loading message">
      <div className="h-10 w-10 shrink-0 animate-pulse rounded-full bg-slate-200" />
      <div className="flex-1 space-y-3 pt-1">
        <SkeletonLine width="w-28" height="h-3" />
        <SkeletonLine width="w-full" height="h-3" />
        <SkeletonLine width="w-4/5" height="h-3" />
        <SkeletonLine width="w-3/5" height="h-3" />
        <div className="flex gap-2 pt-2">
          <SkeletonLine width="w-24" height="h-5" />
          <SkeletonLine width="w-20" height="h-5" />
        </div>
      </div>
    </div>
  );
}

export function SourceCardSkeleton() {
  return (
    <div className="rounded-[14px] border border-slate-200 bg-white p-4" aria-busy="true">
      <div className="flex items-start justify-between gap-3">
        <div className="space-y-2 flex-1">
          <SkeletonLine width="w-3/4" height="h-3" />
          <SkeletonLine width="w-20" height="h-3" />
        </div>
        <SkeletonLine width="w-10" height="h-5" />
      </div>
      <div className="mt-3 space-y-2">
        <SkeletonLine width="w-full" height="h-2.5" />
        <SkeletonLine width="w-4/5" height="h-2.5" />
      </div>
    </div>
  );
}

export function InsightsSkeleton() {
  return (
    <div className="space-y-4 p-4">
      {[1, 2, 3].map((i) => (
        <div key={i} className="rounded-[14px] border border-slate-200 bg-white p-4">
          <SkeletonLine width="w-28" height="h-3.5" />
          <div className="mt-4 space-y-3">
            {[1, 2, 3].map((j) => (
              <div key={j} className="flex items-center justify-between gap-4">
                <SkeletonLine width="w-24" height="h-2.5" />
                <SkeletonLine width="w-20" height="h-2.5" />
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

export function ThinkingIndicator() {
  return (
    <div className="flex gap-4 rounded-[14px] border border-slate-200 bg-white p-5" role="status" aria-label="Retrieving evidence and reranking sources">
      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-brand-600 text-white">
        <span className="text-xs font-bold">AF</span>
      </div>
      <div className="flex flex-col justify-center gap-1.5 py-1">
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1">
            {[0, 1, 2].map((i) => (
              <span
                key={i}
                className="h-1.5 w-1.5 rounded-full bg-brand-400"
                style={{ animation: `pulse 1.4s ease-in-out ${i * 0.2}s infinite` }}
              />
            ))}
          </div>
          <span className="text-[13px] text-slate-500">Retrieving evidence and reranking sources…</span>
        </div>
      </div>
    </div>
  );
}
