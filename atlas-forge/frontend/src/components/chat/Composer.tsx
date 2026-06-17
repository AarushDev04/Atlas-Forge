import { useRef, useState, useEffect } from 'react';
import { ArrowUp, SlidersHorizontal, Wrench, ChevronDown, Check } from 'lucide-react';

const TOOLS = ['Search', 'Graph', 'SQL', 'Memory'] as const;
type Tool = (typeof TOOLS)[number];

function ToolsDropdown({ enabled, onChange }: { enabled: Tool[]; onChange: (tools: Tool[]) => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function onClickOutside(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    if (open) document.addEventListener('mousedown', onClickOutside);
    return () => document.removeEventListener('mousedown', onClickOutside);
  }, [open]);

  function toggle(tool: Tool) {
    onChange(enabled.includes(tool) ? enabled.filter((t) => t !== tool) : [...enabled, tool]);
  }

  return (
    <div ref={ref} className="relative">
      <button onClick={() => setOpen((v) => !v)} className="flex items-center gap-1.5 rounded-[10px] border border-[#E2E8F0] bg-white px-3 py-2 text-[13px] font-medium text-[#475569] transition hover:bg-[#F7F8FA] hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500" aria-haspopup="true" aria-expanded={open}>
        <Wrench size={13} className="text-slate-400" aria-hidden="true" />
        Tools
        {enabled.length > 0 && <span className="ml-0.5 flex h-4 w-4 items-center justify-center rounded-full bg-brand-100 text-[10px] font-semibold text-brand-700">{enabled.length}</span>}
        <ChevronDown size={12} aria-hidden="true" />
      </button>
      {open && (
        <div className="absolute bottom-full left-0 z-20 mb-1.5 w-40 rounded-[14px] border border-[#E2E8F0] bg-white py-1.5 shadow-[0_10px_30px_rgba(15,23,42,0.12)]" role="menu">
          {TOOLS.map((tool) => (
            <button key={tool} role="menuitemcheckbox" aria-checked={enabled.includes(tool)} onClick={() => toggle(tool)} className="flex w-full items-center justify-between px-4 py-2 text-[13px] text-[#475569] transition hover:bg-[#F7F8FA] hover:text-[#0F172A]">
              {tool}
              {enabled.includes(tool) && <Check size={13} className="text-brand-600" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function Composer({ onSend, isLoading }: { onSend: (text: string, tools: Tool[]) => void; isLoading: boolean }) {
  const [value, setValue] = useState('');
  const [enabledTools, setEnabledTools] = useState<Tool[]>(['Search']);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  function adjustHeight() {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }

  function handleSend() {
    const text = value.trim();
    if (!text || isLoading) return;
    onSend(text, enabledTools);
    setValue('');
    requestAnimationFrame(() => { if (textareaRef.current) textareaRef.current.style.height = 'auto'; });
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend(); }
  }

  return (
    <div className="rounded-[18px] border border-[#E2E8F0] bg-white shadow-[0_4px_20px_rgba(15,23,42,0.06)]">
      <div className="px-4 pt-4">
        <textarea ref={textareaRef} value={value} onChange={(e) => { setValue(e.target.value); adjustHeight(); }} onKeyDown={handleKeyDown} rows={1} placeholder="Ask a question about your data…" disabled={isLoading} className="w-full resize-none bg-transparent text-[14px] leading-7 text-[#0F172A] outline-none placeholder:text-[#94A3B8] disabled:opacity-60" style={{ minHeight: '44px', maxHeight: '160px' }} aria-label="Message input" aria-multiline="true" />
      </div>
      <div className="flex items-center justify-between gap-3 border-t border-[#F1F5F9] px-4 py-3">
        <div className="flex items-center gap-2">
          <button className="flex items-center gap-1.5 rounded-[10px] border border-[#E2E8F0] bg-white px-3 py-2 text-[13px] font-medium text-[#475569] transition hover:bg-[#F7F8FA] hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500" aria-label="Filter results">
            <SlidersHorizontal size={13} className="text-slate-400" aria-hidden="true" /> Filter
          </button>
          <ToolsDropdown enabled={enabledTools} onChange={setEnabledTools} />
        </div>
        <button onClick={handleSend} disabled={!value.trim() || isLoading} className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] bg-brand-600 text-white shadow-[0_2px_8px_rgba(37,99,235,0.3)] transition hover:bg-brand-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 disabled:opacity-40 disabled:cursor-not-allowed disabled:shadow-none" aria-label="Send message">
          <ArrowUp size={16} strokeWidth={2.5} />
        </button>
      </div>
    </div>
  );
}
