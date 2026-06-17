export interface Citation {
  doc_id: string;
  chunk_id: string;
  title: string;
  source: string;
  department: string;
  excerpt: string;
  score: number;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  confidence?: number;
  query_type?: string;
  trace_id?: string | null;
  latency_ms?: number;
  feedback?: "up" | "down" | null;
}

export interface QueryResponse {
  answer: string;
  citations: Citation[];
  confidence: number;
  query_type: string;
  conversation_id: string;
  trace_id: string | null;
  latency_ms: number;
}
