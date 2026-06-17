import { Search } from 'lucide-react';
import { EXAMPLE_QUERIES } from '../../data/mock';

interface EmptyStateProps {
  onQuerySelect: (query: string) => void;
}

export function EmptyState({ onQuerySelect }: EmptyStateProps) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center px-6 py-16" role="main" aria-label="New conversation">
      <div className="mb-6 flex h-14 w-14 items-center justify-center rounded-[18px] border border-slate-200 bg-white shadow-[0_10px_30px_rgba(15,23,42,0.08)]">
        <Search size={22} className="text-slate-400" />
      </div>
      <h2 className="text-[22px] font-semibold tracking-tight text-[#0F172A]">
        Ask the knowledge base
      </h2>
      <p className="mt-2 max-w-md text-center text-[14px] leading-6 text-[#475569]">
        Hybrid RAG · GraphRAG · Agentic reasoning across incidents, runbooks, policies, tickets, and more.
      </p>
      <div className="mt-8 w-full max-w-lg space-y-2">
        {EXAMPLE_QUERIES.map((q) => (
          <button
            key={q}
            onClick={() => onQuerySelect(q)}
            className="w-full rounded-[14px] border border-slate-200 bg-white px-4 py-3.5 text-left text-[14px] text-[#475569] shadow-sm transition-all duration-150 hover:border-brand-200 hover:bg-brand-50 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2"
          >
            <span className="mr-2 text-slate-400">↗</span>
            {q}
          </button>
        ))}
      </div>
    </div>
  );
}
