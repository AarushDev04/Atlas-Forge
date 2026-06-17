import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Layers, Plus, Search, BookOpen, Database, BarChart2, Code2, Settings, ChevronDown, X } from 'lucide-react';
import { AnimatePresence, motion } from 'framer-motion';
import { useConversationsStore } from '../../store/conversations';
import { useUIStore } from '../../store/ui';
import type { Conversation } from '../../types/chat';

const WORKSPACE_ITEMS = [
  { label: 'Knowledge', icon: BookOpen, path: '/knowledge' },
  { label: 'Data Sources', icon: Database, path: '/sources' },
  { label: 'Evaluations', icon: BarChart2, path: '/evals' },
  { label: 'Playground', icon: Code2, path: '/playground' },
  { label: 'Settings', icon: Settings, path: '/settings' },
];

function ChatItem({ conv, active, onClick }: { conv: Conversation; active: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className={`group w-full rounded-[10px] px-3 py-2.5 text-left transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-1 focus-visible:ring-offset-[#0B1220] ${
        active ? 'bg-white/10 text-white' : 'text-[#94A3B8] hover:bg-white/5 hover:text-[#E2E8F0]'
      }`}
      aria-current={active ? 'page' : undefined}
    >
      <div className="truncate text-[13px] font-medium leading-snug">{conv.title}</div>
      <div className="mt-0.5 text-[11px] text-slate-500">{conv.updatedAt}</div>
    </button>
  );
}

function SidebarContent({ onClose }: { onClose?: () => void }) {
  const [localSearch, setLocalSearch] = useState('');
  const { activeConvId, setActiveConvId } = useUIStore();
  const conversations = useConversationsStore((s) => s.conversations);
  const navigate = useNavigate();

  const filtered = conversations.filter((c) =>
    c.title.toLowerCase().includes(localSearch.toLowerCase()),
  );

  function handleNewChat() {
    navigate('/chat/new');
    onClose?.();
  }

  function handleSelectChat(id: string) {
    setActiveConvId(id);
    navigate(`/chat/${id}`);
    onClose?.();
  }

  return (
    <div className="flex h-full flex-col bg-[#0B1220] text-[#E2E8F0]">
      {/* Brand */}
      <div className="flex items-center justify-between px-5 pb-4 pt-5">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-[10px] bg-brand-600 shadow-[0_4px_12px_rgba(37,99,235,0.35)]">
            <Layers size={17} className="text-white" />
          </div>
          <div>
            <div className="text-[14px] font-semibold text-white">Atlas Forge</div>
            <div className="text-[11px] text-slate-500">RAG workspace</div>
          </div>
        </div>
        {onClose && (
          <button onClick={onClose} className="rounded-lg p-1.5 text-slate-500 transition hover:bg-white/5 hover:text-slate-300 lg:hidden" aria-label="Close navigation">
            <X size={16} />
          </button>
        )}
      </div>

      {/* New chat */}
      <div className="px-4">
        <button
          onClick={handleNewChat}
          className="flex w-full items-center justify-between rounded-[10px] bg-brand-600 px-4 py-2.5 text-[13px] font-medium text-white shadow-[0_4px_12px_rgba(37,99,235,0.25)] transition hover:bg-brand-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-2 focus-visible:ring-offset-[#0B1220]"
          aria-label="Start new chat (⌘K)"
        >
          <span className="flex items-center gap-2"><Plus size={15} /> New Chat</span>
          <kbd className="rounded-md bg-white/15 px-1.5 py-0.5 text-[10px] font-medium">⌘K</kbd>
        </button>
      </div>

      {/* Search */}
      <div className="px-4 pt-3">
        <label className="flex items-center gap-2 rounded-[10px] border border-white/8 bg-white/5 px-3 py-2.5">
          <Search size={14} className="shrink-0 text-slate-500" aria-hidden="true" />
          <input
            type="search"
            value={localSearch}
            onChange={(e) => setLocalSearch(e.target.value)}
            className="w-full bg-transparent text-[13px] text-[#E2E8F0] outline-none placeholder:text-slate-600"
            placeholder="Search chats…"
            aria-label="Search conversations"
          />
        </label>
      </div>

      {/* Scrollable content */}
      <div className="mt-4 flex min-h-0 flex-1 flex-col overflow-y-auto px-4">
        <div>
          <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-600">Recent Chats</div>
          {filtered.length === 0 ? (
            <p className="py-3 text-center text-[12px] text-slate-600">No chats found</p>
          ) : (
            <div className="space-y-0.5">
              {filtered.map((conv) => (
                <ChatItem key={conv.id} conv={conv} active={activeConvId === conv.id} onClick={() => handleSelectChat(conv.id)} />
              ))}
            </div>
          )}
        </div>

        <div className="mt-5">
          <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-600">Workspace</div>
          <nav aria-label="Workspace navigation">
            <ul className="space-y-0.5">
              {WORKSPACE_ITEMS.map(({ label, icon: Icon, path }) => (
                <li key={label}>
                  <button
                    onClick={() => { navigate(path); onClose?.(); }}
                    className="flex w-full items-center gap-3 rounded-[10px] px-3 py-2.5 text-left text-[13px] text-[#94A3B8] transition hover:bg-white/5 hover:text-[#E2E8F0] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-1 focus-visible:ring-offset-[#0B1220]"
                  >
                    <Icon size={15} aria-hidden="true" /> {label}
                  </button>
                </li>
              ))}
            </ul>
          </nav>
        </div>
      </div>

      {/* User profile */}
      <div className="border-t border-white/8 px-4 py-4">
        <button className="flex w-full items-center gap-3 rounded-[14px] bg-white/5 px-3 py-2.5 transition hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-1 focus-visible:ring-offset-[#0B1220]">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-slate-700 text-[12px] font-semibold text-white" aria-hidden="true">AJ</div>
          <div className="min-w-0 flex-1 text-left">
            <div className="truncate text-[13px] font-medium text-white">Avery Johnson</div>
            <div className="truncate text-[11px] text-slate-500">Platform Team</div>
          </div>
          <ChevronDown size={14} className="shrink-0 text-slate-600" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}

export function Sidebar() {
  const { sidebarOpen, setSidebarOpen } = useUIStore();
  return (
    <>
      <aside className="hidden w-[288px] shrink-0 lg:flex lg:flex-col" aria-label="Main navigation">
        <SidebarContent />
      </aside>
      <AnimatePresence>
        {sidebarOpen && (
          <>
            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }} className="fixed inset-0 z-40 bg-black/40 lg:hidden" onClick={() => setSidebarOpen(false)} aria-hidden="true" />
            <motion.div initial={{ x: '-100%' }} animate={{ x: 0 }} exit={{ x: '-100%' }} transition={{ type: 'spring', stiffness: 320, damping: 32 }} className="fixed inset-y-0 left-0 z-50 w-[288px] lg:hidden">
              <SidebarContent onClose={() => setSidebarOpen(false)} />
            </motion.div>
          </>
        )}
      </AnimatePresence>
    </>
  );
}
