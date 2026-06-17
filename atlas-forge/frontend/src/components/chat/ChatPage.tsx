import { useState, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { useUIStore } from '../../store/ui';
import { useConversationsStore } from '../../store/conversations';
import { api } from '../../lib/api';
import {
  backendCitationToSourceCard,
  backendCitationToUICitation,
  deriveQueryAnalysis,
  deriveRetrievalStats,
} from '../../types/chat';
import { MessageList } from './MessageList';
import { SourceCards } from './SourceCards';
import { Composer } from './Composer';
import { EmptyState } from '../shared/EmptyState';
import { MessageSkeleton } from '../shared/SkeletonLoader';
import type { Message, SourceCard } from '../../types/chat';

let msgCounter = 200;
function nextId() { return `msg-live-${++msgCounter}`; }

function newConvId() { return crypto.randomUUID(); }

interface ChatPageProps {
  convId: string;
}

export function ChatPage({ convId }: ChatPageProps) {
  const isNew = convId === 'new';
  const navigate = useNavigate();
  const { openSourceDrawer } = useUIStore();
  const { createConversation, addMessage, updateConversationTitle, updateInsights, getConversation } = useConversationsStore();

  const conversation = isNew ? null : getConversation(convId);

  // Local message state — initialised from store, updated live on new messages.
  // Using local state allows instant UI updates without store round-trips on every keystroke.
  const [messages, setMessages] = useState<Message[]>([]);
  const [localSourceCards, setLocalSourceCards] = useState<SourceCard[]>([]);
  const [isGenerating, setIsGenerating] = useState(false);
  const [genError, setGenError] = useState<string | null>(null);
  const [feedbackMap, setFeedbackMap] = useState<Record<string, 'up' | 'down'>>({});
  const prevConvIdRef = useRef<string | null>(null);

  // Sync from store when conversation changes
  useEffect(() => {
    if (isNew) {
      setMessages([]);
      setLocalSourceCards([]);
      setFeedbackMap({});
      setGenError(null);
      prevConvIdRef.current = null;
    } else if (conversation && conversation.id !== prevConvIdRef.current) {
      setMessages(conversation.messages);
      setLocalSourceCards(conversation.sourceCards);
      setFeedbackMap({});
      setGenError(null);
      prevConvIdRef.current = conversation.id;
    }
  }, [conversation, isNew]);

  async function handleSend(text: string) {
    setGenError(null);

    // If this is a brand-new conversation, create it in the store and navigate
    let activeConvId = convId;
    if (isNew) {
      activeConvId = newConvId();
      createConversation(activeConvId);
      // Navigate first so the URL is correct; the rest of the logic uses activeConvId
      navigate(`/chat/${activeConvId}`, { replace: true });
    }

    // Optimistic user message
    const userMsg: Message = {
      id: nextId(),
      role: 'user',
      timestamp: new Date().toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' }),
      content: text,
    };
    setMessages((prev) => [...prev, userMsg]);
    addMessage(activeConvId, userMsg);

    // Use first message as conversation title
    if (messages.length === 0) {
      const title = text.length > 60 ? text.slice(0, 57) + '…' : text;
      updateConversationTitle(activeConvId, title);
    }

    setIsGenerating(true);

    try {
      /**
       * Production path: POST /api/v1/query
       * The Vite dev server proxies /api → http://localhost:8080
       * LangGraph uses conversation_id to resume multi-turn checkpoint state.
       */
      const response = await api.sendMessage({ query: text, conversation_id: activeConvId });

      // Map backend citations to UI types
      const uiCitations = response.citations.map(backendCitationToUICitation);
      const sourceCards = response.citations.map(backendCitationToSourceCard);
      const queryAnalysis = deriveQueryAnalysis(response);
      const retrievalStats = deriveRetrievalStats(response);

      const assistantMsg: Message = {
        id: nextId(),
        role: 'assistant',
        timestamp: new Date().toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' }),
        content: response.answer,
        citations: uiCitations,
        confidence: response.confidence,
        queryType: response.query_type,
        traceId: response.trace_id,
        latencyMs: response.latency_ms,
        cacheType: response.cache_type,
        telemetry: response.telemetry,
      };

      setMessages((prev) => [...prev, assistantMsg]);
      setLocalSourceCards(sourceCards);

      // Persist to store
      addMessage(activeConvId, assistantMsg);
      updateInsights(activeConvId, sourceCards, queryAnalysis, retrievalStats);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Request failed';
      setGenError(msg);
    } finally {
      setIsGenerating(false);
    }
  }

  function handleFeedback(id: string, rating: 'up' | 'down') {
    setFeedbackMap((prev) => ({ ...prev, [id]: rating }));

    const msg = messages.find((m) => m.id === id);
    if (!msg) return;

    // POST /api/v1/feedback — fire and forget
    api.submitFeedback({
      conversation_id: isNew ? 'new' : convId,
      trace_id: msg.traceId ?? null,
      question: messages.find((m) => m.role === 'user')?.content ?? '',
      answer: msg.content,
      rating,
    }).catch(() => { /* Feedback errors are non-critical */ });
  }

  if (!isNew && !conversation) {
    return (
      <div className="flex min-h-0 flex-1 flex-col bg-[#F7F8FA]">
        <div className="min-h-0 flex-1 overflow-y-auto px-6 py-6">
          <div className="mx-auto max-w-3xl space-y-4">
            <MessageSkeleton />
            <MessageSkeleton />
          </div>
        </div>
      </div>
    );
  }

  const hasMessages = messages.length > 0;
  const showSources = !isNew && localSourceCards.length > 0 && hasMessages;

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-[#F7F8FA]">
      <div className="min-h-0 flex-1 overflow-y-auto">
        {!hasMessages && !isGenerating ? (
          <EmptyState onQuerySelect={handleSend} />
        ) : (
          <div className="mx-auto max-w-3xl space-y-4 px-6 py-6">
            <MessageList
              messages={messages}
              isGenerating={isGenerating}
              error={genError}
              onFeedback={handleFeedback}
              onSourceClick={openSourceDrawer}
              feedbackMap={feedbackMap}
            />
            {showSources && <SourceCards cards={localSourceCards} onCardClick={openSourceDrawer} />}
          </div>
        )}
      </div>
      <div className="border-t border-[#E2E8F0] bg-[#F7F8FA] px-6 py-4">
        <div className="mx-auto max-w-3xl">
          <Composer onSend={handleSend} isLoading={isGenerating} />
          <p className="mt-3 text-center text-[11px] text-[#94A3B8]">
            Atlas Forge can make mistakes. Verify important information.
          </p>
        </div>
      </div>
    </div>
  );
}
