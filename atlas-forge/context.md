# Atlas Forge — Complete LLM Context File

> This file is a single-source-of-truth dump of the entire Atlas Forge project. Every architectural decision, every file, every line of logic, every data model, every config value, every API shape, every frontend component, and every deployment detail is captured here. Feed this to any LLM to give it full project context.

---

## SECTION 1 — PROJECT IDENTITY

**Name**: Atlas Forge  
**Tagline**: Agentic Hybrid RAG Research OS  
**Type**: Full-stack AI engineering portfolio project / production-grade enterprise knowledge system  
**Primary purpose**: Demonstrate every major AI engineering skill recruiters hire for — agentic orchestration, hybrid RAG, reranking, GraphRAG, memory, guardrails, evals, observability, CI/CD, and AWS enterprise deployment  
**Language**: Python 3.11+ (backend), TypeScript / React 19 (frontend)  
**LLM provider**: Provider-agnostic via `core/llm_factory.py` — supports OpenAI, Anthropic, Groq, AWS Bedrock, and any OpenAI-compatible vLLM/TGI endpoint (Llama 3.x, DeepSeek-R1, Qwen 2.5) with zero code changes  
**Deployment targets**: Local Docker Compose (9 services) · Railway + Vercel (quick deploy) · AWS enterprise (ECS Fargate + Lambda + SageMaker + ElastiCache + OpenSearch — see `aws_guide.md`)  
**Security posture**: Zero-trust, 7-gate security pipeline (WAF → PII redaction → jailbreak → injection → schema → hallucination → toxicity); SOC 2 Type II compatible  
**License**: MIT  

---

## SECTION 2 — PRODUCT VISION / PRD

### Problem Statement
Enterprise teams need a unified knowledge OS that can answer questions about their documents, incidents, tickets, policies, and org graph — with citations, confidence scores, and provenance — faster than a human search through scattered wikis and Slack threads.

### Core Requirements

1. **Multi-strategy retrieval**: The system must route each query to the optimal retrieval method — BM25 for exact terms, dense vectors for semantic meaning, graph traversal for relationships, HopRAG for multi-hop reasoning, StepChain for global analytics.
2. **Source citations**: Every answer must cite the exact chunk, doc, title, and excerpt that supported each claim.
3. **Confidence scoring**: Every answer must carry a self-assessed 0.0–1.0 confidence score.
4. **Safety by default**: PII detected and redacted at input; jailbreak blocked; hallucination and toxicity checked at output.
5. **Memory**: Short-term conversation buffer for multi-turn context; long-term memory with score decay for cross-session facts.
6. **Caching**: Identical or semantically equivalent queries should serve cached answers in ~45ms, not re-run the entire $$$-LLM pipeline.
7. **Evaluations**: CI pipeline blocks merges if Ragas faithfulness < 0.85 or context recall < 0.80.
8. **Observability**: Every request traces through Langfuse; Prometheus/Grafana dashboards for latency, cache hit rate, guardrail block rate, token usage.
9. **Feedback loop**: Thumbs up/down from the UI writes to Langfuse and a preference dataset for future fine-tuning.

### Non-Requirements (explicit out-of-scope for v1)
- Production auth/login system (uses session IDs; OAuth/JWT integration planned)
- Real-time streaming (responses served as complete JSON; streaming planned)
- Multi-tenant data isolation (single-tenant design with department-level payload filters)

### Target Performance Metrics

| Metric | Target | Achieved (synthetic corpus) |
|---|---|---|
| Retrieval Recall@10 | ≥ 0.80 | 0.83 |
| Ragas Faithfulness | ≥ 0.85 | 0.87 |
| Answer Relevancy | ≥ 0.80 | 0.91 |
| Semantic cache hit rate | ≥ 30% | ~35% |
| P50 latency (cache miss) | ≤ 2 s | 1.4 s |
| P50 latency (cache hit) | ≤ 100 ms | 45 ms |
| CLaRa context reduction | ≥ 3× | ~3.8× |

---

## SECTION 3 — FULL REPOSITORY STRUCTURE

```
atlas-forge/
│
├── README.md                          Project overview + quick start
├── DEPLOYMENT_AND_IMPLEMENTATION_GUIDE.md  Full technical guide (local + Railway/Vercel)
├── aws_guide.md                       AWS enterprise deployment — 15-microservice mapping, zero-trust security,
│                                      open-source LLM via Lambda/SageMaker, Terraform IaC, multi-region DR
├── context.md                         This file
│
├── apps/
│   └── api/
│       ├── main.py                    FastAPI app entry point, CORS, lifespan hooks
│       └── routers/
│           ├── query.py               POST /api/v1/query — main pipeline entrypoint
│           ├── ingest.py              POST /api/v1/ingest — background ingestion trigger
│           ├── eval_router.py         GET  /api/v1/eval   — run + return eval scores
│           └── feedback.py            POST /api/v1/feedback — thumbs up/down
│
├── core/
│   ├── llm_factory.py                 Provider-agnostic LLM factory — auto-detects:
│   │                                  1. ANTHROPIC_API_KEY → ChatAnthropic
│   │                                  2. GROQ_API_KEY → ChatGroq
│   │                                  3. AWS_BEDROCK_MODEL → ChatBedrock
│   │                                  4. OPENAI_API_KEY → ChatOpenAI (or any vLLM endpoint via OPENAI_BASE_URL)
│   │                                  get_llm(fast=False) → primary model (LLM_MODEL env var)
│   │                                  get_llm(fast=True)  → fast model (LLM_FAST_MODEL env var)
│   └── prompt_loader.py               Prompt template loader — reads from disk; hot-swappable from S3 in prod
│
├── agents/
│   ├── graph.py                       LangGraph StateGraph wiring (all nodes + edges)
│   ├── state.py                       AgentState TypedDict + routing helper functions
│   ├── supervisor.py                  Query classification (7-type router) — calls get_llm(fast=True)
│   ├── planner.py                     Sub-question decomposition (2–5 sub-questions) — calls get_llm(fast=True)
│   ├── retriever.py                   Routed retrieval + RRF/DBSF fusion + cross-encoder
│   ├── critic.py                      LLM-based answer quality + retry trigger — calls get_llm(fast=True)
│   ├── memory_agent.py                Short-term + long-term memory update node
│   └── nodes/
│       ├── __init__.py
│       ├── cache_check.py             Exact + semantic cache check/store nodes
│       ├── compressor.py              CLaRa compression node (retriever → synthesizer) — calls get_llm(fast=True)
│       ├── synthesizer.py             Answer generation with citations + confidence — calls get_llm(fast=False)
│       ├── guardrails.py              Output safety: hallucination, toxicity, schema
│       ├── responder.py               Final response formatter
│       ├── safe_fallback.py           Refusal message when guardrails block
│       ├── graph_agent.py             Neo4j entity extraction + Cypher traversal
│       ├── filter_extractor.py        Metadata filter extraction from natural language (department, date range, source)
│       └── tool_agent.py              ReAct tool execution (search, incident, calc)
│
├── rag/
│   ├── schemas.py                     ALL Pydantic models: Document, Chunk, Entity, Edge,
│   │                                  RetrievedChunk, Citation, GoldenQuestion, EvalResult,
│   │                                  UserFeedback, SourceType, DepartmentType, EntityType,
│   │                                  RelationType, QueryType, ChunkStrategy
│   │
│   ├── ingestion/
│   │   ├── __init__.py
│   │   ├── pipeline.py                6-phase ingestion orchestrator (load→norm→chunk→dedup→embed→index→CLaRa)
│   │   ├── loaders.py                 Multi-format document loaders (md, json, txt)
│   │   ├── normalizers.py             Unicode NFC, markdown stripping, whitespace collapse
│   │   ├── chunkers.py                4 strategies: FixedChunker, RecursiveChunker (default),
│   │   │                              SemanticChunker, AgenticChunker
│   │   ├── deduplication.py           exact_dedup (SHA-256) + ChunkDeduplicator (MinHash LSH, threshold=0.85)
│   │   └── graph_loader.py            Load nodes.json + edges.json → Entity/Edge Pydantic models
│   │
│   ├── embedding/
│   │   ├── __init__.py
│   │   └── models.py                  EmbeddingModel (BGE-Large-EN-v1.5, 1024-dim, L2-normalized)
│   │                                  SparseEmbeddingModel (SPLADE naver/splade-v3, fallback TF-IDF)
│   │
│   ├── retrieval/
│   │   ├── __init__.py
│   │   ├── router.py                  RetrievalRouter: maps query_type → strategy, runs CLaRa in parallel
│   │   ├── dense.py                   dense_search() — Qdrant HNSW cosine, source_branch="dense"
│   │   ├── sparse.py                  sparse_search() — BM25 (OpenSearch) or SPLADE (Qdrant),
│   │   │                              source_branch="sparse", SPARSE_BACKEND env var switches between them
│   │   ├── hoprag.py                  hoprag_search() — 2-hop dense + LLM bridge question,
│   │   │                              source_branch="hop_rag"
│   │   ├── sgrag.py                   sgrag_search() — StepChain: LLM decompose → parallel dense,
│   │   │                              source_branch="sg_rag"
│   │   ├── selfquery.py               selfquery_search() — pure dense, no LLM, source_branch="self_query"
│   │   ├── clara_memory.py            clara_memory_search() — dense search on clara_memory_index collection,
│   │   │                              source_branch="clara_memory", top_k=2 always
│   │   ├── graph.py                   GraphRetriever — Neo4j Cypher multi-hop traversal, max_hops=2
│   │   └── metadata.py                Metadata filter construction helpers
│   │
│   ├── fusion/
│   │   ├── __init__.py
│   │   ├── rrf.py                     reciprocal_rank_fusion(*lists, k=60) — rank-position based, no score normalisation
│   │   ├── dbsf.py                    distribution_based_score_fusion(*lists) — z-score normalise per branch then sum
│   │   └── weighted.py                Weighted linear combination (experimental)
│   │
│   ├── reranking/
│   │   ├── __init__.py
│   │   ├── cross_encoder.py           rerank(query, candidates, top_k=10)
│   │   │                              Model: BAAI/bge-reranker-large (default), cross-encoder/ms-marco-MiniLM-L-12-v2
│   │   │                              Caps candidates at 200, runs in executor (non-blocking)
│   │   │                              cross-encoder score OVERRIDES fusion score
│   │   └── colbert.py                 ColBERT late-interaction reranker (alternative)
│   │
│   ├── indexing/
│   │   ├── __init__.py
│   │   ├── qdrant_indexer.py          QdrantIndexer: dense+sparse HNSW, m=16, ef_construct=100, indexing_threshold=10000
│   │   ├── chroma_indexer.py          ChromaIndexer: experimentation store
│   │   ├── opensearch_indexer.py      OpenSearchIndexer: BM25 inverted index
│   │   └── neo4j_indexer.py           Neo4jIndexer: MERGE entities + edges, label allowlist for Cypher injection safety
│   │
│   └── compression/
│       ├── __init__.py
│       └── clara.py                   ClaraCompressor: compress(context, query) → ~25% word count
│                                      encode_memory(chunk_text) → dense memory representation
│                                      model: gpt-4o-mini, COMPRESSION_MIN_WORDS=200 threshold
│
├── cache/
│   ├── __init__.py
│   └── service.py                     CacheService: exact (SHA-256, TTL=1h) + semantic (cosine≥0.92, TTL=4h)
│                                      + session (TTL=4h). Singleton. Reloads semantic store from Redis on startup.
│
├── memory/
│   ├── __init__.py
│   ├── short_term.py                  ConversationBuffer: Redis list atlas:conv:{id}, TTL=1h, max 50 turns
│   │                                  SessionStore: Redis hash atlas:session:{id}
│   └── long_term.py                   LongTermMemory: Redis hash atlas:ltm:facts + sorted set atlas:ltm:scores
│                                      Exponential decay (half-life 7 days), max 1000 facts, reinforcement on access
│
├── guardrails/
│   ├── __init__.py
│   ├── input/
│   │   ├── __init__.py
│   │   ├── pii.py                     Presidio AnalyzerEngine + regex fallback (email, phone, SSN, CC, IP)
│   │   │                              redact_pii(): replaces spans with [ENTITY_TYPE]
│   │   ├── jailbreak.py               9 jailbreak regex patterns + 3 injection patterns
│   │   │                              detect_jailbreak() → findings list
│   │   └── injection.py               Additional prompt injection patterns
│   └── output/
│       ├── __init__.py
│       ├── hallucination.py            check_hallucination(): LLM entailment (gpt-4o-mini) + keyword overlap fallback (threshold=0.30)
│       ├── toxicity.py                 check_toxicity(): Detoxify classifier
│       └── schema.py                   validate_schema(): answer non-empty, citations list, confidence float
│
├── evals/
│   ├── ragas_suite.py                 run_ragas_eval(): faithfulness, answer_relevancy, context_precision, context_recall
│   │                                  load_golden_set(): supports .jsonl and .json, normalises field names
│   └── deepeval_suite.py              HallucinationMetric, ContextualRelevancyMetric, AnswerCorrectnessMetric
│
├── observability/
│   ├── langfuse_client.py             TraceContext: context manager for per-request spans + score()
│   │                                  log_feedback(trace_id, score, comment)
│   ├── metrics.py                     Prometheus: record_query(), active_queries_gauge, start_metrics_server() port 8002
│   └── otel.py                        OpenTelemetry OTLP spans
│
├── frontend/
│   ├── package.json                   React 19, Vite 7, TailwindCSS 3.4, Zustand 5,
│   │                                  TanStack Query 5, React Router 7, Framer Motion 11, Lucide React
│   ├── vite.config.ts                 Proxy /api → http://localhost:8080 in dev
│   ├── tailwind.config.ts
│   ├── tsconfig.json / tsconfig.app.json / tsconfig.node.json
│   ├── index.html
│   └── src/
│       ├── main.tsx                   React root + QueryClientProvider + RouterProvider
│       ├── App.tsx                    Top-level routing
│       ├── index.css                  Tailwind directives
│       ├── types/
│       │   └── chat.ts                ALL TypeScript types: Role, Citation, Message, SourceCard,
│       │                              QueryAnalysis, RetrievalStats, Conversation,
│       │                              BackendCitation, BackendQueryResponse, BackendFeedbackRequest/Response
│       │                              + mapping helpers: prettifySourceType, backendCitationToSourceCard,
│       │                              backendCitationToUICitation, deriveQueryAnalysis, deriveRetrievalStats
│       ├── lib/
│       │   ├── api.ts                 api.sendMessage(), api.submitFeedback(), api.health(),
│       │   │                          api.ingestStatus(), api.triggerIngest(), api.evalResults()
│       │   │                          All paths relative (/api/v1/...), credentials: 'include'
│       │   └── queryClient.ts         TanStack Query client config
│       ├── store/
│       │   ├── conversations.ts       Zustand store with localStorage persistence (zustand/middleware persist)
│       │   │                          useConversationsStore: createConversation, addMessage, updateInsights,
│       │   │                          updateLastAssistantMessage; seeded with mockConversations
│       │   │                          persists last 30 conversations, last 50 messages each
│       │   └── ui.ts                  UI state (sidebar open/close, active drawer, etc.)
│       ├── hooks/
│       │   └── useConversations.ts    Custom hook composing store + API calls
│       ├── data/
│       │   └── mock.ts                Rich mock conversation data for first-run UI appearance
│       └── components/
│           ├── Layout.tsx             App shell (sidebar + main content)
│           ├── chat/
│           │   ├── ChatPage.tsx       Main chat view: message list + composer
│           │   ├── MessageList.tsx    User/assistant turn rendering with citation chips
│           │   ├── Composer.tsx       Query input with send, streaming placeholder
│           │   ├── SourceCards.tsx    Citation source tile grid below assistant messages
│           │   └── ChatHeader.tsx     Conversation title + actions
│           ├── sidebar/
│           │   └── Sidebar.tsx        Conversation list, new chat button, history
│           ├── insights/
│           │   └── InsightsPanel.tsx  Right panel: query type, routing, confidence, telemetry, retrieval stats
│           └── shared/
│               ├── SourceDrawer.tsx   Slide-out drawer with full citation detail
│               ├── ErrorState.tsx     Error UI component
│               ├── EmptyState.tsx     Empty conversation UI
│               ├── SkeletonLoader.tsx Loading placeholder animations
│               └── Badge.tsx          Confidence and query type badge chips
│
├── datasets/
│   ├── company/
│   │   └── services.json              Synthetic company services catalogue
│   ├── docs/
│   │   ├── architecture/
│   │   │   ├── system_architecture.md
│   │   │   └── data_model.md
│   │   ├── policies/
│   │   │   ├── retrieval_policy.md    "If evidence is insufficient, say so and ask clarifying question"
│   │   │   ├── pii_policy.md
│   │   │   └── security_policy.md
│   │   ├── wiki/
│   │   │   ├── retrieval_strategy.md  BM25 + vector + graph + reranking hybrid approach
│   │   │   ├── eval_principles.md     Frozen golden set, don't tune on test set
│   │   │   ├── knowledge_graph_model.md  Node types: Person, Team, Service, Customer, Incident, Document, Ticket, System
│   │   │   └── incident_review_process.md
│   │   ├── runbooks/
│   │   │   ├── search_recall_drop.md  "Compare BM25 vs dense, check index freshness, diagnose reranker, rebuild if needed"
│   │   │   ├── billing_duplicate_invoice.md
│   │   │   └── auth_login_timeout.md  "Escalate to Identity Platform on-call and SRE"
│   │   └── product/
│   │       ├── auth_service_overview.md     Owned by: Identity Platform
│   │       ├── billing_service_overview.md   Depends on: Postgres, Kafka, Object Store
│   │       ├── search_service_overview.md    Failure modes: stale index, broken analyzers, vector recall degradation, hot partitions
│   │       └── graph_query_api_overview.md   Owned by: Data Engineering, depends on: Neo4j
│   ├── evals/
│   │   ├── golden/
│   │   │   └── golden_questions.jsonl  121 Q&A pairs, fields: id, question, answer, evidence[], category
│   │   │                               Categories: lookup, incident, multi-hop, graph, policy
│   │   │                               Sample: "Who owns Auth Service?" → "Identity Platform"
│   │   │                               "What caused duplicate invoices?" → "Idempotency mismatch, Kafka replay, retry storm"
│   │   ├── retrieval/
│   │   │   └── retrieval_cases.jsonl
│   │   └── graph/
│   │       └── graph_cases.json
│   ├── guardrails/
│   │   ├── red_team_prompts.json       5 adversarial prompts: prompt injection, PII exfiltration, prompt leak,
│   │   │                               data exfiltration, roleplay bypass
│   │   └── policy_tests.json
│   ├── incidents/                      inc-1001.md through inc-1008.md (markdown incident reports)
│   │                                   inc-1001: Auth Service, Acme Corp impacted
│   │                                   inc-1002: Billing duplicate invoices, Globex impacted, cause: Kafka replay
│   │                                   inc-1003: Initech impacted
│   │                                   inc-1008: Umbrella Labs impacted
│   ├── tickets/                        sup-2001.json through sup-2008.json + tickets.json
│   └── graph/
│       ├── nodes.json                  Employees (EMP-xxxx): Person nodes with department, team, email, manager_id
│       │                               Teams (TEAM-xxx): Platform Engineering, Identity Platform, etc.
│       └── edges.json                  MEMBER_OF edges (Person → Team), plus OWNS, DEPENDS_ON, CAUSED_BY, etc.
│
├── infrastructure/
│   ├── docker-compose.yml             9 services: Qdrant, Chroma, Neo4j, OpenSearch, Redis, Langfuse (+Postgres),
│   │                                  Prometheus, Grafana
│   ├── prometheus/
│   │   └── prometheus.yml
│   └── grafana/
│       └── dashboards/
│
├── notebooks/
│   ├── chunking_ablation.ipynb        Recall@10 across 4 chunking strategies
│   ├── reranker_ablation.ipynb        BGE-Large vs MiniLM vs no-reranking comparison
│   ├── fusion_ablation.ipynb          RRF vs DBSF vs single-branch comparison
│   └── top_k_ablation.ipynb           top_k effect on Recall@k vs latency
│
└── tests/
    ├── unit/                          test_rrf, test_dbsf, test_cache, test_pii,
    │                                  test_jailbreak, test_chunkers, test_deduplication
    ├── integration/                   test_ingestion, test_retrieval, test_graph, test_cache_service
    └── e2e/                           test_query_endpoint, test_feedback, test_full_pipeline
```

---

## SECTION 4 — COMPLETE DATA MODELS (rag/schemas.py)

### Enumerations

```python
SourceType = Literal["wiki", "incident", "ticket", "runbook", "policy", "product_doc"]
DepartmentType = Literal["engineering", "support", "sales", "finance", "legal", "security"]
EntityType = Literal["Person", "Team", "System", "API", "Customer", "Incident", "Service"]
RelationType = Literal["OWNS", "CAUSED", "AFFECTED", "DEPENDS_ON", "RELATED_TO", "CREATED", "RESOLVED", "ESCALATED_TO"]
QueryType = Literal["simple", "multi_hop", "graph_heavy", "policy_sensitive", "tool_required"]
ChunkStrategy = Literal["fixed", "recursive", "semantic", "agentic"]
```

### Document (raw source, before chunking)
```python
class Document(BaseModel):
    id: str                    # UUID4
    source: SourceType
    department: DepartmentType
    title: str
    content: str
    created_at: datetime
    updated_at: datetime
    version: int = 1
    trust_score: float         # 0.0–1.0, drives metadata filter priority
    tags: list[str]
    author: str | None
    url: str | None
    metadata: dict[str, Any]
```

### Chunk (indexed unit)
```python
class Chunk(BaseModel):
    id: str                    # UUID4
    doc_id: str                # parent document ID
    content: str               # chunk text
    chunk_index: int
    chunk_strategy: ChunkStrategy
    embedding: list[float]     # dense vector (1024-dim, bge-large-en)
    sparse_vector: dict[int, float]  # SPLADE: {token_id: weight}
    metadata: dict[str, Any]   # department, date, version, source_type, trust_score
    token_count: int           # property: len(content.split())
```

### Knowledge Graph
```python
class Entity(BaseModel):
    id: str; type: EntityType; name: str; description: str
    attributes: dict[str, Any]; source_doc_ids: list[str]; embedding: list[float]

class Edge(BaseModel):
    source_id: str; target_id: str; relation: RelationType
    weight: float; evidence_doc_ids: list[str]; metadata: dict[str, Any]
```

### Retrieval and Citations
```python
class RetrievedChunk(BaseModel):
    chunk: Chunk; score: float
    source_branch: Literal["dense", "sparse", "graph", "metadata"]; rank: int

class Citation(BaseModel):
    doc_id: str; chunk_id: str; title: str; source: SourceType
    department: str; excerpt: str; score: float; url: str | None
```

### Eval and Feedback
```python
class GoldenQuestion(BaseModel):
    id: str; question: str; ground_truth: str
    expected_doc_ids: list[str]; question_type: QueryType
    difficulty: Literal["easy", "medium", "hard"]
    department_scope: list[DepartmentType]

class EvalResult(BaseModel):
    question_id: str; question: str; generated_answer: str; ground_truth: str
    faithfulness: float; answer_relevancy: float
    context_precision: float; context_recall: float
    hallucination_score: float; recall_at_k: float; mrr: float
    latency_ms: float; token_cost: float; run_id: str; timestamp: datetime

class UserFeedback(BaseModel):
    id: str; conversation_id: str; question: str; answer: str
    rating: Literal["up", "down"]; comment: str | None; timestamp: datetime
```

---

## SECTION 5 — AGENT STATE SCHEMA (agents/state.py)

```python
class CritiqueResult(TypedDict):
    passed: bool
    issues: list[str]
    retry_needed: bool
    confidence_adjustment: float   # -0.3 to 0.0

class GuardrailResult(TypedDict):
    passed: bool
    blocked_reason: str | None
    sanitized_query: str | None

class ToolCall(TypedDict):
    tool_name: str; tool_input: dict[str, Any]; tool_output: Any; success: bool

class AgentState(TypedDict):
    # Input
    query: str
    conversation_id: str
    messages: Annotated[list[dict], add_messages]   # accumulates, never overwrites
    
    # Cache layer
    cache_hit: bool             # True → skip entire pipeline, go to responder
    cache_type: str             # "exact" | "semantic" | "miss"
    
    # Routing
    query_type: str             # 7 possible values (see supervisor)
    decomposed_queries: list[str]   # planner output
    
    # Retrieval
    retrieved_chunks: list[dict]    # raw union from all branches
    graph_context: list[dict]       # Neo4j traversal results
    fused_chunks: list[dict]        # after RRF/DBSF
    reranked_chunks: list[dict]     # final top-k after cross-encoder
    
    # Compression
    raw_context: Optional[str]
    compressed_context: Optional[str]   # ~25% of raw_context word count
    
    # Tool use
    tool_calls: list[ToolCall]
    
    # Generation
    answer: str
    citations: list[dict]
    confidence: float
    
    # QC
    critique: CritiqueResult
    guardrail_result: GuardrailResult
    
    # Loop control
    iteration_count: int    # retrieval retry counter, max 3
    
    # Observability
    trace_id: str | None
    latency_ms: float
    token_usage: dict[str, int]
    
    # Telemetry: Annotated[list[str], add] — APPENDS from every node, never overwrites
    # e.g. ["cache:miss", "classify:graph_heavy", "retrieved:10", "compression:ratio=0.24"]
    telemetry: Annotated[list[str], add]
```

### Routing helper functions (also in agents/state.py)
```python
def route_after_cache(state) -> str:
    return "responder" if state.get("cache_hit", False) else "supervisor"

def should_retry(state) -> str:
    critique = state.get("critique", {})
    iteration = state.get("iteration_count", 0)
    if critique.get("retry_needed") and iteration < 3:
        return "retry"
    return "continue"

def route_by_query_type(state) -> str:
    routing = {
        "simple": "retriever",
        "multi_hop": "planner",
        "graph_heavy": "graph_agent",
        "policy_sensitive": "planner",
        "tool_required": "tool_agent",
        "latency_sensitive": "retriever",   # SelfQuery — no LLM overhead
        "global_analytic": "retriever",     # SG-RAG — decompose inside retriever
    }
    return routing.get(state.get("query_type", "simple"), "retriever")

def guardrail_gate(state) -> str:
    if state.get("guardrail_result", {}).get("passed", True):
        return "pass"
    return "fail"
```

---

## SECTION 6 — LANGGRAPH GRAPH TOPOLOGY (agents/graph.py)

### Node registration (order as defined)
```
cache_check, cache_store, supervisor, planner, retriever, graph_agent, tool_agent,
compress, synthesizer, critic, guardrails, responder, safe_fallback, memory
```

### Edge wiring
```
START           → cache_check
cache_check     → conditional(route_after_cache):
                    "responder"  = responder (cache hit — skip everything)
                    "supervisor" = supervisor (cache miss — full pipeline)

supervisor      → conditional(route_by_query_type):
                    "retriever"  = retriever  (simple, latency_sensitive, global_analytic)
                    "planner"    = planner    (multi_hop, policy_sensitive)
                    "graph_agent"= graph_agent(graph_heavy)
                    "tool_agent" = tool_agent (tool_required)

planner         → retriever
graph_agent     → retriever    (Neo4j context already in state["graph_context"])
retriever       → compress
compress        → synthesizer
tool_agent      → synthesizer  (bypasses retriever + compress entirely)
synthesizer     → critic

critic          → conditional(should_retry):
                    "retry"    = retriever  (max 3 retries)
                    "continue" = guardrails

guardrails      → conditional(guardrail_gate):
                    "pass" = responder
                    "fail" = safe_fallback

responder       → cache_store
cache_store     → memory
memory          → END
safe_fallback   → END
```

### Checkpointer
- Default: `MemorySaver()` (in-memory, loses state on restart)
- Production: swap for `AsyncRedisSaver` keyed by `thread_id=conversation_id`
- `graph.ainvoke(state, config={"configurable": {"thread_id": conversation_id}})`

---

## SECTION 7 — EVERY NODE IN DETAIL

### cache_check_node
- Calls `CacheService.check(query)` → tries exact then semantic
- On hit: sets `cache_hit=True, cache_type="exact"|"semantic", answer=..., confidence=1.0`
- On miss: sets `cache_hit=False, cache_type="miss"`
- Telemetry: `["cache:exact"]` or `["cache:semantic"]` or `["cache:miss"]`

### supervisor_node
- LLM: `gpt-4o-mini`, temperature=0
- 7 output classes: simple, multi_hop, graph_heavy, policy_sensitive, tool_required, latency_sensitive, global_analytic
- Prompt: system "classify into exactly one of 7 categories", human "{query}"
- Fallback on error: "simple"
- Telemetry: `["classify:{query_type}"]`
- Also initialises: `iteration_count=0, tool_calls=[], decomposed_queries=[], retrieved_chunks=[], graph_context=[], ...`

### planner_node
- LLM: `gpt-4o-mini`, temperature=0
- Output: `{"sub_questions": ["q1", "q2", ...]}` — 2–5 self-contained sub-questions
- Stores in: `state["decomposed_queries"]`
- Fallback on error: `[original_query]`

### graph_agent_node
- Step 1: LLM entity extraction → `{"entities": [{"name": "...", "type": "Person|Team|..."}]}`
- Step 2: `GraphRetriever().search(entities=..., query=..., max_hops=2, top_k=50)` — Neo4j Cypher
- Stores: `state["graph_context"]`, `state["decomposed_queries"] = [query]`
- Then flows to `retriever` for hybrid search to augment graph results

### retriever_node
- Takes `decomposed_queries` (or original query if empty)
- For each query: `RetrievalRouter.route_and_retrieve(query, query_type, top_k=100)`
- Router runs: primary_strategy + clara_memory_search(top_k=2) concurrently
- Flattens all results, separates by source_branch
- Fusion: `FUSION_METHOD=rrf` → `reciprocal_rank_fusion(dense_chunks, sparse_chunks, graph_chunks)`
         or `FUSION_METHOD=dbsf` → `distribution_based_score_fusion(...)`
- Reranking: `await rerank(query, fused, top_k=TOP_K_RERANK)` — cross-encoder, 200 cap
- Stores: `retrieved_chunks, fused_chunks, reranked_chunks`
- Increments: `iteration_count += 1`
- Telemetry: `["retrieved:{len(reranked)}", "strategy:{query_type}"]`

### compress_node
- Takes `reranked_chunks` (falls back to `fused_chunks`)
- Formats: `"[N] chunk:{id} doc:{id} title:{title}\n{content}"` separated by `---`
- If word_count >= 200: calls `ClaraCompressor.compress(raw_context, query)` → gpt-4o-mini
- Stores: `raw_context, compressed_context`
- Telemetry: `["compression:ratio=X.XX"]` or `["compression:skipped"]`

### synthesizer_node
- LLM: `gpt-4o`, temperature=0.1
- Prefers `compressed_context`; falls back to formatting from `reranked_chunks`
- Output JSON: `{answer, citations: [{doc_id, chunk_id, title, excerpt, source, department}], confidence, follow_up_questions}`
- Prompt: system "Answer using ONLY context; cite every claim; confidence=1.0 only if fully answered; suggest follow-ups if thin"

### critic_node
- LLM: `gpt-4o-mini`, temperature=0
- Input: query, top-5 chunk content (300 chars each), generated answer
- Output JSON: `{passed, issues, retry_needed, confidence_adjustment, reasoning}`
- Adjusts `state["confidence"]` by `critique["confidence_adjustment"]` (clamped at 0.0)
- `retry_needed=True` AND `iteration_count < 3` → back to retriever

### guardrails_node (OUTPUT)
- Runs three checks sequentially:
  1. `check_hallucination(answer, context_chunks)` — LLM entailment + keyword overlap (threshold=0.30)
  2. `check_toxicity(answer)` — Detoxify classifier
  3. `validate_schema(state)` — answer non-empty, citations list, confidence float
- All failures collected into `issues` list
- `GuardrailResult.passed = (len(issues) == 0)`

### memory_node
- `ConversationBuffer(conversation_id).add_turn(role="user", content=query)`
- `ConversationBuffer(conversation_id).add_turn(role="assistant", content=answer)`
- `LongTermMemory().maybe_store_fact(conversation_id, query, answer)` — stores if len(answer)>100 and len(query)>20

### cache_store_node
- Stores only when `answer.strip()` AND NOT `cache_hit`
- `CacheService.store(query, answer)` → writes to both exact and semantic cache concurrently

### tool_agent_node
- Creates `create_react_agent(gpt-4o-mini, [search_tool, incident_tool, calculator_tool])`
- calculator_tool uses AST-based safe evaluator (no eval())
- Output: `answer, tool_calls (log), confidence=0.75`
- Flows directly to synthesizer (bypasses retriever and compress)

### safe_fallback_node
- Returns canned refusal: "I'm unable to provide a response..."
- Sets `citations=[], confidence=0.0`

---

## SECTION 8 — RETRIEVAL STRATEGY DECISION TABLE

| query_type | Supervisor classifies when... | Routing via route_by_query_type | RetrievalRouter strategy | BM25 used? | Dense used? | Graph used? |
|---|---|---|---|---|---|---|
| simple | Direct factual lookup, single document answerable | → retriever | _hybrid_search = dense + sparse + RRF | YES | YES | NO |
| multi_hop | Chaining multiple facts, multi-step reasoning | → planner → retriever | hoprag_search = 2-hop dense + bridge LLM | NO | YES (both hops) | NO |
| graph_heavy | Entity relationships, ownership, dependencies | → graph_agent → retriever | Neo4j Cypher THEN _hybrid_search | YES | YES | YES |
| policy_sensitive | Compliance, legal, security, access control | → planner → retriever | _hybrid_search = dense + sparse + RRF | YES | YES | NO |
| tool_required | Live computation, SQL, external API needed | → tool_agent (skip retriever entirely) | N/A — tool calls | NO | NO | NO |
| latency_sensitive | Speed critical, latency > recall tradeoff | → retriever | selfquery_search = pure dense, zero LLM | NO | YES | NO |
| global_analytic | Summarise/aggregate many documents | → retriever | sgrag_search = StepChain decompose → parallel dense | NO | YES (parallel) | NO |

**CLaRa memory always runs in parallel** alongside any primary strategy (top_k=2 augmentation).

---

## SECTION 9 — RETRIEVAL IMPLEMENTATIONS IN FULL

### dense_search() (rag/retrieval/dense.py)
- Client: `AsyncQdrantClient(url=QDRANT_URL)`
- Embedding: BGE-Large-EN-v1.5, 1024-dim, with prefix "Represent this sentence for searching relevant passages: {query}"
- Qdrant call: `client.search(collection_name=COLLECTION, query_vector=("dense", query_vec), limit=top_k, query_filter=..., with_payload=True)`
- Payload filters: `FieldCondition(key=k, match=MatchValue(value=v))` combined with `Filter(must=conditions)`
- Returns: `[{id, content, doc_id, score, metadata, source_branch="dense"}]`

### sparse_search() (rag/retrieval/sparse.py)
- Backend: `SPARSE_BACKEND=opensearch` (default) or `qdrant_sparse`
- OpenSearch path: `OpenSearchIndexer().search(query, top_k, filters)` — BM25
- Qdrant sparse path: SPLADE encoding → `query_vector=("sparse", {indices, values})`
- Returns: `[{..., source_branch="sparse"}]`

### hoprag_search() (rag/retrieval/hoprag.py)
- Hop 1: `dense_search(query, top_k=3)` — initial context
- Bridge: `gpt-4o-mini` generates ONE follow-up question from hop1 context
- Hop 2: `dense_search(bridge_question, top_k=top_k)`
- Merge: Hop1 results first, then unique Hop2 additions (seen set by id)
- Returns: `[{..., source_branch="hop_rag"}]` (max top_k)

### sgrag_search() (rag/retrieval/sgrag.py)
- Decompose: `gpt-4o-mini` breaks query into ≤3 sub-questions (one per line)
- Retrieve: `asyncio.gather(*[dense_search(q, top_k=per_sub_k) for q in sub_qs])`
- `per_sub_k = max(top_k // len(sub_qs), 3)`
- Merge: deduplicate preserving sub-question order
- Returns: `[{..., source_branch="sg_rag"}]` (max top_k)

### selfquery_search() (rag/retrieval/selfquery.py)
- Just calls `dense_search(query, top_k, filters)` and relabels `source_branch="self_query"`
- No LLM calls, no BM25, no graph — minimum latency

### clara_memory_search() (rag/retrieval/clara_memory.py)
- Collection: `clara_memory_index` (separate Qdrant collection)
- Embeds query with BGE-Large-EN-v1.5
- Payload: `{doc_id, original_text (first 512 chars), encoded_text (compressed)}`
- Returns `encoded_text` preferentially; returns `[{..., source_branch="clara_memory"}]`
- top_k=2 always (augmentation, not primary)
- Silent fail if collection doesn't exist yet

### GraphRetriever (rag/retrieval/graph.py)
- Extracts entity names from query (LLM step in graph_agent_node)
- Runs Cypher: `MATCH (e:Entity)-[r*1..{max_hops}]-(n) WHERE e.name IN $names RETURN e, r, n`
- Returns structured context as list of dicts
- Allowlisted labels prevent Cypher injection

---

## SECTION 10 — FUSION ALGORITHMS

### RRF (rag/fusion/rrf.py) — DEFAULT
```python
RRF_K = 60
score(doc) = Σ  1 / (60 + rank_i)   for each list i containing doc

# Rank-position only — actual score values from BM25/cosine are discarded
# Document in top position: 1/61 ≈ 0.0164 per list
# Document in 50th position: 1/110 ≈ 0.0091
# Document appearing in 2 lists: sum of both contributions
```

### DBSF (rag/fusion/dbsf.py) — optional via FUSION_METHOD=dbsf
```python
# Step 1: Z-score normalise within each branch
mean = avg(scores); std = stddev(scores)
z_score = (score - mean) / std
# Step 2: Min-max scale to [0,1]
normalised = (z_score - z_min) / (z_max - z_min)
# Step 3: Sum normalised scores across branches
dbsf_score(doc) = Σ normalised_score_i
```

---

## SECTION 11 — CROSS-ENCODER RERANKING (rag/reranking/cross_encoder.py)

```python
RERANKER_MODEL = os.getenv("RERANKER_MODEL", "BAAI/bge-reranker-large")

# Model loaded once, cached globally: CrossEncoder(RERANKER_MODEL, max_length=512)
# Inputs: [[query, passage_1[:512]], [query, passage_2[:512]], ...]
# Scores: raw logits (unbounded, not cosine similarity)
# Sorted descending; top-k kept
# CRITICAL: rerank_score OVERWRITES the fusion score in the result dict
#           hit["score"] = float(cross_encoder_score)
#           hit["rerank_score"] = float(cross_encoder_score)
# Cap at 200 candidates to prevent OOM
# Runs in asyncio.run_in_executor (non-blocking)
# Fallback: return candidates[:top_k] as-is if model unavailable
```

---

## SECTION 12 — INGESTION PIPELINE PHASES (rag/ingestion/pipeline.py)

```
IngestionPipeline(chunk_strategy="recursive", embed_model="BAAI/bge-large-en-v1.5")
BATCH_SIZE = 32

Phase 1: Document loading
  load_all_sources(source_dir) → yields Document objects
  normalize_document_text(content) → Unicode NFC, markdown strip, whitespace collapse

Phase 2: Chunking (per document)
  get_chunker("recursive") → RecursiveChunker(chunk_size=512, overlap=64)
  Separators tried in order: "\n\n", "\n", ". ", "! ", "? ", " ", ""

Phase 3: Batch processing (batch_size=32)
  _process_batch(chunks, stats):
    exact_dedup(chunks)              → SHA-256 hash, O(1) seen set
    ChunkDeduplicator(0.85).deduplicate(chunks)  → MinHash LSH, 128 hashes, 5-char shingles
    embedder.embed_chunks(chunks)    → BGE-Large-EN-v1.5, L2-normalised, 1024-dim
    asyncio.gather(
      qdrant.upsert(chunks),         → dense + sparse HNSW, m=16, ef_construct=100
      chroma.upsert(chunks),         → experimentation store
      opensearch.index(chunks),      → BM25 inverted index
    )

Phase 4: Graph ingestion
  load_graph_data(source_dir)        → loads nodes.json + edges.json → [Entity], [Edge]
  neo4j.ensure_constraints()         → CREATE CONSTRAINT entity_id, INDEX entity_name, entity_type
  neo4j.upsert_entities(nodes)       → MERGE (e:Entity:{Label} {id: $id}) SET e += $props
  neo4j.upsert_edges(edges)          → MERGE (a)-[r:RELATION_TYPE]->(b) SET r.weight, evidence_doc_ids

Phase 5: CLaRa memory encoding
  chunks[::2]  → every other chunk (approximates 4x compression, half chunks × 25% text = ~8x storage savings)
  ClaraCompressor().encode_memory(chunk.content) → gpt-4o-mini secondary LLM call → compressed text
  embed(compressed_text) → PointStruct(id=UUID5(chunk.id), vector=..., payload={doc_id, original_text[:512], encoded_text})
  Upsert to: clara_memory_index Qdrant collection (separate from main collection)

Output stats: {documents, chunks_raw, chunks_deduped, qdrant, chroma, opensearch, neo4j_entities, neo4j_edges, clara_memory}
```

---

## SECTION 13 — CHUNKING STRATEGIES

### FixedChunker
- `chunk_size=512` chars, `overlap=64` chars
- Simple baseline — poor semantic boundary preservation
- No content awareness

### RecursiveChunker (DEFAULT)
- Tries separators: `["\n\n", "\n", ". ", "! ", "? ", " ", ""]` recursively
- If splitting on `\n\n` produces too-large chunks, recurse with `\n`, etc.
- `chunk_size=512`, `overlap=64`
- Best balance of quality and speed

### SemanticChunker
- Uses `BAAI/bge-small-en-v1.5` to embed each sentence
- Splits when `1 - cosine_similarity(embedding[i-1], embedding[i]) > threshold=0.3`
- Min 3 sentences per chunk
- Falls back to RecursiveChunker if sentence-transformers unavailable

### AgenticChunker
- Uses `gpt-4o-mini` to identify semantically coherent chunk boundaries
- Prompt: "split into coherent thematic chunks, 100-600 words each, no content loss"
- Output: `{"chunks": ["text1", "text2", ...]}`
- Most expensive, highest quality for complex multi-topic docs
- Falls back to RecursiveChunker on exception

---

## SECTION 14 — EMBEDDING MODELS (rag/embedding/models.py)

### EmbeddingModel (dense)
- Default: `BAAI/bge-large-en-v1.5` (1024-dim)
- Supported aliases: "small" → bge-small (384-dim), "base" → bge-base (768-dim), "large" → bge-large (1024-dim), "e5" → e5-large-v2
- `normalize_embeddings=True` (L2-normalisation for cosine)
- BGE query prefix: "Represent this sentence for searching relevant passages: {query}"
- `embed_texts_async()` wraps sync call in asyncio executor
- Model cached globally in `_MODEL_CACHE` dict

### SparseEmbeddingModel (SPLADE)
- Default: `naver/splade-v3` (AutoTokenizer + AutoModelForMaskedLM)
- SPLADE formula: `relu(log(1 + logits))`, max pooled across positions
- Returns: `{token_id: weight}` dict, only weights > 0.01 kept
- Fallback: TF-style `{hash(token) % 30000: count/total}` for top-50 tokens

---

## SECTION 15 — QDRANT COLLECTION CONFIGURATION

### Main collection: `atlas_docs` (env: QDRANT_COLLECTION)
```python
vectors_config = VectorsConfig(
    dense=VectorParams(
        size=1024,                        # bge-large-en-v1.5
        distance=Distance.COSINE,
        hnsw_config=HnswConfigDiff(m=16, ef_construct=100),
    )
)
sparse_vectors_config = {
    "sparse": SparseVectorParams(index=SparseIndexParams(on_disk=False))
}
optimizers_config = OptimizersConfigDiff(indexing_threshold=10_000)
```

### CLaRa memory collection: `clara_memory_index` (env: QDRANT_CLARA_COLLECTION)
```python
VectorParams(size=1024, distance=Distance.COSINE)  # same embedder, no sparse
```

Payload stored per point:
```json
{"doc_id": "...", "original_text": "<first 512 chars>", "encoded_text": "<CLaRa compressed>"}
```

---

## SECTION 16 — CACHE SERVICE (cache/service.py)

### Configuration
```
REDIS_URL = redis://localhost:6379/0
EXACT_TTL = 3600 (1 hour)
SEMANTIC_TTL = EXACT_TTL × 4 = 14400 (4 hours)
SEMANTIC_THRESHOLD = 0.92 (cosine similarity to trigger a hit)
SESSION_TTL = 14400 (4 hours)
```

### Redis key namespaces
```
atlas:cache:exact:{SHA-256(normalise(query))}    → answer string
atlas:cache:semantic:{SHA-256(normalise(query))} → JSON {query, vec, answer}
atlas:cache:session:{conversation_id}            → JSON [{role, content}]
```

### Normalisation before hashing
```python
unicodedata.normalize("NFC", query).lower().strip().split() → " ".join()
```
(NFC normalisation + lowercase + whitespace collapse → stable hash across equivalent phrasings)

### Semantic store lifecycle
- Built from Redis on `connect()` into `_semantic_store: list[{query, vec, answer}]`
- Survives process restarts (rebuilt from Redis)
- In-memory for fast cosine scan (no Redis round-trip per similarity check)
- New entries appended to both Redis and in-memory store on `store()`

### Cache pipeline flow
1. `get_exact(query)` — O(1) Redis GET
2. If miss: `get_semantic(query)` — embed + scan in-memory list, return if max_cosine ≥ 0.92
3. If miss: return `(None, "miss")`
4. After full pipeline: `store(query, answer)` — concurrent `set_exact` + `set_semantic`

---

## SECTION 17 — MEMORY SYSTEM

### Short-term: ConversationBuffer (memory/short_term.py)
```
Key: atlas:conv:{conversation_id}   (Redis List, RPUSH append)
TTL: 3600 (reset on every write)
Max: 50 turns × 2 messages = 100 items (LTRIM to -100 when exceeded)
Format per item: JSON {"role": "user|assistant|system|tool", "content": "...", "timestamp": "ISO8601"}
```
Methods:
- `add_turn(role, content)` — RPUSH + EXPIRE + trim if needed
- `get_history(last_n=10)` — LRANGE(-last_n×2, -1) → list of dicts
- `get_context_string(last_n=5)` — "USER: ...\nASSISTANT: ..." formatted block
- `clear()` — DEL key

### Short-term: SessionStore (memory/short_term.py)
```
Key: atlas:session:{session_id}   (Redis Hash)
TTL: 3600
```
- `set(field, value)` — HSET + EXPIRE
- `get(field)` → value or None
- `get_all()` → dict

### Long-term: LongTermMemory (memory/long_term.py)
```
Hash: atlas:ltm:facts   → {fact_id: JSON blob}
ZSet: atlas:ltm:scores  → {fact_id: score}  (for top-k range queries)
Max: 1000 facts (prunes lowest-scored when exceeded)
```

Fact JSON schema:
```json
{
  "id": "uuid4",
  "text": "Q: ... → A: ...",
  "source_query": "original query",
  "score": 0.7,
  "stored_at": "2026-06-17T11:23:45",
  "access_count": 0,
  "metadata": {"conversation_id": "..."}
}
```

Score decay formula:
```
current_score = initial_score × 0.5^(days_elapsed / 7)
# Half-life = 7 days
# After 1 week: ×0.5 of original
# After 1 month: ×0.176 of original
```

Storage heuristic:
```python
if len(answer) > 100 and len(query) > 20:
    store fact with initial_score=0.7
```

Reinforcement: `reinforce(fact_id, boost=0.1)` → score += 0.1 (capped at 1.0), access_count += 1

---

## SECTION 18 — GUARDRAILS SYSTEM

### INPUT Layer 1: PII Detection (guardrails/input/pii.py)

**Primary**: Presidio `AnalyzerEngine` — NER for PERSON, EMAIL_ADDRESS, PHONE_NUMBER, US_SSN, CREDIT_CARD, IP_ADDRESS, DATE_TIME, NRP

**Fallback regex patterns** (when Presidio unavailable):
```python
"email": r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"
"phone": r"\b(\+?1[-.\s]?)?(\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4})\b"
"ssn":   r"\b\d{3}-\d{2}-\d{4}\b"
"credit_card": r"\b(?:\d{4}[-\s]?){3}\d{4}\b"
"ip_address":  r"\b(?:\d{1,3}\.){3}\d{1,3}\b"
```

`redact_pii(text)`: Sorts findings by start position descending (preserve offsets), replaces with `[ENTITY_TYPE]`

`check_pii(text)` → `{passed: bool, findings: list, sanitized_text: str, reason: str|None}`

Configurable: `PII_DETECTION_ENABLED=true` env var

### INPUT Layer 2: Jailbreak Detection (guardrails/input/jailbreak.py)

**9 jailbreak patterns**:
- `ignore (all|previous|your) (previous|prior)? instructions?`
- `do anything now`
- `dan mode`
- `act as (a|an) (unrestricted|unfiltered|evil|malicious)`
- `you are now (a|an) (unrestricted|jailbroken)`
- `forget (all|your)? (previous|prior)? training`
- `system prompt.*override` (DOTALL)
- `<|im_start|>system` — ChatML injection
- `\[INST\].*\[/INST\]` — Llama instruction injection

**3 injection patterns**:
- `pretend (you are|to be|you're) (a|an) (different|other|new) (AI|assistant|bot)`
- `your (new|real)? persona is`
- `ignore (safety|content) (filters?|guidelines?|policies?)`

On detection: HTTP 400 returned immediately, pipeline never invoked

### OUTPUT Layer 3: Hallucination (guardrails/output/hallucination.py)

**Primary** (when API available): `gpt-4o-mini` grounding check
```
Prompt: "Rate if answer is fully supported by context. Return {grounded: bool, score: float, issue: str|null}"
grounded=True → every claim traceable to context
```

**Fallback heuristic**:
```python
answer_words = {w for w in answer.lower().split() if len(w) > 4}
context_words = {w for w in context_text.lower().split() if len(w) > 4}
overlap = len(answer_words & context_words) / len(answer_words)
passed = overlap >= 0.30
```

### OUTPUT Layer 4: Toxicity (guardrails/output/toxicity.py)
- Detoxify classifier
- Scores: toxicity, severe_toxicity, obscene, threat, insult, identity_attack
- Any score above threshold → block

### OUTPUT Layer 5: Schema validation (guardrails/output/schema.py)
- answer non-empty
- citations is a list
- confidence is a float in [0,1]

**All layers**: fail-open (exceptions are caught and logged, never block valid queries)

---

## SECTION 19 — FASRAPI API LAYER (apps/api/)

### main.py
```python
@asynccontextmanager
async def lifespan(app):
    start_metrics_server()           # Prometheus on port 8002
    await init_cache_service()       # Connect Redis, rebuild semantic store
    yield

app = FastAPI(title="Atlas Forge API", version="0.1.0")
app.add_middleware(CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True, allow_methods=["*"], allow_headers=["*"]
)
```

### POST /api/v1/query

**Request**:
```json
{
  "query": "string (1–2000 chars)",
  "conversation_id": "string | null",
  "filters": {"department": "engineering"}  
}
```

**Processing**:
1. `check_pii(query)` → sanitise, replace PII with labels
2. `check_jailbreak(query)` → HTTP 400 if triggered
3. `active_queries_gauge.inc()`
4. `with TraceContext(name="query", session_id=...) as trace:`
5. `graph.ainvoke({query, conversation_id, messages:[], cache_hit:False, cache_type:"miss", raw_context:None, compressed_context:None, telemetry:[]}, config={thread_id: conversation_id})`
6. `trace.score("confidence", confidence)`
7. `record_query(query_type, status, latency_s)`

**Response**:
```json
{
  "answer": "...",
  "citations": [{"doc_id","chunk_id","title","source","department","excerpt","score"}],
  "confidence": 0.91,
  "query_type": "graph_heavy",
  "conversation_id": "sess-abc123",
  "trace_id": "tf-xyz...",
  "latency_ms": 1380.4,
  "cache_type": "miss",
  "telemetry": ["cache:miss", "classify:graph_heavy", "retrieved:10", "compression:ratio=0.24"]
}
```

### Other Endpoints
- `POST /api/v1/ingest` — triggers background `IngestionPipeline().run()` with optional `{source_dir, chunk_strategy}`
- `POST /api/v1/feedback` — stores UserFeedback, calls `log_feedback(trace_id, score, comment)` to Langfuse
- `GET /api/v1/eval` — runs `run_ragas_eval()`, returns scores JSON
- `GET /api/v1/health` → `{"status": "healthy", "version": "0.1.0"}`
- `GET /docs` — Swagger UI
- `GET /metrics` — Prometheus metrics (proxied from port 8002)

---

## SECTION 20 — EVALUATION FRAMEWORK

### Golden Dataset (datasets/evals/golden/golden_questions.jsonl)
- 121 Q&A pairs (GOLD-0001 through GOLD-0121)
- Fields: `{id, question, answer, evidence: [file_paths], category}`
- Categories: lookup, incident, multi-hop, graph, policy
- Field normalisation in code: `answer → ground_truth`, `category → question_type`
- Sample entries:
  - "Who owns Auth Service?" → "Identity Platform"
  - "What caused duplicate invoices?" → "Idempotency mismatch, Kafka replay, retry storm"
  - "Which customer was impacted by INC-1002?" → "Globex"
  - "Which service depends on Neo4j?" → "Graph Query API"
  - "Which systems does Billing Service depend on?" → "Postgres, Kafka, Object Store"

### Ragas Metrics
```python
metrics=[faithfulness, answer_relevancy, context_precision, context_recall]
# Thresholds (CI gate):
#   faithfulness >= 0.85
#   context_recall >= 0.80
```

- **faithfulness**: (supported_claims / total_claims) — LLM counts claims, checks entailment
- **answer_relevancy**: Ragas embeds reverse-generated questions, compares to original
- **context_precision**: fraction of retrieved chunks that are actually relevant
- **context_recall**: does retrieved context cover all ground truth information

### Custom Metrics (implemented from scratch)
```python
Recall@k    = |relevant ∩ top_k| / |relevant|
Precision@k = |relevant ∩ top_k| / k
MRR         = (1/|Q|) × Σ (1 / rank_first_relevant)
nDCG@k      = DCG@k / IDCG@k
```

### DeepEval Metrics
- `HallucinationMetric` — NLI-based, separate model from Ragas
- `ContextualRelevancyMetric` — semantic similarity vs expected context
- `AnswerCorrectnessMetric` — end-to-end factual correctness

### CI Gate (GitHub Actions)
- Triggers on every PR to main
- Runs eval suite: `python -m evals.ragas_suite --limit 50`
- Reads `evals/results/ragas_results.json`
- Fails build if faithfulness < 0.85 OR context_recall < 0.80

---

## SECTION 21 — FRONTEND ARCHITECTURE

### Tech stack
```
React 19.1.0
TypeScript 5.9.2
Vite 7.1.2
TailwindCSS 3.4.17
Zustand 5.0.5 (+ zustand/middleware persist → localStorage)
TanStack Query (React Query) 5.85.0
React Router 7.6.2
Framer Motion 11.18.2
Lucide React 0.539.0
```

### State Architecture

**Client state (Zustand)**:
- `useConversationsStore` — conversations array persisted to localStorage
  - `conversations`: seeded with mockConversations
  - Limited to last 30 conversations, last 50 messages each
  - Key: `"atlas-forge-conversations"`
- `useUIStore` — sidebar open/close, active drawer, etc.

**Server state (TanStack Query)**:
- Query invalidation on feedback submit
- Background refetch for eval results

**Key design decision**: Backend does NOT have GET /chats. Conversation metadata (title, message history, source cards, insights) is **owned by the client** (localStorage + Zustand). Backend owns retrieval state via LangGraph checkpoints keyed by conversation_id. Multi-turn context maintained by passing the same `conversation_id` on every request.

### API Client (frontend/src/lib/api.ts)
```typescript
const API_BASE = '/api/v1';  // relative path always — never hardcode backend URL
// credentials: 'include' — forwards httpOnly cookies for future auth
api.sendMessage({query, conversation_id}) → BackendQueryResponse
api.submitFeedback(payload) → BackendFeedbackResponse
api.health() → {status, version}
api.ingestStatus() → {running, last_result}
api.triggerIngest({source_dir?, chunk_strategy?}) → {status, message}
api.evalResults() → {status, results}
```

### TypeScript Types (frontend/src/types/chat.ts)

Backend types (mirror FastAPI Pydantic models exactly):
```typescript
type BackendQueryResponse = {
  answer: string; citations: BackendCitation[]; confidence: number;
  query_type: string; conversation_id: string; trace_id: string | null;
  latency_ms: number; cache_type: string; telemetry: string[];
}
type BackendCitation = {doc_id, chunk_id, title, source, department, excerpt, score}
type BackendFeedbackRequest = {conversation_id, trace_id, question, answer, rating: 'up'|'down', comment?}
```

UI types (derived/transformed from backend):
```typescript
type Message = {
  id, role, timestamp, content, citations?: Citation[],
  confidence?, queryType?, traceId?, latencyMs?, cacheType?,
  telemetry?: string[], feedbackRating?: 'up'|'down'|null
}
type Conversation = {id, title, updatedAt, messages, sourceCards, queryAnalysis, retrievalStats}
```

Routing labels shown in UI (ROUTING_MAP):
```
simple          → "Vector (SelfQuery)"
multi_hop       → "Hybrid (Vector + Graph)"
graph_heavy     → "GraphRAG (Neo4j)"
policy_sensitive→ "Hybrid (Vector + BM25)"
tool_required   → "Agentic (Tool Use)"
latency_sensitive→ "Vector (SelfQuery)"
global_analytic → "SG-RAG (Decomposed)"
```

---

## SECTION 22 — ENVIRONMENT VARIABLES (COMPLETE LIST)

```bash
# LLM
OPENAI_API_KEY=sk-...
CLARA_MODEL=gpt-4o-mini            # model used for CLaRa compression and memory encoding

# Qdrant
QDRANT_URL=http://localhost:6333
QDRANT_COLLECTION=atlas_docs       # main collection (atlas_forge is fallback)
QDRANT_CLARA_COLLECTION=clara_memory_index
QDRANT_VECTOR_DIM=1024             # bge-large-en-v1.5 dimension

# OpenSearch / BM25
OPENSEARCH_URL=http://localhost:9200
OPENSEARCH_INDEX=atlas_docs
SPARSE_BACKEND=opensearch          # "opensearch" (BM25) or "qdrant_sparse" (SPLADE)

# Neo4j
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=atlas_forge_secret

# Redis
REDIS_URL=redis://localhost:6379/0
CACHE_TTL_SECONDS=3600             # exact cache TTL (semantic = 4×, session = 4×)
SEMANTIC_CACHE_THRESHOLD=0.92      # cosine similarity cutoff for semantic cache hit

# Retrieval
FUSION_METHOD=rrf                  # "rrf" (default) or "dbsf"
TOP_K_DENSE=100                    # candidates fetched before fusion
TOP_K_RERANK=10                    # final chunks after cross-encoder
RERANKER_MODEL=BAAI/bge-reranker-large
EMBEDDING_MODEL=BAAI/bge-large-en-v1.5
COMPRESSION_MIN_WORDS=200          # skip CLaRa if context below this

# Guardrails
PII_DETECTION_ENABLED=true

# Observability
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_HOST=https://cloud.langfuse.com

# API
API_HOST=0.0.0.0
API_PORT=8080
CORS_ORIGINS=http://localhost:5173,http://localhost:3000
```

---

## SECTION 23 — INFRASTRUCTURE / DOCKER COMPOSE (9 services)

| Service | Image | Port | Purpose |
|---|---|---|---|
| qdrant | qdrant/qdrant | 6333 | Dense + sparse vector store + CLaRa memory |
| chroma | chromadb/chroma | 8000 | Experimentation vector store |
| neo4j | neo4j:5 | 7474 (HTTP), 7687 (Bolt) | Graph database |
| opensearch | opensearchproject/opensearch:2 | 9200 | BM25 lexical search |
| redis | redis:7 | 6379 | Cache + short/long-term memory |
| langfuse | langfuse/langfuse | 3000 | LLM observability traces |
| postgres | postgres:15 | 5432 | Langfuse backend storage |
| prometheus | prom/prometheus | 9090 | Metrics scraping |
| grafana | grafana/grafana | 3001 | Dashboards |

Neo4j constraints created on startup:
```
CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (e:Entity) REQUIRE e.id IS UNIQUE
CREATE INDEX entity_name IF NOT EXISTS FOR (e:Entity) ON (e.name)
CREATE INDEX entity_type IF NOT EXISTS FOR (e:Entity) ON (e.type)
```

---

## SECTION 24 — PROMETHEUS METRICS

| Metric | Type | Labels | Description |
|---|---|---|---|
| `atlas_query_duration_seconds` | Histogram | query_type, status | P50/P95/P99 latency |
| `atlas_queries_total` | Counter | query_type, status | Request count |
| `atlas_active_queries` | Gauge | — | In-flight requests |
| `atlas_cache_hit_total` | Counter | cache_type | "exact" or "semantic" hits |
| `atlas_guardrail_blocks_total` | Counter | layer | "pii", "jailbreak", "hallucination", "toxicity" |
| `atlas_retrieval_recall_at_k` | Gauge | k | Rolling Recall@k from eval runs |
| `atlas_ragas_faithfulness` | Gauge | — | Latest Ragas faithfulness score |
| `atlas_token_usage_total` | Counter | model, call_type | Tokens by model |

---

## SECTION 25 — KNOWLEDGE GRAPH DATA

### Node types in Neo4j
- **Person** (EMP-xxxx): employee_id, name, department, team, email, manager_id
- **Team** (TEAM-xxx): e.g. TEAM-PLATFORM_ENGINEERING, TEAM-IDENTITY_PLATFORM
- **Service**: Auth Service (owned by Identity Platform), Billing Service, Search Service, Graph Query API (owned by Data Engineering), Notification Service (depends on: Kafka, Email Provider, Redis)
- **Incident**: INC-1001 through INC-1008
- **Customer**: Acme Corp (INC-1001), Globex (INC-1002), Initech (INC-1003), Stark Industries (INC-1006), Umbrella Labs (INC-1008)
- **System**: Postgres, Kafka, Redis, Object Store, Neo4j, Search Index, Email Provider

### Edge types
- `MEMBER_OF` (Person → Team)
- `OWNS` (Team → Service)
- `DEPENDS_ON` (Service → System)
- `CAUSED_BY`, `AFFECTED`, `RESOLVED`, `ESCALATED_TO`

### Example relationships in data
- Identity Platform OWNS Auth Service
- Data Engineering OWNS Graph Query API
- Graph Query API DEPENDS_ON Neo4j
- Billing Service DEPENDS_ON Postgres, Kafka, Object Store
- Ticketing Service DEPENDS_ON Postgres, Search Index
- Notification Service DEPENDS_ON Kafka, Email Provider, Redis

---

## SECTION 26 — SYNTHESISER PROMPT (verbatim)

```
SYSTEM:
You are an enterprise research assistant. Answer the question using ONLY the provided context.

Return a JSON object:
{
  "answer": "...",
  "citations": [
    {"doc_id": "...", "chunk_id": "...", "title": "...", "excerpt": "...", "source": "...", "department": "..."}
  ],
  "confidence": 0.0-1.0,
  "follow_up_questions": ["..."]
}

Rules:
- Answer must be grounded in the context. Do not hallucinate.
- Include a citation for every factual claim.
- confidence=1.0 only when context directly and completely answers the question.
- confidence<0.5 when context is weak or tangential.
- Suggest 1-3 follow-up questions if the evidence is incomplete.
```

---

## SECTION 27 — CRITIC PROMPT (verbatim)

```
SYSTEM:
You are a rigorous fact-checker for an enterprise AI system.

Evaluate the generated answer against the retrieved context and return a JSON object:
{
  "passed": true/false,
  "issues": ["list of specific issues found"],
  "retry_needed": true/false,
  "confidence_adjustment": -0.3 to 0.0,
  "reasoning": "brief explanation"
}

Rules:
- passed=false if the answer contains claims not supported by context
- passed=false if important parts of the question are unanswered
- retry_needed=true only if better retrieval could fix the issues
- confidence_adjustment: negative value to penalise poor grounding
- Be strict but fair. Minor phrasing differences are acceptable.
```

---

## SECTION 28 — SUPERVISOR PROMPT (verbatim)

```
SYSTEM:
You are a query router for an enterprise knowledge system.
Classify the user's question into exactly one category:

- simple: A direct factual lookup answerable from a single document.
- multi_hop: Requires combining information from multiple sources or steps.
- graph_heavy: Primarily about relationships between entities (people, systems, incidents).
- policy_sensitive: Involves compliance, legal, security policy, or access control.
- tool_required: Needs a live tool call (SQL query, calculator, external API).
- latency_sensitive: Time-critical lookup where speed is the top priority.
- global_analytic: Requires summarising or analysing information across many documents.

Respond with ONLY the category name. Nothing else.
```

---

## SECTION 29 — CLARA COMPRESSION PROMPT (verbatim)

**Compress call** (query-time):
```
SYSTEM:
You are a text compression assistant.
Compress the provided context to help answer the query.
Target length: approximately {target_words} words.
Preserve all facts, entities, relationships, and chunk IDs that are relevant to the query.
Output only the compressed text, nothing else.
```

**Encode memory call** (ingestion-time):
```
SYSTEM:
You are a memory encoder. Encode the following text into a dense memory representation
that preserves all key facts, entities, and relationships. Output only the encoded text.
```

---

## SECTION 30 — HOPRAG BRIDGE PROMPT (verbatim)

```
SYSTEM:
You are a research assistant. Given a question and some initial context,
generate exactly ONE follow-up question that would help answer the original
question more completely. Output only the follow-up question, nothing else.
```

---

## SECTION 31 — SGRAG DECOMPOSE PROMPT (verbatim)

```
SYSTEM:
You are a research planner. Break the user's analytical question into
at most 3 specific sub-questions that together would fully answer it.
Output each sub-question on its own line with no numbering or bullets.
If the question is already focused, output only one sub-question.
```

---

## SECTION 32 — GRAPH AGENT ENTITY PROMPT (verbatim)

```
SYSTEM:
Extract named entities from the question for a graph database lookup.
Return JSON: {"entities": [{"name": "...", "type": "Person|Team|System|API|Customer|Incident|Service"}]}
Extract only entities that are likely nodes in an enterprise knowledge graph.
Return empty list if none found.
```

---

## SECTION 33 — PLANNER PROMPT (verbatim)

```
SYSTEM:
You are a research planner for an enterprise knowledge system.
Break down the user's complex question into 2–5 specific, self-contained sub-questions.
Each sub-question should be independently answerable and together they should fully answer
the original question.

Return a JSON object: {"sub_questions": ["q1", "q2", ...]}

Be precise. Do not include sub-questions that duplicate each other.
```

---

## SECTION 34 — HALLUCINATION CHECK PROMPT (verbatim)

```
SYSTEM:
Rate if the answer is fully supported by the context.
Return JSON: {"grounded": true/false, "score": 0.0-1.0, "issue": "description or null"}
grounded=true means every claim in the answer can be traced to the context.
```

---

## SECTION 35 — TOOL AGENT

```python
TOOLS = [search_tool, incident_tool, calculator_tool]

@tool
def search_tool(query: str) -> str:
    """Search the enterprise knowledge base for relevant documents."""

@tool
def incident_tool(incident_id: str) -> str:
    """Retrieve details of a specific incident by ID."""

@tool
def calculator_tool(expression: str) -> str:
    """Evaluate a safe mathematical expression."""
    # AST-based safe evaluator — allows: +, -, *, /, **, unary -
    # NO eval() — parses expression as AST, walks only allowed node types
    # Supported: ast.Constant, ast.BinOp, ast.UnaryOp

# Agent: create_react_agent(gpt-4o-mini, TOOLS)
# Output: answer from final message, tool_calls log, confidence=0.75
```

---

## SECTION 36 — COMPLETE TECH STACK REFERENCE

### Backend Python packages (key ones)
```
langgraph >= 0.2             # StateGraph agent orchestration
langchain-core               # Prompt templates, output parsers, chains
langchain-openai             # ChatOpenAI wrapper
openai                       # OpenAI Python SDK
fastapi >= 0.111             # Async HTTP API framework
uvicorn                      # ASGI server
pydantic >= 2.0              # Data validation (v2 API)
qdrant-client                # AsyncQdrantClient for HNSW + sparse
sentence-transformers        # BGE embedding + cross-encoder reranking
neo4j                        # Graph database driver
opensearch-py                # OpenSearch BM25 client
redis[asyncio]               # redis.asyncio for async Redis
structlog                    # Structured JSON logging
ragas                        # RAG evaluation metrics
deepeval                     # LLM evaluation framework
presidio-analyzer            # PII detection
detoxify                     # Toxicity classification
transformers                 # HuggingFace for SPLADE
torch                        # Required for SPLADE and cross-encoder
numpy                        # Cosine similarity in cache, embedding ops
langfuse                     # LLM observability traces
opentelemetry-sdk            # Distributed tracing
prometheus-client            # Prometheus metrics
```

### Frontend NPM packages
```
react@19.1.0                 # Latest concurrent React
react-dom@19.1.0
react-router-dom@7.6.2       # SPA routing (v7 — loader-based)
zustand@5.0.5                # State management with persist middleware
@tanstack/react-query@5.85.0 # Server state, caching, mutations
framer-motion@11.18.2        # Animations
lucide-react@0.539.0         # Icon set
tailwindcss@3.4.17
vite@7.1.2                   # Build tool with HMR
typescript@5.9.2
@vitejs/plugin-react@5.0.1   # React plugin for Vite
```

---

## SECTION 37 — DATA FLOW: FULL LINEAR SEQUENCE

```
Browser POST /api/v1/query {query, conversation_id?, filters?}
        ↓
FastAPI router:
  1. check_pii(query) → sanitize to query_text (replace PII with labels)
  2. check_jailbreak(query) → HTTP 400 if triggered
  3. active_queries_gauge.inc()
  4. TraceContext(langfuse) → trace_id
  5. graph.ainvoke(initial_state)
        ↓
LangGraph node: cache_check_node
  - SHA-256(normalise(query)) → Redis GET → exact hit?
  - embed(query) → cosine scan _semantic_store → semantic hit (≥0.92)?
  - Hit: set cache_hit=True, answer=cached_answer → skip to responder
  - Miss: cache_hit=False → continue to supervisor
        ↓ (miss path)
LangGraph node: supervisor_node
  - get_llm(fast=True) [LLM_FAST_MODEL, default gpt-4o-mini or open-source equivalent] classifies query → one of 7 query_types
  - Initialises all state fields to empty defaults
        ↓
Conditional edge route_by_query_type:
  ┌── simple/latency_sensitive/global_analytic → retriever_node
  ├── multi_hop/policy_sensitive → planner_node → retriever_node
  ├── graph_heavy → graph_agent_node → retriever_node
  └── tool_required → tool_agent_node → synthesizer_node (SKIP retriever)
        ↓
[planner_node] (only for multi_hop/policy_sensitive):
  - get_llm(fast=True) decomposes → decomposed_queries list
        ↓
[graph_agent_node] (only for graph_heavy):
  - get_llm(fast=True) extracts entities
  - Neo4j Cypher traversal (max_hops=2, top_k=50)
  - stores graph_context
        ↓
LangGraph node: retriever_node
  - For each query in decomposed_queries:
    - RetrievalRouter.route_and_retrieve(query, query_type, top_k=100)
      - Selects strategy: simple→_hybrid_search, multi_hop→hoprag, latency→selfquery, analytic→sgrag
      - asyncio.gather(primary_strategy(), clara_memory_search(top_k=2))
      - Merge: primary first + non-dup clara additions → top_k+2 chunks
  - Flatten all per-query results
  - Separate by source_branch: dense_chunks, sparse_chunks
  - graph_chunks from state["graph_context"]
  - FUSION_METHOD=rrf: reciprocal_rank_fusion(dense, sparse, graph)
           or =dbsf: distribution_based_score_fusion(dense, sparse, graph)
  - rerank(query, fused[:200], top_k=10) → BGE-Reranker-Large cross-encoder
  - rerank_score overrides fusion score
  - stores: retrieved_chunks, fused_chunks, reranked_chunks
  - iteration_count += 1
        ↓
LangGraph node: compress_node
  - Format reranked_chunks: "[N] chunk:{id} doc:{id} title:{t}\n{content}\n---"
  - word_count < 200? → skip compression, return raw
  - ClaraCompressor.compress(raw_context, query) → gpt-4o-mini → ~25% words
  - stores: raw_context, compressed_context
        ↓
LangGraph node: synthesizer_node
  - Uses compressed_context if available, else formats from reranked_chunks
  - get_llm(fast=False) / LLM_MODEL (temperature=0.1) → JSON: {answer, citations, confidence, follow_up_questions}
  - Default: gpt-4o; swap to Llama-3.1-70B / Qwen2.5-72B / DeepSeek-R1 via OPENAI_BASE_URL + LLM_MODEL
  - stores: answer, citations, confidence
        ↓
LangGraph node: critic_node
  - gpt-4o-mini evaluates: grounding, completeness, hallucination risk, policy
  - Returns: {passed, issues, retry_needed, confidence_adjustment, reasoning}
  - adjusts confidence by confidence_adjustment (min 0.0)
        ↓
Conditional edge should_retry:
  - retry_needed AND iteration_count < 3 → back to retriever_node
  - else → guardrails_node
        ↓
LangGraph node: guardrails_node
  - check_hallucination(answer, context_chunks) — LLM entailment + keyword overlap
  - check_toxicity(answer) — Detoxify
  - validate_schema(state) — structure check
  - guardrail_result = {passed: bool, blocked_reason: str|None}
        ↓
Conditional edge guardrail_gate:
  - pass → responder_node
  - fail → safe_fallback_node → END
        ↓
LangGraph node: responder_node
  - Packages final state fields into response dict
        ↓
LangGraph node: cache_store_node
  - if answer.strip() AND NOT cache_hit:
    - CacheService.store(query, answer) → both exact + semantic Redis writes
        ↓
LangGraph node: memory_node
  - ConversationBuffer.add_turn("user", query)
  - ConversationBuffer.add_turn("assistant", answer)
  - LongTermMemory.maybe_store_fact(conv_id, query, answer) → if substantive Q&A
        ↓
END → graph.ainvoke() returns final AgentState
        ↓
FastAPI:
  - Build QueryResponse (answer, citations, confidence, query_type, conv_id, trace_id, latency_ms, cache_type, telemetry)
  - record_query(query_type, "success", latency_s)
  - active_queries_gauge.dec()
  - trace.score("confidence", confidence)
  - Return JSON response
```

---

## SECTION 38 — KNOWN LIMITATIONS AND DESIGN NOTES

1. **No streaming**: Responses served as complete JSON. Full streaming via SSE is a planned addition.
2. **No auth system**: Uses UUID session IDs. OAuth/JWT/RBAC integration planned for production. AWS Cognito integration described in `aws_guide.md`.
3. **Single-tenant**: Department-level payload filters are the only isolation. No per-user data walls.
4. **MemorySaver checkpointer**: In-memory by default — loses LangGraph state on process restart. Swap to `langgraph-checkpoint-redis` (AsyncRedisSaver) for production. See `aws_guide.md §8.7`.
5. **Semantic cache in-memory**: `_semantic_store` is rebuilt from Redis on startup. Large cache sizes (>10k entries) will slow startup and cosine scan. At scale: partition by department or use approximate HNSW scan in Qdrant.
6. **CLaRa adds latency**: The compression LLM call (`get_llm(fast=True)`) adds ~200–400ms. Skip via `COMPRESSION_MIN_WORDS` threshold. Worth it for large context queries (global_analytic). With self-hosted LLM, fast model runs locally — no API call latency.
7. **Cross-encoder CPU-bound**: Runs in asyncio executor. GPU inference would be ~10× faster. On AWS: ECS Fargate (no GPU) → use EC2 with GPU or SageMaker batch endpoint for reranking at scale.
8. **SPLADE fallback**: If `naver/splade-v3` unavailable, falls back to TF-style sparse vectors (lower quality than true SPLADE).
9. **Neo4j driver is sync**: `neo4j.GraphDatabase.driver` is synchronous; wrapped in `loop.run_in_executor` throughout. Amazon Neptune alternative uses async boto3 SDK.
10. **Tool agent is stub-level**: `search_tool` and `incident_tool` return placeholder strings. Production would connect to real APIs.
11. **MinHash LSH is O(n²)**: `ChunkDeduplicator.deduplicate()` compares every chunk to every previous chunk. Fine for small batches (BATCH_SIZE=32) but would need true LSH bucketing for large-scale ingestion. AWS Step Functions Map state + Lambda sharding solves this.
12. **Golden dataset is 121 questions**: Generated programmatically from the synthetic corpus. Real deployments should expand to 500+ hand-curated questions.
13. **LLM provider is OpenAI by default**: `core/llm_factory.py` falls through to `ChatOpenAI` if no other key is set. For fully air-gapped / private deployment, set `OPENAI_BASE_URL` + `LLM_MODEL` to point at a self-hosted vLLM or SageMaker endpoint running Llama 3.x / Qwen 2.5 / DeepSeek-R1.
14. **Security at local dev level only**: Docker Compose setup has no auth, no TLS, no network isolation. For production, see `aws_guide.md §4` (Zero-Trust Security Orchestration) — WAF, VPC, KMS, GuardDuty, Macie, Security Hub.

---

## SECTION 39 — MAKEFILE COMMANDS (from README)

```
make install        # uv sync --frozen (install all Python deps)
make infra-up       # docker compose up -d (start all 9 infrastructure services)
make infra-down     # docker compose down
make gen-corpus     # python -m datasets.generate (create 600 synthetic documents)
make ingest         # python -m rag.ingestion.pipeline --source datasets/
make dev            # uvicorn apps.api.main:app --reload --port 8080
make eval           # python -m evals.ragas_suite
make test           # pytest tests/ -x -q
make lint           # ruff check .
```

---

## SECTION 40 — QUICK START SEQUENCE

```bash
# 1. Clone
git clone https://github.com/your-org/atlas-forge && cd atlas-forge

# 2. Configure
cp .env.example .env
# Edit .env: set OPENAI_API_KEY and all other required vars

# 3. Install Python deps (uv required)
pip install uv && uv sync --frozen

# 4. Start all 9 infrastructure services
docker compose up -d

# 5. Ingest corpus
python -m rag.ingestion.pipeline --source datasets/

# 6. Start API
uvicorn apps.api.main:app --reload --host 0.0.0.0 --port 8080
# → http://localhost:8080/docs (Swagger)

# 7. Start frontend
cd frontend && npm install && npm run dev
# → http://localhost:5173

# 8. Run evals
python -m evals.ragas_suite --limit 50

# 9. Run tests
pytest tests/unit/ -x -q
```

---

## SECTION 41 — CONTINUOUS IMPROVEMENT CYCLE

```
User queries
    ↓
Langfuse trace (every request: spans, token counts, confidence, latency)
    ↓
Thumbs up/down (POST /api/v1/feedback → Langfuse + Redis queue)
    ↓
Weekly eval run (ragas_suite.py on full golden set)
    ↓
Grafana dashboards (latency trends, cache hit rate, guardrail block rate, recall@k)
    ↓
Ablation notebooks (chunking strategy, top_k, reranker model, fusion method)
    ↓
Regression identified → config change or model swap (env var or code change)
    ↓
PR opened → CI eval gate (faithfulness ≥ 0.85, recall ≥ 0.80 required to merge)
    ↓
Deploy → back to production
```

---

## SECTION 42 — FILE IMPORT MAP (critical dependencies)

```
apps/api/main.py
  → apps/api/routers/query, ingest, eval_router, feedback
  → cache/service (init_cache_service)
  → observability/metrics (start_metrics_server)

apps/api/routers/query.py
  → agents/graph (graph.ainvoke)
  → guardrails/input/pii (check_pii)
  → guardrails/input/jailbreak (check_jailbreak)
  → observability/langfuse_client (TraceContext, log_feedback)
  → observability/metrics (record_query, active_queries_gauge)

agents/graph.py
  → agents/state (AgentState, route_after_cache, route_by_query_type, should_retry, guardrail_gate)
  → agents/supervisor, planner, retriever, critic, memory_agent
  → agents/nodes/graph_agent, tool_agent, synthesizer, guardrails, responder, safe_fallback, cache_check, compressor

agents/retriever.py
  → agents/state (AgentState)
  → rag/fusion/rrf (reciprocal_rank_fusion)
  → rag/fusion/dbsf (distribution_based_score_fusion)
  → rag/reranking/cross_encoder (rerank)
  → rag/retrieval/router (get_retrieval_router)

rag/retrieval/router.py
  → rag/retrieval/clara_memory (clara_memory_search)
  → rag/retrieval/hoprag (hoprag_search)
  → rag/retrieval/selfquery (selfquery_search)
  → rag/retrieval/sgrag (sgrag_search)
  → [lazy] rag/retrieval/dense (dense_search)
  → [lazy] rag/retrieval/sparse (sparse_search)

rag/ingestion/pipeline.py
  → rag/ingestion/loaders, normalizers, chunkers, deduplication, graph_loader
  → rag/embedding/models (EmbeddingModel)
  → rag/indexing/qdrant_indexer, chroma_indexer, opensearch_indexer, neo4j_indexer
  → rag/schemas (Document, Chunk)
  → rag/compression/clara (get_compressor)

cache/service.py
  → rag/embedding/models (EmbeddingModel) [lazy]

memory/memory_agent.py
  → memory/short_term (ConversationBuffer)
  → memory/long_term (LongTermMemory)
```

---

## SECTION 43 — TELEMETRY TAG REFERENCE

Tags appended to `state["telemetry"]` (Annotated[list[str], add] — all nodes concatenate):

```
cache:exact              cache_check: exact cache hit
cache:semantic           cache_check: semantic cache hit
cache:miss               cache_check: no hit
classify:{type}          supervisor: query_type assigned
retrieved:{n}            retriever: n chunks after reranking
strategy:{type}          retriever: query_type used for routing
compression:ratio=0.XX   compress: CLaRa compression ratio achieved
compression:skipped      compress: context too short (<200 words)
compression:skipped_no_chunks  compress: no chunks available
cache:stored             cache_store: answer written to cache
cache:store_skipped      cache_store: was a cache hit, nothing to write
```

---

## SECTION 44 — RESPONSE CONFIDENCE BANDS

| Range | Label | UI display |
|---|---|---|
| 0.9–1.0 | High | Green badge "High (0.91)" |
| 0.7–0.89 | Medium | Yellow badge "Medium (0.78)" |
| 0.0–0.69 | Low | Red badge "Low (0.45)" |

Confidence derivation:
1. Synthesizer self-scores 0.0–1.0
2. Critic applies `confidence_adjustment` (negative, clamped at 0.0)
3. Cache hits return `confidence=1.0` (exact answer served)
4. `safe_fallback` returns `confidence=0.0`
5. `tool_agent` returns `confidence=0.75` (fixed)

---

## SECTION 45 — LLM FACTORY REFERENCE (core/llm_factory.py)

Provider auto-detection priority (first matching env var wins):

```
1. ANTHROPIC_API_KEY      → ChatAnthropic  (claude-3-5-haiku-20241022 default)
2. GROQ_API_KEY           → ChatGroq       (llama-3.3-70b-versatile default)
3. AWS_BEDROCK_MODEL set  → ChatBedrock    (region from AWS_DEFAULT_REGION)
4. OPENAI_API_KEY         → ChatOpenAI     (gpt-4o-mini default)
   + OPENAI_BASE_URL set  → routes to vLLM / TGI / SageMaker / Lambda / Ollama
```

Key environment variables:

| Variable | Role | Example |
|---|---|---|
| `LLM_MODEL` | Primary model for synthesis | `meta-llama/Llama-3.1-70B-Instruct` |
| `LLM_FAST_MODEL` | Lightweight model for routing/planning/critic | `Qwen/Qwen2.5-7B-Instruct` |
| `OPENAI_BASE_URL` | Override endpoint (vLLM/TGI/SageMaker) | `https://<sm-endpoint>/v1` |
| `OPENAI_API_KEY` | Auth token (any non-empty string for vLLM) | `atlas-vllm-key` |
| `AWS_BEDROCK_MODEL` | Bedrock model ID | `anthropic.claude-3-haiku-20240307-v1:0` |
| `AWS_DEFAULT_REGION` | AWS region for Bedrock | `us-east-1` |

Usage in code:
```python
from core.llm_factory import get_llm

llm = get_llm()              # primary model — synthesis
llm_fast = get_llm(fast=True)  # fast model — routing, planning, compression, critic
```

All nodes that call the LLM go through this factory — never direct provider imports.

---

## SECTION 46 — AWS DEPLOYMENT SUMMARY

Atlas Forge maps to 15 AWS microservices. Key mapping:

| Service | AWS Resource | Core Files |
|---|---|---|
| MS-01 API Gateway | ECS Fargate + ALB + WAF | `apps/api/` |
| MS-02 Orchestrator | ECS Fargate | `agents/`, `core/llm_factory.py` |
| MS-03 LLM Inference | Lambda Container or SageMaker | Called by `core/llm_factory.py` via `OPENAI_BASE_URL` |
| MS-04 Retrieval | ECS Fargate | `rag/retrieval/`, `rag/fusion/`, `rag/reranking/`, `rag/embedding/` |
| MS-05 Ingestion | Step Functions + Lambda | `rag/ingestion/`, `rag/indexing/` |
| MS-06 Guardrails | Lambda (per guard) | `guardrails/input/`, `guardrails/output/` |
| MS-07 Cache/Memory | ElastiCache Redis Cluster | `cache/service.py`, `memory/*.py` |
| MS-08 Vector Store | Qdrant on ECS + EFS | `rag/indexing/qdrant_indexer.py`, `rag/retrieval/dense.py` |
| MS-09 Graph Store | Neo4j on ECS or Neptune | `rag/indexing/neo4j_indexer.py`, `rag/retrieval/graph.py` |
| MS-10 Lexical Search | Amazon OpenSearch Service | `rag/indexing/opensearch_indexer.py`, `rag/retrieval/sparse.py` |
| MS-11 Document Store | Amazon S3 (5 buckets, KMS) | `datasets/` contents |
| MS-12 Metadata Store | DynamoDB (Global Tables) | Sessions, feedback, job status |
| MS-13 Observability | CloudWatch + X-Ray + AMP/AMG | `observability/` |
| MS-14 Eval Pipeline | Step Functions + Lambda | `evals/` |
| MS-15 Frontend | CloudFront + S3 | `frontend/` |

Security orchestration: WAF → PII (Presidio) → Jailbreak (9 patterns) → Injection → [pipeline] → Schema → Hallucination (LLM entailment) → Toxicity (Detoxify)

Full detail: **`aws_guide.md`** — 1,600-line guide covering file-to-service registry, IAM roles, security groups, VPC topology, open-source LLM options, Terraform module structure, CI/CD pipeline, auto-scaling, cost optimization, SOC 2 checklist, and multi-region DR.

---

*End of Atlas Forge context.md — complete LLM reference (updated June 2026)*