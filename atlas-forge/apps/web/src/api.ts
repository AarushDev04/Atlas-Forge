import type { QueryResponse } from "./types";

const BASE = "/api/v1";

export async function sendQuery(
  query: string,
  conversationId: string | null
): Promise<QueryResponse> {
  const res = await fetch(`${BASE}/query`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, conversation_id: conversationId }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

export async function submitFeedback(params: {
  conversationId: string;
  traceId: string | null;
  question: string;
  answer: string;
  rating: "up" | "down";
  comment?: string;
}): Promise<void> {
  await fetch(`${BASE}/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      conversation_id: params.conversationId,
      trace_id: params.traceId,
      question: params.question,
      answer: params.answer,
      rating: params.rating,
      comment: params.comment,
    }),
  });
}
