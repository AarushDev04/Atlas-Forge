// ─── Internal UI types ────────────────────────────────────────────────────────

export type Role = 'user' | 'assistant' | 'system';

/** Displayed inline in an assistant message as a clickable source chip. */
export type Citation = {
  sourceId: string;   // chunk_id from the backend
  title: string;
  type: string;       // prettified source type: "Incident Report", "Runbook", etc.
  score?: number;
  department?: string;
  excerpt?: string;
};

export type Message = {
  id: string;
  role: Role;
  timestamp: string;
  content: string;
  citations?: Citation[];
  confidence?: number;
  // Live backend fields — populated after a real API call
  queryType?: string;       // "multi_hop" | "graph_heavy" | "simple" | …
  traceId?: string | null;
  latencyMs?: number;
  cacheType?: string;       // "exact" | "semantic" | "miss"
  telemetry?: string[];     // e.g. ["cache:miss", "retrieved:12", ...]
  feedbackRating?: 'up' | 'down' | null;
};

export type SourceCard = {
  id: string;
  title: string;
  type: string;
  score: number;
  snippet: string;
  department?: string;
};

export type QueryAnalysis = {
  queryType: string;
  routing: string;
  entities: string[];
  intent: string;
  confidence: string;
  cacheType?: string;
};

export type RetrievalStats = {
  totalRetrieved: number;
  reranked: number;
  finalContextTokens: number;
  latency: string;
};

export type Conversation = {
  id: string;
  title: string;
  updatedAt: string;
  messages: Message[];
  sourceCards: SourceCard[];
  queryAnalysis: QueryAnalysis;
  retrievalStats: RetrievalStats;
};

// ─── Backend API types (match FastAPI response models exactly) ─────────────────

/** Maps to CitationResponse in apps/api/routers/query.py */
export type BackendCitation = {
  doc_id: string;
  chunk_id: string;
  title: string;
  source: string;         // "incident" | "wiki" | "runbook" | "policy" | "ticket" | "product_doc"
  department: string;
  excerpt: string;
  score: number;
  // Extended provenance metadata (may be null when not available)
  page_index?: number | null;     // position of chunk within document
  author?: string | null;         // document author
  created_at?: string | null;     // document creation date (ISO 8601)
  url?: string | null;            // source URL or file path
  version?: number | null;        // document version
  trust_score?: number | null;    // ingestion-time source reliability score (0–1)
  relevance_note?: string | null; // LLM explanation of why this chunk was cited
};

/** Maps to QueryResponse in apps/api/routers/query.py */
export type BackendQueryResponse = {
  answer: string;
  citations: BackendCitation[];
  confidence: number;
  query_type: string;
  conversation_id: string;
  trace_id: string | null;
  latency_ms: number;
  cache_type: string;   // "exact" | "semantic" | "miss"
  telemetry: string[];
};

/** Maps to FeedbackRequest in apps/api/routers/feedback.py */
export type BackendFeedbackRequest = {
  conversation_id: string;
  trace_id: string | null;
  question: string;
  answer: string;
  rating: 'up' | 'down';
  comment?: string;
};

/** Maps to FeedbackResponse in apps/api/routers/feedback.py */
export type BackendFeedbackResponse = {
  status: string;
  feedback_id: string;
};

// ─── Mapping helpers ──────────────────────────────────────────────────────────

const SOURCE_TYPE_MAP: Record<string, string> = {
  incident: 'Incident Report',
  wiki: 'Documentation',
  runbook: 'Runbook',
  policy: 'Policy Document',
  ticket: 'Support Ticket',
  product_doc: 'Product Documentation',
};

export function prettifySourceType(raw: string): string {
  return SOURCE_TYPE_MAP[raw.toLowerCase()] ?? raw;
}

const ROUTING_MAP: Record<string, string> = {
  simple: 'Vector (SelfQuery)',
  multi_hop: 'Hybrid (Vector + Graph)',
  graph_heavy: 'GraphRAG (Neo4j)',
  policy_sensitive: 'Hybrid (Vector + BM25)',
  tool_required: 'Agentic (Tool Use)',
  latency_sensitive: 'Vector (SelfQuery)',
  global_analytic: 'SG-RAG (Decomposed)',
};

const INTENT_MAP: Record<string, string> = {
  simple: 'Factual Lookup',
  multi_hop: 'Multi-hop Reasoning',
  graph_heavy: 'Graph Traversal',
  policy_sensitive: 'Policy Lookup',
  tool_required: 'Tool-assisted',
  latency_sensitive: 'Fast Retrieval',
  global_analytic: 'Global Analysis',
};

/** Map a backend citation to a UI SourceCard */
export function backendCitationToSourceCard(c: BackendCitation): SourceCard {
  return {
    id: c.chunk_id,
    title: c.title,
    type: prettifySourceType(c.source),
    score: c.score,
    snippet: c.excerpt,
    department: c.department,
  };
}

/** Map a backend citation to a UI Citation (for inline message chips) */
export function backendCitationToUICitation(c: BackendCitation): Citation {
  return {
    sourceId: c.chunk_id,
    title: c.title,
    type: prettifySourceType(c.source),
    score: c.score,
    department: c.department,
    excerpt: c.excerpt,
  };
}

/** Parse telemetry strings to extract numeric values */
function parseTelemetryNumber(telemetry: string[], prefix: string): number {
  const tag = telemetry.find((t) => t.startsWith(`${prefix}:`));
  if (!tag) return 0;
  const val = parseInt(tag.split(':')[1] ?? '0', 10);
  return isNaN(val) ? 0 : val;
}

/** Derive a QueryAnalysis object from a backend response */
export function deriveQueryAnalysis(r: BackendQueryResponse): QueryAnalysis {
  const conf = r.confidence;
  const confLabel = conf >= 0.9 ? 'High' : conf >= 0.7 ? 'Medium' : 'Low';
  return {
    queryType: r.query_type.replace(/_/g, '-'),
    routing: ROUTING_MAP[r.query_type] ?? 'Hybrid',
    entities: [],  // Would require NER — filled from telemetry if available
    intent: INTENT_MAP[r.query_type] ?? 'General',
    confidence: `${confLabel} (${conf.toFixed(2)})`,
    cacheType: r.cache_type,
  };
}

/** Derive a RetrievalStats object from a backend response */
export function deriveRetrievalStats(r: BackendQueryResponse): RetrievalStats {
  const totalRetrieved = parseTelemetryNumber(r.telemetry, 'retrieved');
  const reranked = parseTelemetryNumber(r.telemetry, 'reranked');
  // Rough token estimate: ~4 chars per token
  const finalContextTokens = Math.round(r.answer.length / 4 + r.citations.reduce((acc, c) => acc + c.excerpt.length / 4, 0));

  return {
    totalRetrieved: totalRetrieved || r.citations.length,
    reranked: reranked || r.citations.length,
    finalContextTokens,
    latency: `${(r.latency_ms / 1000).toFixed(2)}s`,
  };
}
