/**
 * Thin wrappers over the conversations Zustand store.
 * These keep the component API compatible with the original TanStack Query
 * hooks used in the scaffold — swapping back to real API calls later just
 * means replacing the implementation here without touching any component.
 */

import { useConversationsStore, useConversationById } from '../store/conversations';
import type { Conversation } from '../types/chat';

export function useConversations(): { data: Conversation[]; isLoading: boolean } {
  const conversations = useConversationsStore((s) => s.conversations);
  return { data: conversations, isLoading: false };
}

export function useConversation(id: string | null): {
  data: Conversation | null;
  isLoading: boolean;
  isError: boolean;
} {
  const conv = useConversationById(id);
  return { data: conv, isLoading: false, isError: false };
}
