import { useState, useRef, useEffect } from 'react';
import { Pencil, Share2, ChevronDown, Menu, PanelRightClose, PanelRightOpen, Check } from 'lucide-react';
import { useUIStore, SOURCE_SCOPES, type InsightsTab } from '../../store/ui';
import type { SourceScope } from '../../store/ui';

interface ChatHeaderProps { title: string; }

function ScopeDropdown() {
  const [open, setOpen] = useState(false);
  const { sourceScope, setSourceScope } = useUIStore();
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function onClickOutside(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    if (open) document.addEventListener('mousedown', onClickOutside);
    return () => document.removeEventListener('mousedown', onClickOutside);
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button onClick={() => setOpen((v) => !v)} className="flex items-center gap-2 rounded-[10px] border border-[#E2E8F0] bg-white px-3.5 py-2 text-[13px] font-medium text-[#475569] shadow-sm transition hover:bg-[#F7F8FA] hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500" aria-haspopup="listbox" aria-expanded={open}>
        <svg width="14" height="14" viewBox="0 0 16 16" fill="none" className="text-slate-400" aria-hidden="true"><rect x="1" y="1" width="6" height="6" rx="1.5" stroke="currentColor" strokeWidth="1.5" /><rect x="9" y="1" width="6" height="6" rx="1.5" stroke="currentColor" strokeWidth="1.5" /><rect x="1" y="9" width="6" height="6" rx="1.5" stroke="currentColor" strokeWidth="1.5" /><rect x="9" y="9" width="6" height="6" rx="1.5" stroke="currentColor" strokeWidth="1.5" /></svg>
        {sourceScope}
        <ChevronDown size={13} aria-hidden="true" />
      </button>
      {open && (
        <div className="absolute left-0 top-full z-20 mt-1.5 w-44 rounded-[14px] border border-[#E2E8F0] bg-white py-1.5 shadow-[0_10px_30px_rgba(15,23,42,0.12)]" role="listbox">
          {SOURCE_SCOPES.map((scope) => (
            <button key={scope} role="option" aria-selected={sourceScope === scope} onClick={() => { setSourceScope(scope as SourceScope); setOpen(false); }} className="flex w-full items-center justify-between px-4 py-2 text-[13px] text-[#475569] transition hover:bg-[#F7F8FA] hover:text-[#0F172A]">
              {scope}
              {sourceScope === scope && <Check size={13} className="text-brand-600" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

const TABS: InsightsTab[] = ['Context', 'Graph', 'Details'];

function TabSwitcher({ className = '' }: { className?: string }) {
  const { insightsTab, setInsightsTab } = useUIStore();
  return (
    <div className={`flex items-center gap-0.5 rounded-[10px] border border-[#E2E8F0] bg-[#F7F8FA] p-0.5 ${className}`} role="tablist" aria-label="Insights panel view">
      {TABS.map((tab) => (
        <button key={tab} role="tab" aria-selected={insightsTab === tab} onClick={() => setInsightsTab(tab)} className={`rounded-[8px] px-3 py-1.5 text-[13px] font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${insightsTab === tab ? 'bg-white text-brand-700 shadow-sm' : 'text-[#94A3B8] hover:text-[#475569]'}`}>
          {tab}
        </button>
      ))}
    </div>
  );
}

export function ChatHeader({ title }: ChatHeaderProps) {
  const [editing, setEditing] = useState(false);
  const [editValue, setEditValue] = useState(title);
  const inputRef = useRef<HTMLInputElement>(null);
  const { setSidebarOpen, insightsPanelOpen, setInsightsPanelOpen } = useUIStore();

  useEffect(() => { setEditValue(title); }, [title]);
  useEffect(() => { if (editing) inputRef.current?.focus(); }, [editing]);

  function handleEditCommit() { setEditing(false); }

  return (
    <header className="flex items-center gap-3 border-b border-[#E2E8F0] bg-white px-5 py-3.5 lg:px-6">
      <button onClick={() => setSidebarOpen(true)} className="rounded-[10px] p-2 text-[#94A3B8] transition hover:bg-slate-100 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 lg:hidden" aria-label="Open navigation">
        <Menu size={18} />
      </button>
      <div className="flex min-w-0 flex-1 items-center gap-2">
        {editing ? (
          <input ref={inputRef} value={editValue} onChange={(e) => setEditValue(e.target.value)} onBlur={handleEditCommit} onKeyDown={(e) => { if (e.key === 'Enter') handleEditCommit(); if (e.key === 'Escape') { setEditing(false); setEditValue(title); }}} className="min-w-0 flex-1 rounded-[8px] border border-brand-300 px-3 py-1.5 text-[18px] font-semibold text-[#0F172A] outline-none focus:ring-2 focus:ring-brand-500" aria-label="Edit conversation title" />
        ) : (
          <h1 className="truncate text-[18px] font-semibold tracking-tight text-[#0F172A] lg:text-[22px]">{editValue}</h1>
        )}
        <button onClick={() => setEditing((v) => !v)} className="shrink-0 rounded-[8px] p-1.5 text-[#94A3B8] transition hover:bg-slate-100 hover:text-[#475569] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500" aria-label="Edit conversation title">
          <Pencil size={14} />
        </button>
      </div>
      <div className="hidden items-center gap-2 sm:flex">
        <ScopeDropdown />
        <button className="flex items-center gap-1.5 rounded-[10px] border border-[#E2E8F0] bg-white px-3.5 py-2 text-[13px] font-medium text-[#475569] shadow-sm transition hover:bg-[#F7F8FA] hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500">
          <Share2 size={13} aria-hidden="true" /> Share
        </button>
      </div>
      <div className="hidden xl:flex xl:w-[360px] xl:items-center xl:justify-between xl:pl-4">
        <div className="h-5 w-px bg-[#E2E8F0]" aria-hidden="true" />
        <TabSwitcher className="ml-4 flex-1" />
        <button onClick={() => setInsightsPanelOpen(!insightsPanelOpen)} className="ml-2 shrink-0 rounded-[10px] p-2 text-[#94A3B8] transition hover:bg-slate-100 hover:text-[#475569] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500" aria-label={insightsPanelOpen ? 'Collapse insights panel' : 'Expand insights panel'}>
          {insightsPanelOpen ? <PanelRightClose size={16} /> : <PanelRightOpen size={16} />}
        </button>
      </div>
    </header>
  );
}
