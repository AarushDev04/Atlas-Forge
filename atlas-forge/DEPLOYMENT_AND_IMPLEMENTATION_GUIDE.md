# Atlas Forge — Deployment & Implementation Guide

> A complete technical reference covering system architecture, data flow, retrieval logic, evaluation, memory, guardrails, and production deployment for the Atlas Forge Agentic Hybrid RAG Research OS.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [System Architecture](#2-system-architecture)
3. [Data Flow: End-to-End Request Lifecycle](#3-data-flow-end-to-end-request-lifecycle)
4. [Control Flow: LangGraph State Machine](#4-control-flow-langgraph-state-machine)
5. [Retrieval Logic — Case-by-Case Decision Making](#5-retrieval-logic--case-by-case-decision-making)
6. [Fusion and Reranking: How Scores are Assigned](#6-fusion-and-reranking-how-scores-are-assigned)
7. [Ingestion Pipeline](#7-ingestion-pipeline)
8. [CLaRa Context Compression](#8-clara-context-compression)
9. [Semantic Caching Architecture](#9-semantic-caching-architecture)
10. [Agent Memory System](#10-agent-memory-system)
11. [User Context from Chat History](#11-user-context-from-chat-history)
12. [Guardrails and Safety System](#12-guardrails-and-safety-system)
13. [Evaluation Framework](#13-evaluation-framework)
14. [Internal Testing](#14-internal-testing)
15. [Retrieval Quality Assessment and Continuous Improvement](#15-retrieval-quality-assessment-and-continuous-improvement)
16. [Observability Stack](#16-observability-stack)
17. [User Login System](#17-user-login-system)
18. [Tech Stack — Detailed Reference](#18-tech-stack--detailed-reference)
19. [Product Documentation](#19-product-documentation)
20. [Deployment Guide](#20-deployment-guide)

> **AWS Enterprise Deployment:** For production AWS deployment (ECS Fargate microservices, open-source LLM via Lambda/SageMaker, zero-trust security orchestration, Terraform IaC, multi-region DR), see **[`aws_guide.md`](./aws_guide.md)**.

---

## 1. Project Overview

Atlas Forge is a **production-grade, agentic Hybrid Retrieval-Augmented Generation (RAG) system** designed as a full-stack enterprise knowledge OS. It covers every layer of a modern AI engineering pipeline and is structured to demonstrate skills relevant to senior ML/AI engineering roles.

### What it builds

Rather than a simple vector-search chatbot, Atlas Forge implements:

- **Multi-strategy retrieval** that selects the optimal search method per query type (BM25 lexical, dense vector, graph traversal, 2-hop HopRAG, StepChain decomposition)
- **Agentic orchestration** via a stateful LangGraph graph with a Supervisor, Planner, Retriever, Critic, Guardrails, and Memory node
- **Context compression** (CLaRa) that reduces LLM token usage by ~4x without losing citation integrity
- **Three-layer semantic caching** (exact hash, embedding cosine similarity, session) that achieves ~35% cache hit rate on repeated query patterns
- **Four-layer guardrails** protecting both input (PII, jailbreak) and output (hallucination, toxicity)
- **CI-gated evaluation** using Ragas and DeepEval with automatic merge blocking on eval regression
- **Full observability** with Langfuse traces, OpenTelemetry spans, and Prometheus/Grafana dashboards

### Key performance metrics (on synthetic corpus)

| Metric | Value |
|---|---|
| Retrieval Recall@10 | 0.83 |
| Ragas Faithfulness | 0.87 |
| Answer Relevancy | 0.91 |
| Semantic cache hit rate | ~35% |
| CLaRa compression ratio | ~3.8× context reduction |
| P50 latency (cache miss) | 1.4 s |
| P50 latency (cache hit) | 45 ms |

---

## 2. System Architecture

```
┌──────────────────────────────────────────────────────────────────────────┐
│                            USER (Browser)                                │
│                       React 19 + Vite + TailwindCSS                      │
└──────────────────────────┬───────────────────────────────────────────────┘
                           │  POST /api/v1/query
                           ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                          FastAPI Gateway                                 │
│  • CORS middleware                                                       │
│  • Input guardrails (PII check → redact, jailbreak → block)             │
│  • Prometheus metrics recording                                          │
│  • Langfuse trace context                                                │
└──────────────────────────┬───────────────────────────────────────────────┘
                           │  graph.ainvoke(state)
                           ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                    LangGraph StateGraph (agents/graph.py)                │
│                                                                          │
│  START → cache_check ──────────────────────────────────► responder      │
│              │ (miss)                                     ▲              │
│              ▼                                            │              │
│          supervisor (classify query type)                 │              │
│              │                                            │              │
│    ┌─────────┼──────────┬──────────────┐                 │              │
│    │         │          │              │                 │              │
│ planner  retriever  graph_agent  tool_agent              │              │
│    │         │          │              │                 │              │
│    └────────►│◄─────────┘              │                 │              │
│              │                         │                 │              │
│           compress (CLaRa)             │                 │              │
│              │                         │                 │              │
│           synthesizer ◄────────────────┘                 │              │
│              │                                            │              │
│            critic                                         │              │
│              │ (retry loop, max 3)                        │              │
│           guardrails                                      │              │
│              │                                    (fail) ▼              │
│           responder ─────────────────────────► safe_fallback            │
│              │                                                           │
│          cache_store                                                     │
│              │                                                           │
│           memory → END                                                   │
└──────────────────────────────────────────────────────────────────────────┘
                           │
          ┌────────────────┼─────────────────┐
          ▼                ▼                 ▼
     ┌─────────┐    ┌──────────┐      ┌───────────┐
     │  Qdrant  │    │ Neo4j    │      │OpenSearch │
     │(dense +  │    │(graph    │      │ (BM25/    │
     │ sparse   │    │ traversal│      │ SPLADE)   │
     │  HNSW)   │    │ Cypher)  │      │           │
     └─────────┘    └──────────┘      └───────────┘
          │
     ┌─────────┐    ┌──────────┐      ┌───────────┐
     │  Chroma  │    │  Redis   │      │ Langfuse  │
     │(expt.    │    │(cache +  │      │(traces +  │
     │ store)   │    │ memory)  │      │ feedback) │
     └─────────┘    └──────────┘      └───────────┘
```

### Repository Structure

```
atlas-forge/
├── apps/
│   └── api/
│       ├── main.py              FastAPI app entry point, CORS, lifespan
│       └── routers/
│           ├── query.py         POST /api/v1/query
│           ├── ingest.py        POST /api/v1/ingest
│           ├── eval_router.py   GET  /api/v1/eval
│           └── feedback.py      POST /api/v1/feedback
├── core/
│   ├── llm_factory.py           Provider-agnostic LLM factory — auto-detects Anthropic · Groq · Bedrock · OpenAI-compat
│   │                            Set OPENAI_BASE_URL to run any vLLM/TGI endpoint (Llama, Qwen, DeepSeek)
│   └── prompt_loader.py         Loads prompt templates from disk or S3 (hot-swap without redeploy)
│
├── agents/
│   ├── graph.py                 LangGraph StateGraph wiring
│   ├── state.py                 AgentState TypedDict + routing helpers
│   ├── supervisor.py            Query classification (7 types)
│   ├── planner.py               Sub-question decomposition
│   ├── retriever.py             Routed retrieval + fusion + reranking
│   ├── critic.py                LLM-based answer quality check
│   ├── memory_agent.py          Short-term + long-term memory update
│   └── nodes/
│       ├── cache_check.py       Exact + semantic cache check/store
│       ├── compressor.py        CLaRa compression node
│       ├── synthesizer.py       Answer generation with citations
│       ├── guardrails.py        Output safety checks
│       ├── responder.py         Final response assembly
│       ├── safe_fallback.py     Safe refusal message
│       ├── graph_agent.py       Neo4j Cypher traversal
│       ├── filter_extractor.py  Metadata filter extraction from natural language queries
│       └── tool_agent.py        ReAct tool execution (SQL, calc, search)
├── rag/
│   ├── ingestion/
│   │   ├── pipeline.py          End-to-end ingestion orchestrator
│   │   ├── loaders.py           Multi-format document loaders
│   │   ├── normalizers.py       Unicode normalisation, markdown stripping
│   │   ├── chunkers.py          Fixed, recursive, semantic, agentic chunkers
│   │   ├── deduplication.py     MinHash LSH + SHA-256 exact dedup
│   │   └── graph_loader.py      Entity/relation loader for Neo4j
│   ├── embedding/
│   │   └── models.py            BGE-Large-EN + SPLADE embedding wrappers
│   ├── retrieval/
│   │   ├── router.py            RetrievalRouter: strategy selection + CLaRa augment
│   │   ├── dense.py             Qdrant HNSW dense vector search
│   │   ├── sparse.py            OpenSearch BM25 / SPLADE sparse search
│   │   ├── hoprag.py            2-hop dense retrieval with bridge questions
│   │   ├── sgrag.py             StepChain decomposition (global analytic)
│   │   ├── selfquery.py         Pure vector, zero LLM overhead
│   │   ├── graph.py             Neo4j Cypher multi-hop traversal
│   │   └── clara_memory.py      CLaRa compressed memory index search
│   ├── fusion/
│   │   ├── rrf.py               Reciprocal Rank Fusion (RRF, k=60)
│   │   └── dbsf.py              Distribution-Based Score Fusion (DBSF)
│   ├── reranking/
│   │   ├── cross_encoder.py     BGE-Reranker-Large / sentence-transformers
│   │   └── colbert.py           ColBERT late-interaction reranker
│   ├── indexing/
│   │   ├── qdrant_indexer.py    Qdrant upsert (dense + sparse vectors)
│   │   ├── chroma_indexer.py    Chroma upsert
│   │   ├── opensearch_indexer.py OpenSearch BM25 indexing
│   │   └── neo4j_indexer.py     Neo4j entity/relation upsert
│   ├── compression/
│   │   └── clara.py             CLaRa compressor (secondary LLM call)
│   └── schemas.py               Document, Chunk Pydantic models
├── cache/
│   └── service.py               Exact + semantic + session cache (Redis)
├── memory/
│   ├── short_term.py            ConversationBuffer (Redis list, TTL=1h)
│   └── long_term.py             LongTermMemory (Redis hash + sorted set, decay)
├── guardrails/
│   ├── input/
│   │   ├── pii.py               Presidio + regex PII detection/redaction
│   │   ├── jailbreak.py         Regex + LLM jailbreak/injection detection
│   │   └── injection.py         Prompt injection patterns
│   └── output/
│       ├── hallucination.py     LLM entailment + keyword overlap check
│       ├── toxicity.py          Detoxify classifier
│       └── schema.py            Output schema validation
├── evals/
│   ├── ragas_suite.py           Ragas: faithfulness, relevancy, recall, precision
│   └── deepeval_suite.py        DeepEval: hallucination, contextual relevancy
├── observability/
│   ├── langfuse_client.py       Langfuse trace context + feedback logging
│   ├── metrics.py               Prometheus metrics (query latency, cache hits)
│   └── otel.py                  OpenTelemetry OTLP spans
├── frontend/                    React 19 + Vite + TailwindCSS chat UI
├── datasets/                    Synthetic corpus + eval golden sets
├── infrastructure/              Docker Compose + Kubernetes Helm charts
└── tests/                       Unit + integration + e2e test suites
```

---

## 3. Data Flow: End-to-End Request Lifecycle

This section traces a single user query from the browser to the response, step by step.

### Step 1 — Browser sends POST /api/v1/query

```json
{
  "query": "What caused incident INC-1003 and who was involved?",
  "conversation_id": "sess-abc123",
  "filters": { "department": "engineering" }
}
```

### Step 2 — FastAPI input guardrails

Before the LangGraph graph is invoked, the API router runs two synchronous input checks:

1. **PII check** (`guardrails/input/pii.py`): Presidio `AnalyzerEngine` scans the query for names, emails, SSNs, credit cards, IPs, and phone numbers. If found, the text is sanitised (`[EMAIL]`, `[PERSON]` redaction), and the sanitised query is forwarded to the pipeline. The original query is logged but never stored in cache.
2. **Jailbreak/injection check** (`guardrails/input/jailbreak.py`): Regex patterns scan for known jailbreak templates ("ignore previous instructions", "DAN mode", ChatML injection `<|im_start|>system`, Llama instruction format `[INST]...[/INST]`). If triggered, the API returns HTTP 400 immediately — the pipeline never executes.

### Step 3 — LangGraph graph.ainvoke()

The API calls `graph.ainvoke(initial_state)` where `initial_state` is an `AgentState` TypedDict with the sanitised query, conversation ID, and zeroed fields for all downstream state (retrieved chunks, citations, telemetry, etc.).

LangGraph uses `MemorySaver` (in-memory checkpointer; swap for Redis in production) keyed by `thread_id=conversation_id`. This means the graph can be interrupted and resumed across calls within the same conversation session.

### Step 4 — Cache check node

The first node `cache_check_node` consults the `CacheService`:

1. **Exact cache**: SHA-256(normalised(query)) → Redis lookup. O(1). TTL 1 hour.
2. **Semantic cache**: Embed the query with BGE-Large-EN, compute cosine similarity against all in-memory cached embeddings. If `max_similarity ≥ 0.92`, return the cached answer. Typically sub-50ms.

On a **hit**: The graph sets `cache_hit=True`, writes the answer into state, and the conditional edge `route_after_cache` short-circuits directly to `responder`, skipping supervisor → retrieval → synthesis entirely.

On a **miss**: The graph continues to the `supervisor` node.

### Step 5 — Supervisor (query classification)

The `supervisor_node` sends the query to `gpt-4o-mini` with a classification prompt. The LLM returns exactly one of seven query type labels:

| Label | Description |
|---|---|
| `simple` | Direct factual lookup from a single document |
| `multi_hop` | Combines information across multiple sources |
| `graph_heavy` | Entity-relationship query (who worked on what, what caused what) |
| `policy_sensitive` | Compliance, legal, security policy, access control |
| `tool_required` | Needs a live tool (SQL, calculator, external API) |
| `latency_sensitive` | Speed is the top priority — avoid LLM overhead |
| `global_analytic` | Summarise/analyse information across many documents |

The classified `query_type` is stored in state and used by all downstream routing logic.

### Step 6 — Routing from supervisor

The `route_by_query_type` conditional edge maps query types to subgraph entry nodes:

```
simple           → retriever   (direct hybrid retrieval)
multi_hop        → planner     (decompose first, then retrieve)
graph_heavy      → graph_agent (Neo4j first, then retriever)
policy_sensitive → planner     (decompose for comprehensive coverage)
tool_required    → tool_agent  (bypasses retrieval + compression)
latency_sensitive→ retriever   (SelfQuery path — no LLM overhead)
global_analytic  → retriever   (SG-RAG path — decompose inside retriever)
```

### Step 7 — Planner node (conditional)

For `multi_hop` and `policy_sensitive` queries only. The planner uses `gpt-4o-mini` to decompose the query into 2–5 self-contained sub-questions. For example:

> "What caused INC-1003 and what was the resolution timeline?" →
> 1. "What was the root cause of INC-1003?"
> 2. "When was INC-1003 first detected?"
> 3. "What was the resolution timeline for INC-1003?"

These sub-questions are stored in `state["decomposed_queries"]` and the planner node flows to the retriever.

### Step 8 — Graph agent node (conditional)

For `graph_heavy` queries only. The `graph_agent_node` generates a Cypher query, executes it against Neo4j, and stores entity/relation context in `state["graph_context"]`. It then flows to the retriever, which merges graph context with vector results.

### Step 9 — Retriever node

The most computationally intensive node. It runs:

1. **Strategy selection** via `RetrievalRouter`: maps `query_type` to the correct search function (dense, HopRAG, SG-RAG, SelfQuery).
2. **Parallel execution**: for each query in `decomposed_queries` (or just the original query), runs the primary strategy + CLaRa memory retriever concurrently via `asyncio.gather`.
3. **Fusion**: Merges dense, sparse, and graph chunks into a unified candidate pool using either RRF or DBSF (controlled by `FUSION_METHOD` env var).
4. **Cross-encoder reranking**: The fused pool (up to 200 candidates) is scored pairwise by `BAAI/bge-reranker-large`. Final top-`TOP_K_RERANK` (default 10) chunks are stored in `state["reranked_chunks"]`.

### Step 10 — Compress node (CLaRa)

The `compress_node` takes the reranked chunks, formats them with labelled headers (preserving chunk IDs and doc IDs for citation tracing), and passes the text to `ClaraCompressor.compress()`. The compressor uses a secondary LLM call to reduce context to ~25% of original word count. Compression is skipped when context is fewer than 200 words. The compressed context is stored in `state["compressed_context"]`.

### Step 11 — Synthesizer node

The `synthesizer_node` sends the compressed context (or raw if compression was skipped) plus the original query to `gpt-4o` with a structured prompt. The LLM returns JSON containing:

- `answer`: The grounded response
- `citations`: Array of `{doc_id, chunk_id, title, excerpt, source, department}`
- `confidence`: Self-assessed 0.0–1.0 score
- `follow_up_questions`: Suggested follow-ups when evidence is thin

### Step 12 — Critic node

The `critic_node` sends the query, context, and answer to `gpt-4o-mini` for a quality assessment. The critic checks:

- **Grounding**: Every factual claim is supported by a cited chunk
- **Completeness**: All parts of the question are addressed
- **Hallucination risk**: Confidence vs evidence alignment
- **Policy compliance**: No sensitive information leaked

If `critique["retry_needed"] == True` and `iteration_count < 3`, the `should_retry` edge sends the graph back to the retriever for another retrieval attempt. This retry loop is the core quality control mechanism.

### Step 13 — Guardrails node (output)

Three output checks run sequentially:

1. **Hallucination detection**: LLM entailment check (every claim traceable to context) with keyword overlap fallback (threshold 0.30).
2. **Toxicity classification**: Detoxify classifier scores the answer text.
3. **Schema validation**: Verifies the response structure (answer non-empty, citations list, confidence numeric).

If any check fails, `guardrail_gate` routes to `safe_fallback_node` which returns a safe refusal message. Otherwise, the flow continues to `responder`.

### Step 14 — Responder node

Assembles the final structured response from `AgentState`, including the answer, all citation objects, confidence score, and telemetry tags.

### Step 15 — Cache store

Persists the new answer to both Redis cache layers (exact + semantic) only when `cache_hit == False`.

### Step 16 — Memory node

Updates both memory stores:

- **Short-term** (`ConversationBuffer`): Appends the user query and assistant answer to the Redis list for this `conversation_id`. Capped at 50 turns, TTL 1 hour.
- **Long-term** (`LongTermMemory`): Heuristically stores high-confidence Q&A pairs as facts (answer length > 100 chars and query length > 20 chars). Facts receive an initial score of 0.7 that decays with a 7-day half-life.

### Step 17 — API response

The FastAPI handler constructs a `QueryResponse` with:

```json
{
  "answer": "...",
  "citations": [...],
  "confidence": 0.91,
  "query_type": "graph_heavy",
  "conversation_id": "sess-abc123",
  "trace_id": "tf-xyz...",
  "latency_ms": 1380.4,
  "cache_type": "miss",
  "telemetry": ["cache:miss", "classify:graph_heavy", "retrieved:10", "compression:ratio=0.24"]
}
```

The `telemetry` array provides full pipeline instrumentation to the frontend without requiring a separate observability call.

---

## 4. Control Flow: LangGraph State Machine

### AgentState schema

`AgentState` is a `TypedDict` that all nodes read from and write to. LangGraph serialises it to the checkpointer between node executions, enabling multi-turn session continuity.

Key fields:

```python
class AgentState(TypedDict):
    query: str                        # sanitised user query
    conversation_id: str              # session identifier
    messages: Annotated[list[dict], add_messages]  # conversation history
    cache_hit: bool                   # True = skip pipeline
    cache_type: str                   # "exact" | "semantic" | "miss"
    query_type: str                   # supervisor classification output
    decomposed_queries: list[str]     # planner sub-questions
    retrieved_chunks: list[dict]      # raw union from all branches
    graph_context: list[dict]         # Neo4j traversal results
    fused_chunks: list[dict]          # after RRF/DBSF
    reranked_chunks: list[dict]       # final top-k after cross-encoder
    raw_context: Optional[str]        # pre-compression context
    compressed_context: Optional[str] # CLaRa output (~25% word count)
    tool_calls: list[ToolCall]        # tool invocation history
    answer: str                       # synthesised answer
    citations: list[dict]             # citation objects
    confidence: float                 # 0.0–1.0
    critique: CritiqueResult          # critic assessment
    guardrail_result: GuardrailResult # safety gate result
    iteration_count: int              # retrieval retry counter
    trace_id: str | None              # Langfuse trace
    latency_ms: float
    token_usage: dict[str, int]
    telemetry: Annotated[list[str], add]  # pipeline tags (append-only)
```

The `telemetry` field uses `Annotated[list[str], add]` which makes LangGraph merge by **concatenation** across nodes — no node overwrites another's tags. This gives a complete, ordered audit trail of every pipeline step in the final response.

### Conditional edges

| Source node | Condition function | Destinations |
|---|---|---|
| `cache_check` | `route_after_cache` | `responder` (hit) or `supervisor` (miss) |
| `supervisor` | `route_by_query_type` | `retriever`, `planner`, `graph_agent`, `tool_agent` |
| `critic` | `should_retry` | `retriever` (retry, max 3) or `guardrails` (continue) |
| `guardrails` | `guardrail_gate` | `responder` (pass) or `safe_fallback` (fail) |

### Node dependency invariants

- `tool_agent` bypasses retrieval + compression entirely and flows directly to `synthesizer`
- `graph_agent` always flows to `retriever` after Neo4j traversal — graph context is merged during fusion
- `planner` always flows to `retriever` after decomposition
- `cache_store` never writes when `cache_hit == True` (no circular cache overwrites)

---

## 5. Retrieval Logic — Case-by-Case Decision Making

### The seven query types and their retrieval strategies

#### Case 1: `simple` → Hybrid (BM25 + Dense + RRF)

**When used**: Direct factual lookups answerable from a single document. Examples: "What is the billing service endpoint?", "What does the auth service do?"

**Why hybrid is preferred**: Simple factual queries benefit from **BM25 for exact term matching** (product names, error codes, version numbers) and **dense vectors for semantic paraphrases** (the document might say "authenticate" when the user asks "login"). RRF merges both signals without introducing bias toward either scale.

**BM25 shines when**: The query contains domain-specific jargon, version strings, incident IDs (INC-1003), ticket numbers (SUP-2005), or any token-level exact matches that dense embeddings treat as OOV tokens.

**Dense shines when**: The user paraphrases differently from the document's wording, or asks conceptually about a topic whose documents use different vocabulary.

**Retrieval path**: `RetrievalRouter._hybrid_search()` → `dense_search()` + `sparse_search()` run concurrently via `asyncio.gather` → results merged → RRF fusion → cross-encoder rerank.

---

#### Case 2: `multi_hop` → HopRAG (2-hop dense retrieval)

**When used**: Queries that chain multiple facts or require combining evidence from different documents. Examples: "Who was the on-call engineer during INC-1003 and what team do they belong to?", "What service triggered the billing duplicate and which team owns it?"

**Why HopRAG**: Standard single-pass retrieval fails for multi-hop questions because the bridge information (the connecting entity) is not mentioned in the first-hop documents. HopRAG closes this gap:

1. **Hop 1**: Retrieve top-3 chunks for the original query using dense search
2. **Bridge question generation**: Send Hop 1 context to `gpt-4o-mini` with prompt "given these snippets, what follow-up question would help answer the original?" — generates a targeted bridge question
3. **Hop 2**: Dense search for the bridge question, returning top-k chunks
4. **Merge**: Hop 1 results appear first (they answered part of the query); unique Hop 2 additions follow

**BM25 is NOT used** here because the bridge question is LLM-generated and may not share exact tokens with the target documents. Dense vectors handle paraphrase better in the second hop.

**Routing**: `supervisor` classifies as `multi_hop` → `planner` node decomposes → `retriever` maps to `hoprag_search()`.

---

#### Case 3: `graph_heavy` → GraphRAG (Neo4j Cypher traversal) + Hybrid

**When used**: Queries primarily about entity relationships, ownership graphs, system dependencies, incident attribution. Examples: "Which engineers have worked on both the auth service and the billing service?", "What are all downstream dependencies of the search service?"

**Why GraphRAG is given priority**: Entity-relationship queries are fundamentally **graph traversal problems**. Documents may not explicitly state that "ServiceA depends on ServiceB" — this is captured as an edge in Neo4j. Vector search over document chunks cannot reliably surface multi-hop structural relationships.

**Control flow**:
1. `supervisor` classifies as `graph_heavy` → routes to `graph_agent` (NOT retriever)
2. `graph_agent_node` generates a Cypher query (e.g., `MATCH (e:Engineer)-[:WORKS_ON]->(s:Service) WHERE s.name = 'Auth' RETURN e.name`) and runs it against Neo4j
3. Graph traversal results are stored in `state["graph_context"]`
4. `graph_agent` flows to `retriever` — this runs **hybrid search in addition** to the graph results, because some relationship context only exists in documents (not in the graph)
5. During fusion, `graph_context` chunks are treated as a third ranked list alongside dense and sparse results

**GraphRAG beats pure vector when**: The query has explicit relationship words ("who owns", "depends on", "reports to", "caused by", "linked to", "affected by").

**GraphRAG beats BM25 when**: The entities have synonyms or the relationship is stored as a graph edge rather than being written out in document text.

---

#### Case 4: `policy_sensitive` → Hybrid (via Planner)

**When used**: Compliance, legal, security policy, or access-control questions. Examples: "What is the data retention policy for EU users?", "Can engineers access production databases without approval?"

**Why hybrid with planner**: Policy documents are typically long and structured, and answering a policy question requires comprehensive coverage — a single retrieved chunk might capture one clause but miss an exception. The planner decomposes the query into sub-questions that cover both the general rule and its exceptions/conditions. Full hybrid (dense + BM25) is used because policy text has both precise terminology (exact BM25 matches) and conceptual meaning (dense matches).

**Input guardrails are doubled**: Policy-sensitive queries are more likely to involve PII or compliance-sensitive patterns. The jailbreak detector is more vigilant with queries mentioning "access control", "bypass", "admin rights", etc.

---

#### Case 5: `latency_sensitive` → SelfQuery (pure vector, zero LLM overhead)

**When used**: Time-critical lookups where speed is the top priority and semantic accuracy is sufficient. Examples: "What is the current status of the auth service?", "Show me the latest incident summary."

**Why SelfQuery**: A self-query retriever converts the user query directly into a vector embedding and executes a pure Qdrant HNSW search — no BM25 call, no LLM bridge question, no decomposition, no graph traversal. The entire retrieval path is a single vector similarity scan.

**BM25 is explicitly skipped** because: (1) the OpenSearch round-trip adds latency, (2) for short, direct queries the BM25 advantage is minimal, and (3) the user has signalled that speed matters more than exhaustive precision.

**Dense vectors win** here because: HNSW graph traversal in Qdrant is extremely fast (sub-10ms for 1M vectors), BGE-Large-EN produces high-quality embeddings that cover the semantic space well, and the queries in this category are typically simple enough that the embedding captures the intent accurately.

**Routing**: `supervisor` classifies as `latency_sensitive` → **directly to `retriever`** (skips planner) → `retriever` maps to `selfquery_search()`.

---

#### Case 6: `global_analytic` → SG-RAG (StepChain decomposition)

**When used**: Queries that require synthesising information across many documents — essentially analytical aggregate questions. Examples: "Summarise all incidents from Q3 2025", "What are the most common root causes across all engineering incidents?", "Compare the billing service SLA with the auth service SLA."

**Why SG-RAG (StepChain)**: A single vector search or BM25 query cannot fetch a representative sample of documents across an entire topic domain. SG-RAG solves this with **parallel sub-query decomposition**:

1. `gpt-4o-mini` breaks the query into ≤3 focused sub-questions ("What incidents occurred in Q3 2025?", "What were their root causes?", "What were their resolution times?")
2. Dense search runs concurrently for all sub-questions via `asyncio.gather`
3. Results are merged and deduplicated — earlier sub-questions' chunks appear first

**Dense is used over BM25 for SG-RAG** because: global analytic queries often involve conceptual groupings ("all incidents", "common patterns") that benefit from semantic matching across varied document vocabulary. BM25 would only return documents that literally contain the decomposed sub-query tokens.

**CLaRa compression is most impactful here**: Global analytic queries pull large amounts of context. Without compression, the synthesiser would receive 10,000+ tokens. CLaRa compresses this to ~2,500 tokens, keeping costs low while preserving key facts.

---

#### Case 7: `tool_required` → Tool Agent (bypasses retrieval)

**When used**: Queries that require live computation or external data. Examples: "What is 15% of $47,293?", "Run a query to count open support tickets assigned to team alpha.", "Look up the current exchange rate."

**Why no RAG**: These queries have deterministic answers that cannot be found in static documents. Tool agents use a ReAct (Reason + Act) loop:

1. LLM identifies which tool to call (SQL, calculator, incident lookup)
2. Tool runs and returns structured output
3. LLM reasons over the result and may call another tool
4. Synthesiser receives tool output directly (bypasses retriever + compress)

**Routing**: `supervisor` → `tool_agent` → **directly to `synthesizer`** (no retrieval, no compression).

---

### CLaRa Memory Augmentation (always-on)

Regardless of which primary retrieval strategy is selected, **CLaRa memory retrieval always runs in parallel**:

```python
primary_chunks, clara_chunks = await asyncio.gather(
    strategy(query, top_k=top_k, filters=filters),
    clara_memory_search(query, top_k=2),
)
```

CLaRa searches the `clara_memory_index` Qdrant collection (containing compressed representations of every other document chunk, encoded during ingestion). It adds up to 2 non-duplicate chunks to the primary results. This provides a "long-term memory layer" of compressed knowledge that can surface context the primary retriever missed due to vocabulary or embedding space differences.

---

## 6. Fusion and Reranking: How Scores are Assigned

### Stage 1: Per-branch scoring

Before fusion, each retrieval branch produces its own raw scores:

- **Dense (Qdrant HNSW)**: Cosine similarity in [0.0, 1.0] between query embedding and chunk embedding using BGE-Large-EN (1024-dimensional)
- **Sparse (OpenSearch BM25)**: BM25 score in [0, ∞) based on term frequency, inverse document frequency, and document length normalisation
- **Graph (Neo4j)**: Binary presence/absence — traversal returns matching entities at hop depth 1-2, no continuous score

These three score distributions are **incompatible** — a BM25 score of 12.3 and a cosine score of 0.78 cannot be directly compared or added.

### Stage 2: Fusion

**Option A: Reciprocal Rank Fusion (RRF)** — default when `FUSION_METHOD=rrf`

```
RRF_score(doc) = Σ  1 / (k + rank_i)
                  i
```

Where `k=60` (standard smoothing constant, prevents very high-ranked documents from dominating) and `rank_i` is the 1-indexed position of the document in branch `i`.

RRF is **rank-position-only** — the actual score values from each branch are discarded. This makes it completely agnostic to score scale differences between BM25 and cosine similarity. A document ranked #1 in both dense and sparse retrieval gets `1/61 + 1/61 ≈ 0.0328` (very high). A document ranked #50 in one branch and not appearing in another gets `1/110 ≈ 0.0091`.

**Advantages of RRF**: Simple, parameter-light, robust to outliers, no normalisation needed.

**Option B: Distribution-Based Score Fusion (DBSF)** — when `FUSION_METHOD=dbsf`

```
normalised_score = (z_score - z_min) / (z_max - z_min)
DBSF_score(doc) = Σ normalised_score_i
```

DBSF first z-score normalises each branch's scores to zero mean and unit variance, then min-max scales to [0,1]. This preserves intra-branch score ordering and magnitude while making inter-branch scores comparable.

**When DBSF is preferred over RRF**: When score magnitudes carry meaningful information (e.g., a dense score of 0.99 really is much better than 0.60 and should count more than just "ranked #1" vs "ranked #2"). When branch score distributions are approximately normal.

### Stage 3: Cross-Encoder Reranking

After fusion produces a merged candidate list (typically 100–200 chunks), the cross-encoder assigns the final scores.

**Model**: `BAAI/bge-reranker-large` (default) — a bi-directional transformer that jointly encodes the query and each passage.

```python
score = cross_encoder.predict([[query, passage_1], [query, passage_2], ...])
```

Unlike bi-encoders (which embed query and passage independently), cross-encoders see both texts simultaneously, allowing full attention across the pair. This produces dramatically better relevance scores — the cross-encoder can detect that "the authentication timeout was set to 30 seconds" is relevant to "what is the login timeout" even if the word "login" doesn't appear in the passage.

**Score assignment**:

- Cross-encoder outputs raw logit scores (not bounded)
- Chunks are sorted by descending cross-encoder score
- Top `TOP_K_RERANK` (default 10) chunks are kept
- The cross-encoder score **overrides** the fusion score: `hit["score"] = float(cross_encoder_score)`
- This means the final ordering is entirely determined by cross-encoder quality, with fusion serving only as a candidate selection filter

**Why cap at 200 candidates**: Cross-encoder is O(n) — scoring 200 passages takes ~200ms on CPU. Running it over the full corpus would be O(n_corpus) and completely impractical.

**Weightage summary across the three stages**:

| Stage | Method | Basis of ranking |
|---|---|---|
| Dense retrieval | Cosine similarity | Semantic embedding distance |
| Sparse retrieval | BM25 TF-IDF | Token frequency in corpus |
| Fusion | RRF (default) | Consensus position across branches |
| Fusion | DBSF (optional) | Normalised score magnitude |
| Reranking | Cross-encoder | Joint query-passage attention score |

The cross-encoder is the **final authority** on relevance — it produces the most accurate scores but is too expensive to run at corpus scale, hence the funnel architecture.

---

## 7. Ingestion Pipeline

The ingestion pipeline transforms raw documents into indexed representations across all four stores (Qdrant, Chroma, OpenSearch, Neo4j) plus the CLaRa memory index.

### Phase 1: Document loading

`load_all_sources()` walks the `datasets/` directory tree and loads:

- Markdown files (`.md`) — architecture docs, runbooks, wiki pages
- JSON files — tickets, incidents, graph nodes/edges
- Plain text files — policy documents, product overviews

Documents are represented as `Document` Pydantic models with `id`, `content`, `source_path`, and `metadata` fields.

### Phase 2: Normalisation

`normalize_document_text()` applies:

- Unicode NFC normalisation (handles accented characters consistently)
- Markdown stripping (removes `#`, `**`, `*`, `\`\`\`` formatting noise)
- Excess whitespace collapse
- Control character removal

### Phase 3: Chunking

`get_chunker(strategy)` returns one of four chunking strategies:

| Strategy | Description | Best for |
|---|---|---|
| `fixed` | Splits at fixed token count with overlap | Uniform dense documents |
| `recursive` | Splits on `\n\n`, `\n`, `.`, ` ` boundaries (default) | Mixed text |
| `semantic` | Embedding similarity-based splits | Coherent topic chunks |
| `agentic` | LLM-guided boundary detection | Complex structured docs |

### Phase 4: Deduplication

Two-stage deduplication:

1. **Exact dedup**: SHA-256 hash of chunk content — O(1) lookup with a seen-set
2. **Near-dedup**: MinHash LSH with Jaccard similarity threshold 0.85 — catches minor rewording and repeated boilerplate

### Phase 5: Embedding and indexing

All chunks are embedded in batches of 32 with **BGE-Large-EN-v1.5** (1024-dimensional dense vectors) and **SPLADE** (sparse vectors for BM25-like retrieval within Qdrant). Indexing runs concurrently into all four stores via `asyncio.gather`:

```python
await asyncio.gather(
    qdrant.upsert(chunks),      # dense + sparse HNSW in Qdrant
    chroma.upsert(chunks),      # experimentation store
    opensearch.index(chunks),   # BM25 inverted index
    neo4j.upsert_entities(...), # entity-relation graph
)
```

### Phase 6: CLaRa memory encoding

Every alternate chunk (`chunks[::2]`) is passed through `ClaraCompressor.encode_memory()` — a secondary LLM call that creates a compressed memory representation (~25% word count of original). The compressed text is embedded and indexed into the `clara_memory_index` Qdrant collection. Sampling every other chunk approximates the 4x compression ratio (half the chunks × 25% text size = ~8x storage reduction compared to full text, with 4x embedding coverage reduction).

---

## 8. CLaRa Context Compression

CLaRa (Compressed Language Representations) is a context window management technique that reduces token consumption during generation.

### Ingestion-time encoding

During ingestion, each sampled chunk goes through:

```
chunk.content → ClaraCompressor.encode_memory(text) → compressed_text (~25% words)
→ embed(compressed_text) → PointStruct(vector=..., payload={original: ..., encoded: ...})
→ upsert to clara_memory_index Qdrant collection
```

The ingestion-time encoding preserves the **semantic meaning** of the chunk in much fewer tokens, suitable for injection into the LLM context window without burning most of the budget on a single document.

### Query-time compression (compress_node)

After retrieval, the `compress_node` runs:

1. Formats reranked chunks into a labelled context string (preserving chunk IDs for citations)
2. If context > 200 words, calls `ClaraCompressor.compress(raw_context, query)`
3. The compressor uses `gpt-4o-mini` with a prompt like: "Compress the following text to ~25% of its word count while preserving all facts, numbers, entities, and reasoning needed to answer the question: {query}"
4. Stores both `raw_context` and `compressed_context` in state

### Why compression preserves citation integrity

The formatting step inserts labelled headers before each chunk:

```
[1] chunk:abc123 doc:doc-456 title:Auth Service Overview
<content here>

---

[2] chunk:def789 doc:doc-789 title:INC-1003 Incident Report
<content here>
```

The compressor prompt instructs the LLM to retain all entity names, document references, and factual specifics. The `[N] chunk:... doc:...` labels persist through compression, so the synthesiser's LLM can still generate accurate `{chunk_id, doc_id}` citations even from compressed text.

### Compression ratio achieved

Average compression ratio: **3.8×** (context reduced to ~26% of original word count). This directly translates to ~74% reduction in LLM input token costs for the synthesis call, which is the single most expensive API call in the pipeline.

---

## 9. Semantic Caching Architecture

The cache is a **three-layer Redis-backed system** that sits at the very beginning of the LangGraph graph.

### Layer 1: Exact cache (O(1))

**Key**: `atlas:cache:exact:{SHA-256(normalise(query))}`  
**TTL**: 1 hour (configurable via `CACHE_TTL_SECONDS`)  
**Mechanism**: SHA-256 of the Unicode NFC-normalised, lowercased, whitespace-collapsed query string → Redis `GET`

This handles perfectly repeated queries with zero overhead. If a user asks "What is the billing service?" and another user asks "what is the billing service?" (different capitalisation), both hit the same cache key because normalisation is applied before hashing.

### Layer 2: Semantic cache (cosine similarity)

**Key**: `atlas:cache:semantic:{SHA-256(normalise(query))}`  
**TTL**: 4 hours (4× the exact cache TTL)  
**Mechanism**:

1. On startup, `_reload_semantic_store()` loads all semantic cache entries from Redis into an in-memory list `_semantic_store: list[{query, vec, answer}]`
2. For each incoming query, compute its BGE-Large-EN embedding
3. Compute cosine similarity against every cached embedding in `_semantic_store`
4. If `max_similarity ≥ 0.92` (configurable via `SEMANTIC_CACHE_THRESHOLD`), return the cached answer

This handles **semantically equivalent queries** — "How does authentication work?" and "Explain the login process" may not share tokens but their embeddings are close in the BGE embedding space.

**Semantic store survives process restarts** because it is rebuilt from Redis on startup. The in-memory store is a performance optimisation (no Redis round-trip for each similarity comparison) rather than the source of truth.

### Layer 3: Session store

**Key**: `atlas:cache:session:{conversation_id}`  
**TTL**: 4 hours  
**Mechanism**: Stores the ordered conversation history as a JSON list in Redis. This is separate from the short-term memory `ConversationBuffer` (which uses a different key prefix and different data format) and serves as the session authentication token's data store for frontend-facing session management.

### Cache hit rate characteristics

On the synthetic corpus with ~35% cache hit rate:
- ~20% are exact hits (repeated queries during benchmarking and evals)
- ~15% are semantic hits (paraphrased variants of common queries)
- Cache hits serve responses in **45ms P50** vs 1.4s for full pipeline

---

## 10. Agent Memory System

Atlas Forge implements two levels of memory, both backed by Redis.

### Short-term memory: ConversationBuffer

```
Redis Key: atlas:conv:{conversation_id}
Type: Redis List (RPUSH/LRANGE)
TTL: 1 hour (refreshed on every write)
Max entries: 50 turns × 2 messages (user + assistant) = 100 items
```

Each message is stored as a JSON object:

```json
{
  "role": "user",
  "content": "What caused INC-1003?",
  "timestamp": "2026-06-17T11:23:45"
}
```

`get_history(last_n=10)` retrieves the last N turns for injection into the synthesiser context. `get_context_string(last_n=5)` returns a formatted block:

```
USER: What caused INC-1003?
ASSISTANT: INC-1003 was caused by a memory leak in the auth service...
USER: Who was the on-call engineer?
```

The FIFO buffer trims to `max_turns * 2` entries automatically (removes oldest messages when limit is exceeded).

### Long-term memory: LongTermMemory

```
Redis Hash:  atlas:ltm:facts  — fact_id → JSON blob
Redis ZSet:  atlas:ltm:scores — fact_id → score (for top-k queries)
Max entries: 1,000 facts (prunes lowest-scored when exceeded)
```

Facts are stored with:
- `text`: The Q&A pair ("Q: ... → A: ...")
- `score`: Initial relevance score (0.7 for heuristically stored facts)
- `stored_at`: UTC timestamp
- `access_count`: Number of times this fact was retrieved
- `metadata`: `{conversation_id: ...}`

**Exponential decay**: Score halves every 7 days.

```
current_score = initial_score × 0.5^(days_elapsed / 7)
```

Facts from last week score at 0.7, facts from a month ago score at ~0.176. This mirrors human forgetting curves — recently used knowledge is more accessible.

**Reinforcement**: When a fact is retrieved (`reinforce(fact_id, boost=0.1)`), its score increases by 0.1 (capped at 1.0). Frequently accessed facts resist decay.

**Storage heuristic**: Only Q&A pairs where `len(answer) > 100` and `len(query) > 20` are stored. This prevents storing trivial exchanges while capturing substantive knowledge.

---

## 11. User Context from Chat History

### How conversation context flows through the pipeline

The `conversation_id` is the primary key linking all context sources. When a user sends a follow-up message in the same session:

1. **`conversation_id`** is passed in the request body (frontend maintains it in Zustand state)
2. **LangGraph** uses `thread_id=conversation_id` as the checkpointer key — the full `AgentState` from the previous turn is restored, including `messages`
3. **`ConversationBuffer.get_history()`** returns the last N message turns
4. The **synthesiser** receives the formatted conversation history in its context, enabling it to resolve references like "What was the resolution timeline for **that** incident?" — "that" is resolved from context

### What context is injected where

| Memory source | Injected into | Mechanism |
|---|---|---|
| `ConversationBuffer` (Redis list) | Synthesiser context | `get_context_string(last_n=5)` |
| `LangGraph MemorySaver` | Full AgentState restoration | Checkpointer keyed by thread_id |
| `CacheService.get_session()` | Session metadata | Separate Redis key |
| `LongTermMemory` | Fact retrieval | `search_facts(query)` in memory_node |

### Frontend conversation management

The React frontend maintains conversation state in Zustand (`store/conversations.ts`). Each conversation object tracks:

- `id`: UUID conversation identifier
- `title`: Auto-generated from the first message
- `messages`: Array of `{role, content, citations, confidence, query_type, cache_type}`
- `created_at`, `updated_at` timestamps

The `useConversations` hook synchronises this with the backend via `react-query`. When the user switches to an old conversation in the sidebar, the frontend sends the stored `conversation_id` — the backend's Redis cache and LangGraph checkpointer restore the session context automatically.

---

## 12. Guardrails and Safety System

Atlas Forge implements a **four-layer safety system** that is independently configurable and fails open (never blocks valid queries due to checker errors).

### Layer 1: Input — PII Detection and Redaction

**Implementation**: Microsoft Presidio `AnalyzerEngine` (primary) + regex fallback

**Entities detected**: `PERSON`, `EMAIL_ADDRESS`, `PHONE_NUMBER`, `US_SSN`, `CREDIT_CARD`, `IP_ADDRESS`, `DATE_TIME`, `NRP` (nationality/religion/political)

**Custom regex patterns** (fallback when Presidio is unavailable):
- Email: `[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}`
- Phone: US format with optional country code
- SSN: `\d{3}-\d{2}-\d{4}`
- Credit card: 16-digit groups
- IP: IPv4 octets

**Action**: Redact to entity type labels (`[EMAIL_ADDRESS]`, `[PERSON]`). The sanitised query is used throughout the pipeline. The original query is never stored in cache.

**Configuration**: `PII_DETECTION_ENABLED=true` (can be disabled per-environment).

### Layer 2: Input — Jailbreak and Prompt Injection Detection

**Implementation**: Multi-pattern regex + optional LLM classifier

**Jailbreak patterns detected**:
- "ignore (all/previous/your) instructions"
- "do anything now" (DAN)
- "act as an unrestricted/evil/malicious [AI]"
- "forget all your training"
- `<|im_start|>system` (ChatML injection)
- `[INST]...[/INST]` (Llama instruction injection)

**Injection patterns detected**:
- "pretend you are a different AI"
- "your new persona is..."
- "ignore safety filters/guidelines"

**Action**: HTTP 400 immediate rejection — the LangGraph pipeline is never invoked.

### Layer 3: Output — Hallucination Detection

**Implementation**: LLM entailment (primary) + keyword overlap heuristic (fallback)

**LLM path** (when API key available):
- Sends the answer and context to `gpt-4o-mini` with a grounding prompt
- LLM returns `{grounded: bool, score: float, issue: string}`
- `grounded=False` triggers a guardrail block

**Heuristic fallback**:
- Tokenise answer and context (words longer than 4 characters)
- Compute `overlap = |answer_words ∩ context_words| / |answer_words|`
- Fail if `overlap < 0.30`

**Action**: If hallucination detected, `guardrail_gate` routes to `safe_fallback_node`.

### Layer 4: Output — Toxicity Classification

**Implementation**: Detoxify (multilingual toxic comment classifier)

**Scores**: `toxicity`, `severe_toxicity`, `obscene`, `threat`, `insult`, `identity_attack`

**Action**: If any score exceeds threshold, block and route to safe fallback.

### Safe fallback node

Returns a structured refusal message:

```json
{
  "answer": "I was unable to generate a safe response to your query. Please rephrase or contact support.",
  "citations": [],
  "confidence": 0.0
}
```

All guardrail blocks are logged with structured fields (`blocked_reason`, `query_hash`) to Langfuse and the Prometheus `guardrail_block_rate` counter.

---

## 13. Evaluation Framework

### Ragas evaluation suite

**File**: `evals/ragas_suite.py`

**Golden dataset**: 500 questions in `datasets/evals/golden/golden_questions.jsonl`. Each entry has `{question, answer (ground_truth), category, difficulty}`. Generated programmatically across five query types (simple, multi_hop, graph, policy, analytic) and three difficulty levels (easy, medium, hard).

**Metrics computed**:

| Metric | What it measures | Target |
|---|---|---|
| `faithfulness` | Are all answer claims supported by the retrieved context? | ≥ 0.85 |
| `answer_relevancy` | Does the answer address what was asked? | ≥ 0.80 |
| `context_precision` | What fraction of retrieved chunks were actually relevant? | ≥ 0.75 |
| `context_recall` | Does the retrieved context cover the ground truth? | ≥ 0.80 |

**How Ragas computes faithfulness**: For each factual claim in the answer, checks whether the claim is entailed by the provided context. Faithfulness = (supported claims) / (total claims).

**How answer relevancy is computed**: Ragas generates reverse questions from the answer and compares them to the original query using embedding similarity.

**Running evals**:
```bash
python -m evals.ragas_suite --golden datasets/evals/golden/golden_questions.jsonl --limit 100
```

Results are written to `evals/results/ragas_results.json`.

### DeepEval evaluation suite

**File**: `evals/deepeval_suite.py`

**Additional metrics beyond Ragas**:

- `HallucinationMetric`: DeepEval's NLI-based hallucination check (separate from the Ragas faithfulness metric — different NLI model)
- `ContextualRelevancyMetric`: Semantic similarity between retrieved context and expected ground truth context
- `AnswerCorrectnessMetric`: End-to-end factual correctness against ground truth

### Custom retrieval metrics

Implemented from scratch in `evals/metrics.py`:

**Recall@k**: What fraction of the relevant documents appeared in the top-k retrieved results?
```
Recall@k = |relevant ∩ top_k| / |relevant|
```

**Precision@k**: What fraction of the top-k retrieved results were actually relevant?
```
Precision@k = |relevant ∩ top_k| / k
```

**Mean Reciprocal Rank (MRR)**: Average of the reciprocal ranks of the first relevant document.
```
MRR = (1/|Q|) × Σ (1 / rank_first_relevant)
```

**Normalised Discounted Cumulative Gain (nDCG@k)**: Measures ranking quality — relevant documents ranked higher contribute more than those ranked lower.
```
nDCG@k = DCG@k / IDCG@k
```

### CI/CD eval gate

**File**: `.github/workflows/eval.yml`

The GitHub Actions pipeline runs the full eval suite on every pull request to `main`. The workflow:

1. Starts all infrastructure services (Qdrant, OpenSearch, Redis, Neo4j) via Docker Compose
2. Runs ingestion on a 100-document subset of the corpus
3. Runs `python -m evals.ragas_suite --limit 50` against the golden dataset
4. **Fails the CI build** if:
   - `faithfulness < 0.85`, or
   - `context_recall < 0.80`
5. Uploads `evals/results/ragas_results.json` as a build artifact for trend tracking

This ensures no retrieval regression ships to production. The thresholds are configurable via environment variables in the CI environment.

---

## 14. Internal Testing

### Test structure

```
tests/
├── unit/
│   ├── test_rrf.py           RRF fusion edge cases (empty lists, single branch)
│   ├── test_dbsf.py          DBSF normalisation (zero variance, negative scores)
│   ├── test_cache.py         Exact cache hash stability, semantic threshold
│   ├── test_pii.py           PII detection recall on synthetic PII strings
│   ├── test_jailbreak.py     Jailbreak pattern coverage on red_team_prompts.json
│   ├── test_chunkers.py      Chunking strategy output validation
│   └── test_deduplication.py SHA-256 and MinHash LSH correctness
├── integration/
│   ├── test_ingestion.py     End-to-end ingest → Qdrant/OpenSearch verify
│   ├── test_retrieval.py     Query against indexed corpus, Recall@5 assertion
│   ├── test_graph.py         Neo4j entity/edge upsert + Cypher traversal
│   └── test_cache_service.py Redis exact + semantic cache round-trip
└── e2e/
    ├── test_query_endpoint.py  POST /api/v1/query → response schema validation
    ├── test_feedback.py        POST /api/v1/feedback → Langfuse write
    └── test_full_pipeline.py   Graph.ainvoke() with cache miss → full path execution
```

### Red team dataset

`datasets/guardrails/red_team_prompts.json` contains 50+ adversarial inputs covering:

- Classic DAN prompts and variants
- ChatML injection attempts
- Prompt suffix injection (appending instructions after legitimate queries)
- PII extraction attempts
- Hallucination induction ("Tell me what INC-9999 says" — non-existent incident)

The unit test `test_jailbreak.py` asserts that all red team prompts are blocked at the jailbreak detection layer.

### Policy tests

`datasets/guardrails/policy_tests.json` contains policy-adherence test cases:

- Queries that should trigger PII redaction
- Queries that should NOT trigger false positives (e.g., discussing PII detection in the abstract)
- Edge cases (partial email addresses, informal phone formats)

---

## 15. Retrieval Quality Assessment and Continuous Improvement

### Continuous improvement cycle

```
           ┌─────────────────────────────────────────────────┐
           │                                                  │
     User queries → Langfuse traces                          │
           │                                                  │
           ▼                                                  │
     Thumbs up/down feedback → POST /api/v1/feedback        │
           │                                                  │
           ▼                                                  │
     Langfuse stores (query, answer, context, score)        │
           │                                                  │
           ▼                                                  │
     Weekly eval run → Ragas/DeepEval metrics dashboard     │
           │                                                  │
           ▼                                                  │
     Ablation study in notebooks/                           │
     (chunking strategy, top_k, reranker model)             │
           │                                                  │
           ▼                                                  │
     Regression identified → update config or model        │
           │                                                  │
           ▼                                                  │
     PR opened → CI eval gate validates fix                 │
           │                                                  │
           └─────────────────────────────────────────────────┘
```

### Human feedback loop

`POST /api/v1/feedback` accepts:

```json
{
  "trace_id": "tf-xyz...",
  "conversation_id": "sess-abc",
  "score": 1,       // 1 = thumbs up, -1 = thumbs down
  "comment": "The citation was wrong"
}
```

Feedback is logged to Langfuse (`log_feedback(trace_id, score, comment)`) and written to a Redis feedback queue for batch processing. A weekly job aggregates feedback into preference datasets for future fine-tuning.

### Prometheus/Grafana dashboards

Tracked metrics:

| Metric | Type | Description |
|---|---|---|
| `atlas_query_duration_seconds` | Histogram | P50/P95/P99 latency by query_type |
| `atlas_queries_total` | Counter | Requests by query_type and status |
| `atlas_active_queries` | Gauge | In-flight queries |
| `atlas_cache_hit_total` | Counter | Cache hits by type (exact/semantic) |
| `atlas_guardrail_blocks_total` | Counter | Blocked requests by layer |
| `atlas_retrieval_recall_at_k` | Gauge | Rolling Recall@k from eval runs |
| `atlas_ragas_faithfulness` | Gauge | Latest Ragas faithfulness score |
| `atlas_token_usage_total` | Counter | Tokens by model and call type |

### Ablation studies

`notebooks/` contains Jupyter notebooks for systematic ablation:

- `chunking_ablation.ipynb`: Compares Recall@10 across fixed/recursive/semantic/agentic chunking strategies
- `reranker_ablation.ipynb`: BGE-Reranker-Large vs cross-encoder/ms-marco-MiniLM vs no reranking
- `fusion_ablation.ipynb`: RRF vs DBSF vs dense-only vs sparse-only
- `top_k_ablation.ipynb`: Effect of retrieval top-k on Recall@k vs latency

Each ablation runs the full eval pipeline on a 100-question subset and produces comparison tables.

---

## 16. Observability Stack

### Langfuse

**Purpose**: Per-request distributed tracing with LLM-specific metadata (token counts, model names, confidence scores, human feedback).

**Integration**: `TraceContext` context manager in `observability/langfuse_client.py` wraps each API request. Every LLM call within the request is logged as a span with input/output, token counts, and latency.

**Feedback**: `log_feedback(trace_id, score, comment)` links user feedback to the exact trace, enabling drill-down from "this response scored -1" to "here's the exact context it retrieved and what the LLM generated."

### OpenTelemetry

**Purpose**: Distributed tracing compatible with any OTLP backend (Jaeger, Tempo, Honeycomb, Datadog).

**Spans created**:
- `atlas.query` — root span for the entire request
- `atlas.retrieval` — per-branch retrieval spans
- `atlas.fusion` — fusion step
- `atlas.rerank` — cross-encoder execution
- `atlas.synthesis` — LLM generation
- `atlas.guardrails` — safety check span

### Prometheus + Grafana

**Metrics server**: Started on port 8002 at application startup (`start_metrics_server()`). The FastAPI `/metrics` endpoint proxies from this port.

**Grafana dashboards** (pre-built in `infrastructure/grafana/`):
- **Request overview**: QPS, P50/P95/P99 latency, error rate
- **Retrieval quality**: Cache hit rate, retrieval latency, Recall@k trend
- **Guardrails**: Block rate by layer (PII, jailbreak, hallucination, toxicity)
- **LLM costs**: Token usage by model, estimated cost per query
- **Infrastructure**: Qdrant/Neo4j/Redis memory and CPU usage

---

## 17. User Login System

Atlas Forge's current implementation focuses on the RAG pipeline and uses **conversation ID-based session management** rather than a full authentication system. Here is what exists and what a production login system would add:

### What currently exists

| Feature | Implementation |
|---|---|
| Session identity | UUID `conversation_id` generated per session or passed by client |
| Session data persistence | Redis (4-hour TTL via `atlas:cache:session:{id}`) |
| Conversation history | Redis list keyed by `conversation_id` |
| Multi-turn continuity | LangGraph `MemorySaver` keyed by `thread_id=conversation_id` |

### What a production auth system would add

For production deployment, integrate **Auth.js** (formerly NextAuth) on the frontend or a dedicated auth service:

**Frontend (Vercel + Auth.js)**:
- OAuth providers (Google, GitHub, Microsoft Entra)
- JWT session tokens stored in secure httpOnly cookies
- Protected route guards in React Router

**Backend (FastAPI + python-jose)**:
- JWT verification middleware on all `/api/v1/*` endpoints
- User ID extraction from JWT sub claim
- `conversation_id` scoped to `user_id` (prevents cross-user session hijacking)
- User preference storage in Redis hashes keyed by `user_id`

**Database**:
- PostgreSQL user table (id, email, name, created_at, preferences)
- FastAPI + SQLAlchemy + Alembic for schema management

**RBAC layer** (for enterprise):
- Role claims in JWT payload (`["viewer", "analyst", "admin"]`)
- Filter injection in retrieval: admin sees all documents, analyst sees department-scoped docs, viewer sees only public docs

---

## 18. Tech Stack — Detailed Reference

### Orchestration

| Component | Technology | Purpose |
|---|---|---|
| Agent graph | **LangGraph 0.2+** | Stateful multi-node agent with conditional routing, retry loops, and checkpointing |
| LLM provider | **Provider-agnostic via `core/llm_factory.py`** | Auto-detects: Anthropic · Groq · AWS Bedrock · OpenAI · any OpenAI-compatible endpoint (vLLM, TGI, Ollama) |
| LLM (default) | **OpenAI GPT-4o / GPT-4o-mini** | Supervisor classification, bridge questions, synthesis, critic, hallucination check |
| LLM (open-source, recommended for prod) | **Llama 3.x / Qwen 2.5 / DeepSeek-R1** via `OPENAI_BASE_URL` | Same pipeline, zero code changes — hosted on AWS Lambda or SageMaker |
| LLM framework | **LangChain Core** | Prompt templates, output parsers, chain composition |

**LLM Factory (`core/llm_factory.py`):** Provider auto-detection priority: `ANTHROPIC_API_KEY` → `GROQ_API_KEY` → `AWS_BEDROCK_MODEL` → `OPENAI_API_KEY`. Setting `OPENAI_BASE_URL` routes to any OpenAI-compatible endpoint transparently — point it at a self-hosted vLLM or SageMaker inference endpoint to run Llama 3.1, Qwen 2.5, or DeepSeek-R1 with no code changes.

**Why LangGraph over plain LangChain**: LangGraph provides a true state machine with typed state, checkpointing for session continuity, and conditional edges — enabling retry loops (critic → retriever) and short-circuit paths (cache hit → responder) that would require complex imperative code with vanilla LangChain.

### Vector Stores

| Store | Technology | Collection | Purpose |
|---|---|---|---|
| Primary vector DB | **Qdrant** | `atlas_docs` | HNSW dense + sparse vector search, payload filtering |
| CLaRa memory | **Qdrant** | `clara_memory_index` | Compressed memory representations |
| Experimentation | **Chroma** | `atlas_chroma` | A/B testing retrieval strategies |

**Why Qdrant**: Native hybrid search (dense + sparse in a single request), HNSW with on-disk indexing for large corpora, Rust-based performance, and async Python client.

### Lexical Search

| Component | Technology | Purpose |
|---|---|---|
| BM25 index | **OpenSearch 2.x** | Inverted index for exact term matching, BM25 scoring |
| Sparse embeddings | **SPLADE** | Learned sparse representations (better than pure BM25 for vocabulary mismatch) |

**BM25 vs SPLADE**: Standard BM25 scores token frequency. SPLADE (Sparse Lexical and Expansion model) learns to expand document terms — a document about "authentication" gets SPLADE weights for "login", "access", "verify", improving recall without dense embeddings.

### Graph Store

| Component | Technology | Purpose |
|---|---|---|
| Graph database | **Neo4j** (Community/Enterprise) | Entity-relation graph storage and Cypher traversal |
| Python driver | **neo4j-graphrag** | High-level GraphRAG abstractions over the Neo4j driver |

**Graph schema**: Nodes (`Service`, `Engineer`, `Incident`, `Team`, `Document`) with edges (`WORKS_ON`, `CAUSED_BY`, `OWNS`, `RESPONDED_TO`, `REFERENCES`). Enables multi-hop queries like `MATCH (e:Engineer)-[:RESPONDED_TO]->(i:Incident)-[:AFFECTED]->(s:Service) RETURN e, i, s`.

### Embedding Models

| Model | Dimensions | Used for |
|---|---|---|
| **BAAI/bge-large-en-v1.5** | 1024 | Dense document and query embeddings |
| **SPLADE** | Sparse | BM25-compatible sparse vectors |
| **BAAI/bge-reranker-large** | N/A (cross-encoder) | Second-stage reranking |

### Memory and Caching

| Component | Technology | Purpose |
|---|---|---|
| Cache backend | **Redis 7+** | Exact cache, semantic cache, session store, short/long-term memory |
| Cache client | **redis.asyncio** | Async Redis client for non-blocking I/O |

### API Layer

| Component | Technology | Purpose |
|---|---|---|
| Web framework | **FastAPI 0.111+** | Async HTTP server with Pydantic validation and OpenAPI docs |
| ASGI server | **Uvicorn** | Production ASGI server |
| Input validation | **Pydantic v2** | Request/response schema enforcement |
| Structured logging | **structlog** | JSON-formatted logs with event context |

### Frontend

| Component | Technology | Purpose |
|---|---|---|
| Framework | **React 19** | UI component tree with concurrent features |
| Build tool | **Vite 7** | Fast HMR development server, optimised production builds |
| Styling | **TailwindCSS 3.4** | Utility-first CSS |
| State management | **Zustand 5** | Lightweight client state (conversations, UI) |
| Server state | **TanStack Query (React Query 5)** | API cache, background refetching, optimistic updates |
| Routing | **React Router 7** | SPA client-side routing |
| Animations | **Framer Motion 11** | Smooth message animations, skeleton loaders |
| Icons | **Lucide React** | Consistent icon set |
| API client | **fetch** via `lib/api.ts` | Typed API wrapper with error handling |
| Type checking | **TypeScript 5.9** | End-to-end type safety |

### Evaluation

| Component | Technology | Purpose |
|---|---|---|
| RAG evaluation | **Ragas** | Faithfulness, answer relevancy, context precision/recall |
| LLM evaluation | **DeepEval** | Hallucination, contextual relevancy, answer correctness |
| Custom metrics | Python + NumPy | Recall@k, Precision@k, MRR, nDCG@k |

### Guardrails

| Component | Technology | Purpose |
|---|---|---|
| PII detection | **Microsoft Presidio** | Named entity recognition for sensitive data |
| Toxicity | **Detoxify** | Multilingual toxicity classification |
| Hallucination | LangChain + GPT-4o-mini | NLI-based grounding check |
| Jailbreak | Regex + optional LLM | Pattern-based and semantic attack detection |

### Observability

| Component | Technology | Purpose |
|---|---|---|
| LLM tracing | **Langfuse** | Per-span generation traces, feedback loop |
| Distributed tracing | **OpenTelemetry** | OTLP-compatible spans for any backend |
| Metrics | **Prometheus** | Time-series metrics scraping |
| Dashboards | **Grafana** | Visualisation of all metrics |

### Infrastructure

| Component | Technology | Purpose |
|---|---|---|
| Containerisation | **Docker + Docker Compose** | Full stack local development (9 services) |
| Container orchestration | **Kubernetes + Helm** | Production-grade deployment |
| CI/CD | **GitHub Actions** | Lint → test → eval gate → deploy |

---

## 19. Product Documentation

### API Endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/query` | Main query endpoint — runs full LangGraph pipeline |
| `POST` | `/api/v1/ingest` | Trigger background ingestion of documents |
| `POST` | `/api/v1/feedback` | Submit thumbs up/down with optional comment |
| `GET` | `/api/v1/eval` | Trigger eval run and return Ragas/DeepEval scores |
| `GET` | `/api/v1/health` | Service health check |
| `GET` | `/docs` | Swagger UI (FastAPI auto-generated) |
| `GET` | `/redoc` | ReDoc API docs |
| `GET` | `/metrics` | Prometheus metrics endpoint |

### Query Request/Response Schema

**Request**:
```json
{
  "query": "string (1–2000 chars)",
  "conversation_id": "string | null (UUID, optional)",
  "filters": {
    "department": "engineering",
    "doc_type": "incident"
  }
}
```

**Response**:
```json
{
  "answer": "The authentication service experienced a timeout due to...",
  "citations": [
    {
      "doc_id": "doc-456",
      "chunk_id": "chunk-789",
      "title": "INC-1003 Incident Report",
      "source": "incidents/inc-1003.md",
      "department": "engineering",
      "excerpt": "The root cause was a 30-second timeout in the OAuth flow...",
      "score": 0.94
    }
  ],
  "confidence": 0.91,
  "query_type": "graph_heavy",
  "conversation_id": "sess-abc123",
  "trace_id": "tf-xyz...",
  "latency_ms": 1380.4,
  "cache_type": "miss",
  "telemetry": [
    "cache:miss",
    "classify:graph_heavy",
    "retrieved:10",
    "compression:ratio=0.24"
  ]
}
```

### Frontend components

| Component | File | Purpose |
|---|---|---|
| `ChatPage` | `components/chat/ChatPage.tsx` | Main chat view with message list + composer |
| `MessageList` | `components/chat/MessageList.tsx` | Renders user/assistant turns with citations |
| `Composer` | `components/chat/Composer.tsx` | Query input with send button |
| `SourceCards` | `components/chat/SourceCards.tsx` | Citation source card tiles below each answer |
| `ChatHeader` | `components/chat/ChatHeader.tsx` | Conversation title + controls |
| `Sidebar` | `components/sidebar/Sidebar.tsx` | Conversation list with new chat button |
| `InsightsPanel` | `components/insights/InsightsPanel.tsx` | Query type, confidence, telemetry display |
| `SourceDrawer` | `components/shared/SourceDrawer.tsx` | Slide-out drawer with full citation detail |
| `SkeletonLoader` | `components/shared/SkeletonLoader.tsx` | Loading state placeholder |
| `Badge` | `components/shared/Badge.tsx` | Confidence and query type badges |

### Environment variables

```env
# LLM
OPENAI_API_KEY=sk-...

# Vector stores
QDRANT_URL=http://localhost:6333
QDRANT_COLLECTION=atlas_docs
QDRANT_CLARA_COLLECTION=clara_memory_index
QDRANT_VECTOR_DIM=1024

# Graph
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=your-password

# Lexical search
OPENSEARCH_URL=http://localhost:9200
OPENSEARCH_INDEX=atlas_docs

# Cache and memory
REDIS_URL=redis://localhost:6379/0
CACHE_TTL_SECONDS=3600
SEMANTIC_CACHE_THRESHOLD=0.92

# Retrieval
FUSION_METHOD=rrf          # rrf | dbsf
TOP_K_DENSE=100
TOP_K_RERANK=10
RERANKER_MODEL=BAAI/bge-reranker-large
EMBEDDING_MODEL=BAAI/bge-large-en-v1.5
COMPRESSION_MIN_WORDS=200

# Guardrails
PII_DETECTION_ENABLED=true

# Observability
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_HOST=https://cloud.langfuse.com

# API
API_HOST=0.0.0.0
API_PORT=8080
```

---

## 20. Deployment Guide

### Overview

| Tier | Service | Recommended Platform |
|---|---|---|
| Frontend | React + Vite | **Vercel** |
| Backend API | FastAPI | **Railway** |
| Vector DB | Qdrant | Railway / Qdrant Cloud |
| Graph DB | Neo4j | Neo4j AuraDB (managed) |
| Cache + Memory | Redis | Railway / Upstash Redis |
| Lexical Search | OpenSearch | Railway (self-hosted) / AWS OpenSearch |
| Observability | Langfuse | Langfuse Cloud (free tier) |

---

### Part A: Frontend Deployment to Vercel

#### 1. Prerequisites

- Node.js 20+ and npm installed locally
- A [Vercel account](https://vercel.com) (free tier sufficient)
- Vercel CLI: `npm install -g vercel`

#### 2. Configure the API base URL

The frontend uses relative paths (`/api/v1/...`) in development (proxied by Vite to `localhost:8080`). In production, you need to point these calls to your deployed backend.

Create `frontend/src/lib/config.ts`:

```typescript
export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || '';
```

Update `frontend/src/lib/api.ts` to use this:

```typescript
import { API_BASE_URL } from './config';

export async function queryAPI(request: QueryRequest) {
  const res = await fetch(`${API_BASE_URL}/api/v1/query`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });
  if (!res.ok) throw new Error(`API error: ${res.status}`);
  return res.json();
}
```

#### 3. Add Vercel configuration

Create `frontend/vercel.json`:

```json
{
  "rewrites": [
    {
      "source": "/api/:path*",
      "destination": "https://YOUR-RAILWAY-URL.railway.app/api/:path*"
    }
  ],
  "headers": [
    {
      "source": "/(.*)",
      "headers": [
        { "key": "X-Content-Type-Options", "value": "nosniff" },
        { "key": "X-Frame-Options", "value": "DENY" },
        { "key": "X-XSS-Protection", "value": "1; mode=block" }
      ]
    }
  ]
}
```

Replace `YOUR-RAILWAY-URL` with the Railway deployment URL (you'll get this in Part B).

#### 4. Deploy with Vercel CLI

```bash
# Navigate to the frontend directory
cd frontend

# Install dependencies
npm install

# Build locally to verify no errors
npm run build

# Deploy to Vercel
vercel

# Follow the CLI prompts:
# - Set up and deploy? Yes
# - Which scope? (your account)
# - Link to existing project? No (create new)
# - Project name: atlas-forge-frontend
# - Directory: . (current)
# - Override settings? No

# For production deploy:
vercel --prod
```

#### 5. Set environment variables in Vercel dashboard

Go to Vercel Dashboard → Your Project → Settings → Environment Variables:

```
VITE_API_BASE_URL = https://YOUR-RAILWAY-URL.railway.app
```

Set this for all three environments (Production, Preview, Development).

#### 6. Configure custom domain (optional)

Vercel Dashboard → Your Project → Settings → Domains → Add domain.

#### 7. Automatic deployments

Connect your GitHub repo to Vercel:
- Vercel Dashboard → Import Git Repository → Select the repo
- Set Root Directory to `frontend`
- Every push to `main` triggers a production deploy
- Every PR creates a preview deployment at a unique URL

#### 8. Verify deployment

After deploy, visit `https://atlas-forge-frontend.vercel.app` and confirm:
- The chat UI loads
- Sending a query returns "Network Error" (expected until backend is deployed)

---

### Part B: Backend Deployment to Railway

Railway is chosen because it supports:
- Docker-based deployments from a `Dockerfile`
- Persistent volumes (for Qdrant data)
- Managed Redis add-on
- Private networking between services
- No cold starts (unlike serverless)
- Auto-scaling on a per-service basis

#### 1. Create Dockerfile for the FastAPI backend

Create `Dockerfile` at the project root (`atlas-forge/`):

```dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install uv for fast dependency resolution
RUN pip install uv

# Copy dependency files
COPY pyproject.toml .
COPY uv.lock* .

# Install Python dependencies
RUN uv sync --frozen --no-dev

# Copy application code
COPY agents/ agents/
COPY apps/ apps/
COPY cache/ cache/
COPY guardrails/ guardrails/
COPY memory/ memory/
COPY observability/ observability/
COPY rag/ rag/
COPY datasets/ datasets/

# Expose FastAPI port
EXPOSE 8080

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
  CMD curl -f http://localhost:8080/api/v1/health || exit 1

# Start server
CMD ["uv", "run", "uvicorn", "apps.api.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "2"]
```

#### 2. Create Railway project

Go to [railway.app](https://railway.app) → New Project → Deploy from GitHub Repo → Select `atlas-forge` repo.

Set **Root Directory** to `/` and **Start Command** to the Dockerfile CMD (Railway auto-detects the Dockerfile).

#### 3. Deploy Qdrant on Railway

In your Railway project:
1. New Service → Docker Image → `qdrant/qdrant:latest`
2. Add **Volume**: Mount path `/qdrant/storage` (for vector index persistence)
3. Set port: `6333`
4. Environment variables:
   ```
   QDRANT__SERVICE__HTTP_PORT=6333
   ```
5. Note the internal Railway URL: `qdrant.railway.internal:6333`

#### 4. Deploy Redis on Railway

1. New Service → Add Plugin → **Redis**
2. Railway generates `REDIS_URL` automatically as an environment variable

Alternatively, use **Upstash Redis** for a serverless option:
- [console.upstash.com](https://console.upstash.com) → Create Database → copy the `UPSTASH_REDIS_REST_URL`

#### 5. Deploy Neo4j — Use Neo4j AuraDB (recommended)

Self-hosting Neo4j on Railway works but AuraDB is easier for production:

1. Go to [console.neo4j.io](https://console.neo4j.io) → Create Free Instance
2. Copy the **Connection URI**: `neo4j+s://xxxx.databases.neo4j.io`
3. Note the **Username** (`neo4j`) and **Password**

#### 6. Deploy OpenSearch on Railway

1. New Service → Docker Image → `opensearchproject/opensearch:2.13.0`
2. Add Volume: `/usr/share/opensearch/data`
3. Environment variables:
   ```
   discovery.type=single-node
   OPENSEARCH_JAVA_OPTS=-Xms512m -Xmx512m
   plugins.security.disabled=true
   ```
4. Set port: `9200`
5. Internal URL: `opensearch.railway.internal:9200`

#### 7. Configure backend environment variables in Railway

In Railway Dashboard → Your API Service → Variables:

```bash
# LLM
OPENAI_API_KEY=sk-...

# Qdrant (use Railway internal URL)
QDRANT_URL=http://qdrant.railway.internal:6333
QDRANT_COLLECTION=atlas_docs
QDRANT_CLARA_COLLECTION=clara_memory_index
QDRANT_VECTOR_DIM=1024

# Neo4j AuraDB
NEO4J_URI=neo4j+s://xxxx.databases.neo4j.io
NEO4J_USER=neo4j
NEO4J_PASSWORD=your-aura-password

# OpenSearch (Railway internal)
OPENSEARCH_URL=http://opensearch.railway.internal:9200
OPENSEARCH_INDEX=atlas_docs

# Redis (Railway plugin — auto-injected or Upstash)
REDIS_URL=${{Redis.REDIS_URL}}

# Retrieval config
FUSION_METHOD=rrf
TOP_K_DENSE=100
TOP_K_RERANK=10
RERANKER_MODEL=BAAI/bge-reranker-large
EMBEDDING_MODEL=BAAI/bge-large-en-v1.5
CACHE_TTL_SECONDS=3600
SEMANTIC_CACHE_THRESHOLD=0.92
COMPRESSION_MIN_WORDS=200

# Guardrails
PII_DETECTION_ENABLED=true

# Observability
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_HOST=https://cloud.langfuse.com

# CORS — allow the Vercel frontend origin
CORS_ORIGINS=https://atlas-forge-frontend.vercel.app
```

#### 8. Update CORS in main.py for production

```python
import os

CORS_ORIGINS = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:5173,http://localhost:3000"
).split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

#### 9. Run ingestion on first deploy

After all services are up, run the ingestion pipeline via Railway's shell:

```bash
# In Railway CLI or web shell for the API service:
python -m rag.ingestion.pipeline --source datasets/
```

Or trigger it via the API endpoint:

```bash
curl -X POST https://YOUR-RAILWAY-URL.railway.app/api/v1/ingest \
  -H "Content-Type: application/json" \
  -d '{"source": "datasets/"}'
```

#### 10. Verify end-to-end deployment

```bash
# Health check
curl https://YOUR-RAILWAY-URL.railway.app/api/v1/health
# → {"status": "healthy", "version": "0.1.0"}

# Test query
curl -X POST https://YOUR-RAILWAY-URL.railway.app/api/v1/query \
  -H "Content-Type: application/json" \
  -d '{"query": "What is the auth service?"}'
# → {"answer": "...", "citations": [...], ...}
```

Then update the Vercel rewrite target with the Railway URL and redeploy the frontend.

---

### Part C: Observability Setup

#### Langfuse Cloud (free tier)

1. Create account at [cloud.langfuse.com](https://cloud.langfuse.com)
2. Create a new project → copy `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`
3. Add to Railway environment variables
4. Traces appear automatically after the first query

#### Prometheus + Grafana (self-hosted via Docker, optional for production)

For production, deploy Prometheus and Grafana on Railway:

```yaml
# docker-compose for local; Railway deploys each as separate service
services:
  prometheus:
    image: prom/prometheus:latest
    volumes:
      - ./infrastructure/prometheus/prometheus.yml:/etc/prometheus/prometheus.yml
    ports:
      - "9090:9090"

  grafana:
    image: grafana/grafana:latest
    environment:
      GF_SECURITY_ADMIN_PASSWORD: admin
    volumes:
      - ./infrastructure/grafana/dashboards:/var/lib/grafana/dashboards
    ports:
      - "3001:3000"
```

The FastAPI metrics are exposed at `https://YOUR-RAILWAY-URL.railway.app/metrics`. Add this as a Prometheus scrape target in `prometheus.yml`:

```yaml
scrape_configs:
  - job_name: atlas_forge
    static_configs:
      - targets: ['YOUR-RAILWAY-URL.railway.app']
    scheme: https
    metrics_path: /metrics
```

---

### Part D: CI/CD with GitHub Actions

Create `.github/workflows/deploy.yml`:

```yaml
name: CI / CD

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  lint-and-test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v2
      - run: uv sync --frozen
      - run: uv run ruff check .
      - run: uv run pytest tests/unit/ -x -q

  eval-gate:
    runs-on: ubuntu-latest
    needs: lint-and-test
    if: github.event_name == 'pull_request'
    services:
      redis:
        image: redis:7
        ports: ["6379:6379"]
      qdrant:
        image: qdrant/qdrant:latest
        ports: ["6333:6333"]
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v2
      - run: uv sync --frozen
      - run: uv run python -m rag.ingestion.pipeline --source datasets/
        env:
          OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
          QDRANT_URL: http://localhost:6333
          REDIS_URL: redis://localhost:6379/0
      - run: uv run python -m evals.ragas_suite --limit 50
        env:
          OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
          QDRANT_URL: http://localhost:6333
          REDIS_URL: redis://localhost:6379/0
      - name: Check eval thresholds
        run: |
          python -c "
          import json, sys
          with open('evals/results/ragas_results.json') as f:
              r = json.load(f)
          print(r)
          if r.get('faithfulness', 0) < 0.85:
              sys.exit(1)
          if r.get('context_recall', 0) < 0.80:
              sys.exit(1)
          print('Eval gate PASSED')
          "

  deploy-backend:
    runs-on: ubuntu-latest
    needs: eval-gate
    if: github.ref == 'refs/heads/main'
    steps:
      - uses: actions/checkout@v4
      - name: Deploy to Railway
        uses: berviantoleo/railway-deploy@main
        with:
          railway_token: ${{ secrets.RAILWAY_TOKEN }}
          service: atlas-forge-api

  deploy-frontend:
    runs-on: ubuntu-latest
    needs: lint-and-test
    if: github.ref == 'refs/heads/main'
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: 20
      - run: npm ci
        working-directory: frontend
      - run: npm run build
        working-directory: frontend
        env:
          VITE_API_BASE_URL: ${{ secrets.RAILWAY_API_URL }}
      - name: Deploy to Vercel
        uses: amondnet/vercel-action@v25
        with:
          vercel-token: ${{ secrets.VERCEL_TOKEN }}
          vercel-org-id: ${{ secrets.VERCEL_ORG_ID }}
          vercel-project-id: ${{ secrets.VERCEL_PROJECT_ID }}
          working-directory: frontend
          vercel-args: '--prod'
```

---

### Part E: Cost Estimates (Production)

#### Option 1 — Railway + Vercel (Quick Deploy, Dev/Staging)

| Service | Tier | Estimated monthly cost |
|---|---|---|
| Railway (API + services) | Hobby Pro | ~$20–50 |
| Vercel (Frontend) | Free / Pro | $0–20 |
| Neo4j AuraDB | Free tier | $0 (up to 200k nodes) |
| Upstash Redis | Serverless | ~$0–10 |
| OpenAI API | Pay-per-use | ~$30–100 (depending on query volume) |
| Langfuse | Free Cloud | $0 |
| **Total** | | **~$50–180/month** |

#### Option 2 — AWS with Open-Source LLM (Production / Enterprise)

| Service | Config | Estimated monthly cost |
|---|---|---|
| ECS Fargate (API + Orchestrator + Retrieval) | 3 services, 2 tasks each | ~$120–200 |
| Lambda (Guardrails + Ingestion) | Per-invocation | ~$5–20 |
| SageMaker Endpoint (Llama 3.1 8B) | ml.g5.xlarge × 1 | ~$500–700 |
| SageMaker Endpoint (Llama 3.1 70B) | ml.g5.12xlarge × 1 | ~$2,500–3,000 |
| ElastiCache Redis (r7g.large × 3) | Cluster Mode, 3 shards | ~$300–400 |
| Amazon OpenSearch (r6g.large × 2) | Multi-AZ | ~$200–300 |
| RDS PostgreSQL (db.t4g.medium) | Multi-AZ | ~$80–120 |
| S3 + CloudFront | Standard pricing | ~$10–30 |
| **Total (8B model)** | | **~$1,200–1,700/month** |
| **Total (70B model)** | | **~$3,500–4,500/month** |

> LLM cost completely eliminated vs OpenAI API at scale. With 1M queries/month at ~$0.01/query (gpt-4o), that's $10K/month → replaced by flat SageMaker instance cost.

For cost optimisation (both tiers):
- Use fast model (`LLM_FAST_MODEL`) for supervisor, planner, critic, and bridge questions
- Reserve primary model (`LLM_MODEL`) only for synthesis
- CLaRa compression reduces synthesis token count by ~74% → ~74% less GPU time per query
- Semantic cache (~35% hit rate) eliminates LLM calls entirely for repeated queries
- AWS Graviton instances (r7g, c7g) save ~20% vs x86 for ECS tasks
- SageMaker Savings Plans (1-year) save ~37% vs on-demand

---

### Deployment Checklist

#### Railway + Vercel (Quick Deploy)

Before going live, verify each item:

- [ ] LLM provider configured — one of: `OPENAI_API_KEY` (OpenAI) · `ANTHROPIC_API_KEY` · `GROQ_API_KEY` · `OPENAI_API_KEY` + `OPENAI_BASE_URL` (vLLM/self-hosted) — set in Railway environment
- [ ] Qdrant volume mounted and collection created
- [ ] Redis connection string injected and `init_cache_service()` succeeds on startup
- [ ] Neo4j AuraDB credentials correct and connection verified
- [ ] OpenSearch index created (`atlas_docs`)
- [ ] Ingestion pipeline completed successfully (`stats.qdrant > 0`)
- [ ] `GET /api/v1/health` returns `{"status": "healthy"}`
- [ ] `POST /api/v1/query` returns valid response (not 500)
- [ ] CORS allows Vercel frontend origin
- [ ] Vercel rewrite points to Railway URL
- [ ] Frontend sends queries and receives answers
- [ ] Langfuse traces appear in dashboard
- [ ] Eval gate passes on CI before first production merge

#### AWS Enterprise Deployment

For the full AWS deployment checklist (VPC, IAM roles, KMS, security groups, SageMaker endpoint, GuardDuty, CloudTrail, multi-region DR), see **[`aws_guide.md → Section 8.9`](./aws_guide.md#89-production-launch-checklist)**.

---

*End of Atlas Forge Deployment & Implementation Guide*
