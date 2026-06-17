import { useRef, useEffect } from 'react';
import { motion } from 'framer-motion';
import { ThumbsUp, ThumbsDown, Bot, Clock, Zap } from 'lucide-react';
import { Badge, ScorePill, SourceTypeBadge, QueryTypeBadge, CacheTypeBadge } from '../shared/Badge';
import { ThinkingIndicator } from '../shared/SkeletonLoader';
import { InlineError } from '../shared/ErrorState';
import type { Message } from '../../types/chat';

interface MessageListProps {
  messages: Message[];
  isGenerating: boolean;
  error: string | null;
  onFeedback: (id: string, rating: 'up' | 'down') => void;
  onSourceClick: (sourceId: string) => void;
  feedbackMap: Record<string, 'up' | 'down'>;
}

function UserMessage({ message }: { message: Message }) {
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2 }} className="flex gap-4 rounded-[14px] border border-[#E2E8F0] bg-[#F7F8FA] p-5">
      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-slate-200 text-[13px] font-semibold text-[#475569]" aria-hidden="true">AJ</div>
      <div className="min-w-0 flex-1">
        <div className="flex items-center justify-between gap-3">
          <span className="text-[14px] font-semibold text-[#0F172A]">You</span>
          <time className="text-[12px] text-[#94A3B8]">{message.timestamp}</time>
        </div>
        <p className="mt-2.5 text-[14px] leading-7 text-[#0F172A]">{message.content}</p>
      </div>
    </motion.div>
  );
}

function renderMarkdown(content: string) {
  const lines = content.split('\n');
  const elements: React.ReactNode[] = [];
  let tableRows: string[] = [];

  function flushTable() {
    if (tableRows.length === 0) return;
    const dataRows = tableRows.filter((r) => !r.match(/^\|\s*[-:]+/));
    if (dataRows.length < 2) { tableRows = []; return; }
    const headers = dataRows[0].split('|').filter(Boolean).map((c) => c.trim());
    const rows = dataRows.slice(1);
    elements.push(
      <div key={`table-${elements.length}`} className="mt-4 overflow-x-auto rounded-[10px] border border-[#E2E8F0]">
        <table className="w-full text-[13px]">
          <thead className="bg-[#F7F8FA]">
            <tr>{headers.map((h, i) => <th key={i} className="px-4 py-2.5 text-left text-[12px] font-semibold text-[#475569]">{h}</th>)}</tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {rows.map((row, i) => (
              <tr key={i} className="hover:bg-[#F7F8FA]">
                {row.split('|').filter(Boolean).map((cell, j) => <td key={j} className="px-4 py-2.5 text-[13px] text-[#0F172A]">{cell.trim()}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>,
    );
    tableRows = [];
  }

  function formatInline(text: string): React.ReactNode[] {
    return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
      part.startsWith('**') && part.endsWith('**')
        ? <strong key={i} className="font-semibold text-[#0F172A]">{part.slice(2, -2)}</strong>
        : <span key={i}>{part}</span>,
    );
  }

  lines.forEach((line, i) => {
    if (line.startsWith('|')) { tableRows.push(line); return; }
    flushTable();
    if (line.trim() === '') { elements.push(<br key={i} />); return; }
    if (line.startsWith('- ') || line.startsWith('* ')) {
      elements.push(<li key={i} className="ml-5 list-disc text-[14px] leading-7 text-[#475569]">{formatInline(line.slice(2))}</li>);
    } else {
      elements.push(<p key={i} className="text-[14px] leading-7 text-[#475569]">{formatInline(line)}</p>);
    }
  });
  flushTable();
  return elements;
}

interface AssistantMessageProps {
  message: Message;
  onFeedback: (id: string, rating: 'up' | 'down') => void;
  onSourceClick: (sourceId: string) => void;
  feedback?: 'up' | 'down';
}

function AssistantMessage({ message, onFeedback, onSourceClick, feedback }: AssistantMessageProps) {
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2 }} className="flex gap-4 rounded-[14px] border border-[#E2E8F0] bg-white p-5 shadow-[0_2px_8px_rgba(15,23,42,0.04)]">
      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-brand-600" aria-hidden="true">
        <Bot size={18} className="text-white" />
      </div>
      <div className="min-w-0 flex-1">
        {/* Header */}
        <div className="flex items-center justify-between gap-3">
          <span className="text-[14px] font-semibold text-[#0F172A]">Atlas Forge</span>
          <time className="text-[12px] text-[#94A3B8]">{message.timestamp}</time>
        </div>

        {/* Meta badges row */}
        {(message.queryType || message.cacheType || message.confidence != null || message.latencyMs != null) && (
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {message.queryType && <QueryTypeBadge queryType={message.queryType} />}
            {message.cacheType && <CacheTypeBadge cacheType={message.cacheType} />}
            {message.confidence != null && (
              <Badge variant={message.confidence >= 0.9 ? 'success' : message.confidence >= 0.75 ? 'warning' : 'danger'}>
                {(message.confidence * 100).toFixed(0)}% confidence
              </Badge>
            )}
            {message.latencyMs != null && (
              <span className="inline-flex items-center gap-1 text-[11px] text-[#94A3B8]">
                <Clock size={10} /> {(message.latencyMs / 1000).toFixed(2)}s
              </span>
            )}
          </div>
        )}

        {/* Content */}
        <div className="mt-3 space-y-1">{renderMarkdown(message.content)}</div>

        {/* Citations */}
        {message.citations && message.citations.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-2">
            {message.citations.map((c) => (
              <button key={c.sourceId} onClick={() => onSourceClick(c.sourceId)} className="group inline-flex items-center gap-1.5 rounded-full border border-[#E2E8F0] bg-[#F7F8FA] px-3 py-1 text-[12px] text-[#475569] transition hover:border-brand-200 hover:bg-brand-50 hover:text-brand-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500" title={`Open source: ${c.title}`}>
                <SourceTypeBadge type={c.type} />
                <span className="max-w-[160px] truncate">{c.title}</span>
                {c.score && <ScorePill score={c.score} />}
              </button>
            ))}
          </div>
        )}

        {/* Telemetry (collapsible) */}
        {message.telemetry && message.telemetry.length > 0 && (
          <details className="mt-3">
            <summary className="cursor-pointer text-[11px] text-[#94A3B8] hover:text-[#475569] focus-visible:outline-none">
              <Zap size={10} className="mr-1 inline" />
              Pipeline telemetry
            </summary>
            <div className="mt-2 flex flex-wrap gap-1.5 rounded-[8px] border border-[#E2E8F0] bg-[#F7F8FA] p-2">
              {message.telemetry.map((t, i) => (
                <code key={i} className="rounded px-1.5 py-0.5 text-[10px] bg-slate-200 text-slate-600 font-mono">{t}</code>
              ))}
            </div>
          </details>
        )}

        {/* Feedback */}
        <div className="mt-4 flex items-center gap-1">
          <button onClick={() => onFeedback(message.id, 'up')} disabled={!!feedback} className={`rounded-[8px] p-1.5 transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${feedback === 'up' ? 'bg-green-100 text-green-600' : 'text-[#94A3B8] hover:bg-slate-100 hover:text-[#475569] disabled:opacity-50'}`} aria-label="Mark as helpful" aria-pressed={feedback === 'up'}>
            <ThumbsUp size={14} />
          </button>
          <button onClick={() => onFeedback(message.id, 'down')} disabled={!!feedback} className={`rounded-[8px] p-1.5 transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${feedback === 'down' ? 'bg-red-100 text-red-500' : 'text-[#94A3B8] hover:bg-slate-100 hover:text-[#475569] disabled:opacity-50'}`} aria-label="Mark as not helpful" aria-pressed={feedback === 'down'}>
            <ThumbsDown size={14} />
          </button>
        </div>
      </div>
    </motion.div>
  );
}

export function MessageList({ messages, isGenerating, error, onFeedback, onSourceClick, feedbackMap }: MessageListProps) {
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isGenerating]);

  if (messages.length === 0 && !isGenerating) return null;

  return (
    <div className="space-y-3" role="log" aria-live="polite" aria-label="Conversation messages">
      {messages.map((m) =>
        m.role === 'user' ? (
          <UserMessage key={m.id} message={m} />
        ) : (
          <AssistantMessage key={m.id} message={m} onFeedback={onFeedback} onSourceClick={onSourceClick} feedback={feedbackMap[m.id]} />
        ),
      )}
      {isGenerating && <ThinkingIndicator />}
      {error && <InlineError message={error} />}
      <div ref={bottomRef} />
    </div>
  );
}
