/**
 * Client-side conversation store with localStorage persistence.
 *
 * The backend does NOT have a GET /chats endpoint — conversation metadata
 * (title, message history, source cards) is owned by the client.
 * The backend owns retrieval state via LangGraph checkpoints keyed by
 * conversation_id. Multi-turn context is maintained by passing the same
 * conversation_id on every subsequent request.
 */

import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import type { Conversation, Message, SourceCard, QueryAnalysis, RetrievalStats } from '../types/chat';

interface ConversationsState {
  conversations: Conversation[];
  createConversation: (id: string) => void;
  updateConversationTitle: (id: string, title: string) => void;
  addMessage: (convId: string, message: Message) => void;
  updateLastAssistantMessage: (convId: string, update: Partial<Message>) => void;
  updateInsights: (
    convId: string,
    sourceCards: SourceCard[],
    queryAnalysis: QueryAnalysis,
    retrievalStats: RetrievalStats,
  ) => void;
  getConversation: (id: string) => Conversation | undefined;
}

const EMPTY_ANALYSIS: QueryAnalysis = {
  queryType: '—',
  routing: '—',
  entities: [],
  intent: '—',
  confidence: '—',
};

const EMPTY_STATS: RetrievalStats = {
  totalRetrieved: 0,
  reranked: 0,
  finalContextTokens: 0,
  latency: '—',
};

function now(): string {
  return new Date().toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', hour12: true });
}

function relativeTime(): string {
  return 'Just now';
}

export const useConversationsStore = create<ConversationsState>()(
  persist(
    (set, get) => ({
      conversations: [],

      createConversation: (id: string) => {
        set((state) => ({
          conversations: [
            {
              id,
              title: 'New Conversation',
              updatedAt: relativeTime(),
              messages: [],
              sourceCards: [],
              queryAnalysis: EMPTY_ANALYSIS,
              retrievalStats: EMPTY_STATS,
            },
            ...state.conversations,
          ],
        }));
      },

      updateConversationTitle: (id: string, title: string) => {
        set((state) => ({
          conversations: state.conversations.map((c) =>
            c.id === id ? { ...c, title } : c,
          ),
        }));
      },

      addMessage: (convId: string, message: Message) => {
        set((state) => ({
          conversations: state.conversations.map((c) =>
            c.id === convId
              ? { ...c, messages: [...c.messages, message], updatedAt: relativeTime() }
              : c,
          ),
        }));
      },

      updateLastAssistantMessage: (convId: string, update: Partial<Message>) => {
        set((state) => ({
          conversations: state.conversations.map((c) => {
            if (c.id !== convId) return c;
            const msgs = [...c.messages];
            const lastIdx = msgs.length - 1;
            if (lastIdx >= 0 && msgs[lastIdx].role === 'assistant') {
              msgs[lastIdx] = { ...msgs[lastIdx], ...update };
            }
            return { ...c, messages: msgs };
          }),
        }));
      },

      updateInsights: (convId, sourceCards, queryAnalysis, retrievalStats) => {
        set((state) => ({
          conversations: state.conversations.map((c) =>
            c.id === convId ? { ...c, sourceCards, queryAnalysis, retrievalStats } : c,
          ),
        }));
      },

      getConversation: (id: string) => {
        return get().conversations.find((c) => c.id === id);
      },
    }),
    {
      name: 'atlas-forge-conversations',
      // Limit storage: keep only last 30 conversations, last 50 messages each
      partialize: (state) => ({
        conversations: state.conversations.slice(0, 30).map((c) => ({
          ...c,
          messages: c.messages.slice(-50),
        })),
      }),
    },
  ),
);

// Convenience selector: sorted by updatedAt (most recent first)
export function useConversationById(id: string | null): Conversation | null {
  return useConversationsStore((s) =>
    id ? s.conversations.find((c) => c.id === id) ?? null : null,
  );
}

export { now };
