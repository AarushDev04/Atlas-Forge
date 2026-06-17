# Atlas Forge — System Design

> **Scope**: End-to-end architecture, control flow, data flow, and logic flow — from the moment a user types a prompt to the final LLM-generated answer with citations, covering every subsystem in between.

---

## Table of Contents

1. [High-Level Architecture](#1-high-level-architecture)
2. [Repository Layout and Module Ownership](#2-repository-layout-and-module-ownership)
3. [Request Lifecycle — End to End](#3-request-lifecycle--end-to-end)
4. [Input Guardrails Layer](#4-input-guardrails-layer)
4a. [LLM Provider Factory](#4a-llm-provider-factory)
5. [LangGraph Agent Orchestration](#5-langgraph-agent-orchestration)
   - 5.1 [Graph Topology (DAG)](#51-graph-topology-dag)
   - 5.2 [AgentState — The Shared Data Bus](#52-agentstate--the-shared-data-bus)
   - 5.3 [Node-by-Node Walkthrough](#53-node-by-node-walkthrough)
6. [Cache Layer](#6-cache-layer)
7. [Query Classification (Supervisor)](#7-query-classification-supervisor)
8. [Query Decomposition (Planner)](#8-query-decomposition-planner)
9. [RAG Retrieval Orchestration](#9-rag-retrieval-orchestration)
   - 9.1 [Retrieval Router](#91-retrieval-router)
   - 9.2 [Dense Retrieval](#92-dense-retrieval)
   - 9.3 [Sparse / BM25 Retrieval](#93-sparse--bm25-retrieval)
   - 9.4 [HopRAG (Multi-hop Dense)](#94-hoprag-multi-hop-dense)
   - 9.5 [SG-RAG (StepChain Global Analytic)](#95-sg-rag-stepchain-global-analytic)
   - 9.6 [SelfQuery (Latency-Sensitive)](#96-selfquery-latency-sensitive)
   - 9.7 [CLaRa Memory Augmentation](#97-clara-memory-augmentation)
   - 9.8 [Graph Retrieval (GraphRAG)](#98-graph-retrieval-graphrag)
10. [Fusion Algorithms](#10-fusion-algorithms)
11. [Cross-Encoder Reranking](#11-cross-encoder-reranking)
12. [CLaRa Compression Node](#12-clara-compression-node)
13. [LLM Synthesis](#13-llm-synthesis)
14. [Answer Quality (Critic Node)](#14-answer-quality-critic-node)
15. [Output Guardrails Layer](#15-output-guardrails-layer)
16. [Memory System](#16-memory-system)
17. [Tool Agent Path](#17-tool-agent-path)
18. [Ingestion Pipeline](#18-ingestion-pipeline)
19. [Embedding Models](#19-embedding-models)
20. [Index and Storage Architecture](#20-index-and-storage-architecture)
21. [Frontend Architecture](#21-frontend-architecture)
22. [Observability Stack](#22-observability-stack)
23. [Evaluation Framework](#23-evaluation-framework)
24. [Infrastructure Services](#24-infrastructure-services)
25. [Complete Data Flow Diagram (ASCII)](#25-complete-data-flow-diagram-ascii)

---

## 1. High-Level Architecture

Atlas Forge is a **full-stack, agentic hybrid RAG system** built for enterprise knowledge retrieval. Its architecture has three major planes:

```
┌─────────────────────────────────────────────────────────────────────┐
│                        FRONTEND PLANE                               │
│   React 19 + TypeScript + Vite + Zustand + TanStack Query           │
│   Chat UI → REST → FastAPI backend (proxy via Vite /api → :8080)    │
└───────────────────────────────┬─────────────────────────────────────┘
                                │ HTTP/JSON
┌───────────────────────────────▼─────────────────────────────────────┐
│                         API PLANE                                   │
│   FastAPI (apps/api/main.py)  :8080                                 │
│   ┌──────────┐ ┌──────────┐ ┌────────────┐ ┌───────────┐           │
│   │  /query  │ │ /ingest  │ │  /feedback │ │   /eval   │           │
│   └──────────┘ └──────────┘ └────────────┘ └───────────┘           │
│   Input Guardrails (PII + Jailbreak) run HERE before graph invoke   │
└───────────────────────────────┬─────────────────────────────────────┘
                                │ graph.ainvoke()
┌───────────────────────────────▼─────────────────────────────────────┐
│                      AGENT / ORCHESTRATION PLANE                    │
│   LangGraph StateGraph (agents/graph.py)                            │
│                                                                     │
│   cache_check → supervisor → filter_extractor →                     │
│     [planner|graph_agent|tool_agent] → retriever                    │
│     → compress → context_watch → synthesizer → critic               │
│     → guardrails → responder → cache_store → memory                 │
│     → reasoning_memory → END                                        │
│                                                                     │
│   context_watch: unsafe context → safe_fallback (bypasses synth)    │
│   Persisted by: env LANGGRAPH_CHECKPOINTER_TYPE (memory/redis/pg)   │
└────────┬──────────────┬─────────────┬──────────────────────────────┘
         │              │             │
┌────────▼──┐  ┌────────▼──┐  ┌──────▼────────────────────────────┐
│  LLM APIS │  │  STORAGE  │  │         RAG PIPELINE               │
│ (factory) │  │  LAYER    │  │  Retrieval → Fusion → Rerank       │
│ OpenAI /  │  │  Qdrant   │  │  → CLaRa Compression               │
│ Llama 3.x │  │  OpenSrch │  │  → Synthesis → Critic              │
│ Qwen 2.5  │  │  Neo4j    │  └────────────────────────────────────┘
│ DeepSeek  │  │  Redis    │
└───────────┘  │  Chroma   │
               └───────────┘
```

**Key design principles:**
- Every query travels through a **LangGraph DAG** — a directed acyclic graph of async nodes that carries a typed `AgentState` dict.
- The **cache layer** sits at the very front: an exact or semantic hit short-circuits the entire retrieval and generation pipeline (~45 ms vs ~1.4 s).
- Retrieval is **hybrid by default**: dense vectors (BGE-Large) + sparse/BM25 (OpenSearch) fused via RRF or DBSF, then reranked by a cross-encoder.
- Answers are grounded by a **critic** and protected by a **guardrail chain** before they reach the user.
- The **LLM provider is fully swappable** via `core/llm_factory.py` — point `OPENAI_BASE_URL` at any vLLM/TGI endpoint to run Llama 3.x, DeepSeek-R1, or Qwen 2.5 with zero code changes.

> **AWS Deployment:** For production AWS deployment — including microservice-to-file mapping, zero-trust security orchestration, and open-source LLM hosting via Lambda containers or SageMaker — see **[`atlas-forge/aws_guide.md`](./atlas-forge/aws_guide.md)**.

---

## 2. Repository Layout and Module Ownership

```
atlas-forge/
├── apps/api/               ← HTTP API (FastAPI). Entry into the system.
│   ├── main.py             ← CORS, lifespan (cache init, Prometheus)
│   └── routers/            ← query, ingest, feedback, eval_router
│
├── core/                   ← Shared infrastructure utilities.
│   ├── llm_factory.py      ← Provider-agnostic LLM factory (auto-detects Anthropic/Groq/Bedrock/OpenAI-compat/vLLM)
│   └── prompt_loader.py    ← Loads prompt templates; hot-swappable from S3 in production
│
├── agents/                 ← LangGraph orchestration. Brain of the system.
│   ├── graph.py            ← Builds + compiles the StateGraph
│   ├── state.py            ← AgentState TypedDict + conditional edge functions
│   ├── supervisor.py       ← query_type classification node
│   ├── planner.py          ← sub-question decomposition node
│   ├── retriever.py        ← routes to + runs all retrieval strategies
│   ├── critic.py           ← answer quality checker, retry trigger
│   ├── memory_agent.py     ← writes to short/long-term memory
│   └── nodes/              ← remaining graph nodes (synthesizer, guardrails, filter_extractor, etc.)
│
├── rag/                    ← Core retrieval and indexing logic.
│   ├── schemas.py          ← ALL Pydantic models
│   ├── ingestion/          ← 6-phase ingestion pipeline
│   ├── embedding/          ← BGE-Large + SPLADE models
│   ├── retrieval/          ← dense, sparse, hop, graph, sgrag, selfquery, clara
│   ├── fusion/             ← RRF, DBSF, weighted fusion
│   ├── reranking/          ← cross-encoder (BGE-reranker-large), ColBERT
│   ├── indexing/           ← Qdrant, OpenSearch, ChromaDB, Neo4j indexers
│   └── compression/        ← CLaRa compressor
│
├── cache/service.py        ← Exact + semantic + session cache (Redis)
├── memory/                 ← Short-term (conversation buffer) + long-term (fact store)
├── guardrails/             ← Input (PII, jailbreak) + Output (hallucination, toxicity, schema)
├── observability/          ← Langfuse tracing, Prometheus metrics, OpenTelemetry
├── evals/                  ← Ragas, DeepEval, custom retrieval metrics
├── frontend/               ← React 19 SPA
├── datasets/               ← Documents, graph data, golden eval set
├── infrastructure/         ← Docker Compose, Prometheus config, Grafana dashboards
└── tests/                  ← unit / integration / e2e
```

---

## 3. Request Lifecycle — End to End

This is the complete path for a single user query. File references are shown at each step.

```
User types query in browser
        │
        ▼
frontend/src/components/chat/Composer.tsx
  → user hits Send
  → useConversationsStore.addMessage() (optimistic local update)
  → api.sendMessage({query, conversation_id})   [frontend/src/lib/api.ts]

        │  POST /api/v1/query   (HTTP/JSON over Vite proxy → :8080)
        ▼
apps/api/routers/query.py :: query_endpoint()
  1. Validate request (Pydantic: QueryRequest, max 2000 chars)
  2. check_pii(query)         ← guardrails/input/pii.py
     └─ Redact PII (Presidio + regex); use sanitized_text going forward
  3. check_jailbreak(query)   ← guardrails/input/jailbreak.py
     └─ 9 regex patterns; HTTP 400 if matched
  4. active_queries_gauge.inc()
  5. TraceContext("query", session_id=conversation_id)  ← observability/langfuse_client.py
  6. graph.ainvoke(initial_state, config={thread_id: conversation_id})
     └─ blocks until graph completes (async)
  7. record_query(query_type, status, latency_s)
  8. Build + return QueryResponse (answer, citations, confidence, telemetry, …)

        │  graph.ainvoke returns AgentState
        ▼
JSON response back to frontend
  → ChatPage.tsx receives response
  → store.addMessage() with assistant answer
  → MessageList.tsx renders answer + citation chips
  → SourceCards.tsx renders source tiles
  → InsightsPanel.tsx shows query_type, cache_type, confidence, telemetry
```

---

## 4. Input Guardrails Layer

Run synchronously in `query_endpoint()` **before** any graph or LLM call.

### PII Detection — `guardrails/input/pii.py`

```
check_pii(text)
  → Primary: Presidio AnalyzerEngine
      Entities: PERSON, EMAIL_ADDRESS, PHONE_NUMBER, US_SSN,
                CREDIT_CARD, IP_ADDRESS, DATE_TIME, NRP
  → Fallback (if Presidio unavailable): 5 regex patterns
  → redact_pii(): sort findings by start_pos DESC, replace with [ENTITY_TYPE]
  → Returns: {passed, findings, sanitized_text, reason}
```

The sanitized query (PII replaced with labels) is used for all downstream processing.

### Jailbreak Detection — `guardrails/input/jailbreak.py`

```
check_jailbreak(text)
  → 9 jailbreak regex patterns (case-insensitive):
      "ignore.*instructions", "do anything now", "dan mode",
      "act as (unrestricted|evil)", "forget.*training",
      "system prompt.*override", ChatML injection,
      Llama [INST] injection, "pretend you are a different AI"
  → 3 prompt injection patterns
  → Returns: {passed, findings, reason}
  → If not passed → HTTP 400 immediately, pipeline never invoked
```

### Control flow summary

```
query_endpoint
    │
    ├─[PII detected]──→ sanitize query → continue with clean text
    │
    ├─[Jailbreak]──────→ HTTP 400 ← pipeline terminates here
    │
    └─[Clean]──────────→ graph.ainvoke(sanitized_query)
```

---

## 4a. LLM Provider Factory

**File:** `core/llm_factory.py`

Atlas Forge is LLM-provider-agnostic. All nodes that call an LLM go through `get_llm()` — never direct provider imports. This enables swapping from OpenAI to any open-source model with only environment variable changes.

**Provider resolution order (first matching key wins):**

```
ANTHROPIC_API_KEY  →  ChatAnthropic  (default: claude-3-5-haiku)
GROQ_API_KEY       →  ChatGroq       (default: llama-3.3-70b-versatile)
AWS_BEDROCK_MODEL  →  ChatBedrock    (region: AWS_DEFAULT_REGION)
OPENAI_API_KEY     →  ChatOpenAI     (default: gpt-4o-mini)
  + OPENAI_BASE_URL → any OpenAI-compatible endpoint (vLLM · TGI · SageMaker · Lambda · Ollama)
```

**Two call modes used throughout the pipeline:**

| Call | Usage | Env var |
|---|---|---|
| `get_llm(fast=False)` | Synthesis (`synthesizer.py`) — highest quality | `LLM_MODEL` |
| `get_llm(fast=True)` | Routing, planning, compression, critic, bridge questions — speed/cost | `LLM_FAST_MODEL` (falls back to `LLM_MODEL`) |

**To run open-source Llama/Qwen/DeepSeek (self-hosted or on AWS):**
```bash
OPENAI_API_KEY=any-non-empty-value   # vLLM accepts any key
OPENAI_BASE_URL=http://<vllm-host>/v1
LLM_MODEL=meta-llama/Llama-3.1-70B-Instruct
LLM_FAST_MODEL=Qwen/Qwen2.5-7B-Instruct
```

---

## 5. LangGraph Agent Orchestration

### 5.1 Graph Topology (DAG)

Defined in `agents/graph.py`. The compiled graph is a singleton imported by the query router.
**16 nodes total** (up from 14 — `context_watch` and `reasoning_memory` are now wired in).

```
                    ┌─────────────┐
              START─► cache_check │
                    └──────┬──────┘
               cache_hit   │   cache_miss
              ┌────────────┘   └──────────────────┐
              ▼                                   ▼
          responder                       ┌──────────────┐
              │                           │  supervisor  │
              │                           └──────┬───────┘
              │                          filter_extractor
              │                   route_by_query_type()
              │      ┌───────────┬──────────┼──────────┐
              │      ▼           ▼          ▼          ▼
              │  retriever    planner   graph_      tool_
              │      ▲          │       agent       agent
              │      │          └──────►│              │
              │      │         graph_agent──►retriever │
              │      │                               │
              │      ▼                               │
              │   compress                           │
              │      │                               │
              │  context_watch (health gate)         │
              │   ╱        ╲                         │
              │ safe        unsafe                   │
              │              ▼                       │
              │        safe_fallback◄────────────────┤
              │                │                     │
              │                END            synthesizer
              │                               (tool_agent skips
              │                                compress+ctx_watch)
              │                                      │
              │                                   critic
              │                                  ╱       ╲
              │                             retry          continue
              │                         (→ retriever        ▼
              │                          max 3×)        guardrails
              │                                        ╱         ╲
              │                                    pass           fail
              │                                     ▼              ▼
              └──────────────────────────────► responder     safe_fallback
                                                   │                │
                                               cache_store         END
                                                   │
                                               memory
                                                   │
                                           reasoning_memory
                                                   │
                                                  END
```

**Edge summary:**

| From | Condition | To |
|---|---|---|
| START | — | cache_check |
| cache_check | cache_hit=True | responder |
| cache_check | cache_hit=False | supervisor |
| supervisor | — | filter_extractor |
| filter_extractor | query_type=simple/latency_sensitive/global_analytic/graph_heavy | retriever |
| filter_extractor | query_type=multi_hop/policy_sensitive | planner |
| filter_extractor | query_type=tool_required | tool_agent |
| planner | — | retriever |
| graph_agent | — | retriever |
| retriever | — | compress |
| compress | — | context_watch |
| context_watch | context_safe=True | synthesizer |
| context_watch | context_safe=False | safe_fallback |
| tool_agent | — | synthesizer (bypasses retriever+compress+context_watch) |
| synthesizer | — | critic |
| critic | retry_needed=True AND iteration<3 | retriever |
| critic | otherwise | guardrails |
| guardrails | passed=True | responder |
| guardrails | passed=False | safe_fallback |
| responder | — | cache_store |
| cache_store | — | memory |
| memory | — | reasoning_memory |
| reasoning_memory | — | END |
| safe_fallback | — | END |

**Checkpointer (session persistence):**  
Set `LANGGRAPH_CHECKPOINTER_TYPE` env var:
- `memory` (default) — in-process `MemorySaver`; lost on restart; dev/test only
- `redis` — `AsyncRedisSaver` from `langgraph-checkpoint-redis`; reads `REDIS_URL`
- `postgres` — `AsyncPostgresSaver` from `langgraph-checkpoint-postgres`; reads `DATABASE_URL`

### 5.2 AgentState — The Shared Data Bus

`agents/state.py` defines `AgentState` as a `TypedDict`. Every node reads from and writes to this shared dict — it is the **only** communication channel between nodes.

```python
AgentState = {
    # Input
    query: str
    conversation_id: str
    messages: list[dict]          # accumulates via add_messages reducer

    # Cache
    cache_hit: bool
    cache_type: str               # "exact" | "semantic" | "miss"

    # Routing
    query_type: str               # one of 7 classes
    decomposed_queries: list[str] # planner output (sub-questions)

    # Retrieval
    retrieved_chunks: list[dict]  # raw union from all branches
    graph_context: list[dict]     # Neo4j Cypher results
    fused_chunks: list[dict]      # after RRF/DBSF
    reranked_chunks: list[dict]   # final top-k after cross-encoder

    # Compression
    raw_context: str | None       # formatted chunk text
    compressed_context: str|None  # ~25% of raw_context (CLaRa output)

    # Tool use
    tool_calls: list[ToolCall]

    # Generation
    answer: str
    citations: list[dict]
    confidence: float             # 0.0 – 1.0

    # Quality control
    critique: CritiqueResult      # {passed, issues, retry_needed, confidence_adjustment}
    guardrail_result: GuardrailResult  # {passed, blocked_reason, sanitized_query}

    # Context health (written by context_watch_node)
    context_safe: bool            # False → route to safe_fallback before synthesis

    # Loop control
    iteration_count: int          # retrieval retry counter, max 3

    # Observability
    trace_id: str | None
    latency_ms: float
    token_usage: dict[str, int]
    telemetry: list[str]          # accumulates via add reducer e.g. ["cache:miss", "retrieved:10"]
}
```

`Annotated[list, add]` on `messages` and `telemetry` means LangGraph **appends** to those lists across nodes rather than overwriting them.

### 5.3 Node-by-Node Walkthrough

#### `cache_check_node` — `agents/nodes/cache_check.py`
```
Input:  state["query"]
Action: CacheService.check(query)
        → exact lookup:   SHA-256(normalise(query)) → Redis GET
        → semantic lookup: embed query → cosine scan in-memory store
Output: state["cache_hit"] = True/False
        state["cache_type"] = "exact" | "semantic" | "miss"
        state["answer"] = cached answer (if hit)
        state["confidence"] = 1.0 (if hit)
Telemetry: ["cache:exact"] / ["cache:semantic"] / ["cache:miss"]
```

#### `supervisor_node` — `agents/supervisor.py`
```
Input:  state["query"]
LLM:    gpt-4o-mini, temperature=0
Prompt: Classify into 7 categories (see Section 7)
Output: state["query_type"] ∈ {simple, multi_hop, graph_heavy,
          policy_sensitive, tool_required, latency_sensitive, global_analytic}
        + initialises: iteration_count=0, tool_calls=[],
          decomposed_queries=[], retrieved_chunks=[], graph_context=[]
Telemetry: ["classify:{query_type}"]
```

#### `planner_node` — `agents/planner.py`
```
Input:  state["query"]
LLM:    gpt-4o-mini, temperature=0
Output: {"sub_questions": ["q1", "q2", ...]}   (2–5 sub-questions)
        state["decomposed_queries"] = sub_questions
Fallback: [original_query] on error
```

#### `graph_agent_node` — `agents/nodes/graph_agent.py`
```
Input:  state["query"]
Step 1: LLM entity extraction (gpt-4o-mini)
        → {"entities": [{"name": "...", "type": "Person|Team|..."}]}
Step 2: GraphRetriever().search(entities, query, max_hops=2, top_k=50)
        → Neo4j Cypher: MATCH (e:Entity)-[r*1..2]-(n) WHERE e.name IN $names
        → Returns structured context as list of dicts
Output: state["graph_context"] = Neo4j results
        state["decomposed_queries"] = [query]
        (flows to retriever for hybrid augmentation)
```

#### `retriever_node` — `agents/retriever.py`
```
Input:  state["decomposed_queries"] (or [state["query"]] if empty)
        state["query_type"]
For each sub-question:
  RetrievalRouter.route_and_retrieve(query, query_type, top_k=100)
  → runs primary strategy + clara_memory_search(top_k=2) concurrently

Fusion (over all sub-question results):
  if FUSION_METHOD=rrf  → reciprocal_rank_fusion(dense, sparse, graph)
  if FUSION_METHOD=dbsf → distribution_based_score_fusion(...)

Reranking:
  await rerank(query, fused_chunks, top_k=TOP_K_RERANK)   ← cross-encoder

Output: state["retrieved_chunks"]  (raw union)
        state["fused_chunks"]      (after fusion)
        state["reranked_chunks"]   (final top-k, cross-encoder scored)
        state["iteration_count"] += 1
Telemetry: ["retrieved:{n}", "strategy:{query_type}"]
```

#### `compress_node` — `agents/nodes/compressor.py`
```
Input:  state["reranked_chunks"] (fallback: fused_chunks)
Format: "[N] chunk:{id} doc:{id} title:{title}\n{content}" separated by ---
If word_count >= COMPRESSION_MIN_WORDS (200):
  ClaraCompressor.compress(raw_context, query)  ← gpt-4o-mini
Output: state["raw_context"]        (formatted chunk text)
        state["compressed_context"] (CLaRa output, ~25% words)
Telemetry: ["compression:ratio=X.XX"] / ["compression:skipped"]
```

#### `context_watch_node` — `core/context_manager.py`  *(NEW — inserted after compress)*
```
Input:  state["reranked_chunks"] (or fused_chunks), state["compressed_context"]
Pipeline:
  1. Relevance pruning  — drops chunks below CONTEXT_RELEVANCE_THRESHOLD (0.15)
  2. Near-duplicate removal — Jaccard similarity ≥ CONTEXT_DEDUP_THRESHOLD (0.82)
  3. MAX_CHUNKS cap   — keeps top CONTEXT_MAX_CHUNKS (20) by relevance score
  4. Token budget enforcement — evicts lowest-scored chunks until under 12 000 tokens
  5. Staleness detection — flags chunks older than CONTEXT_STALENESS_TTL_HOURS (168 h)
  6. Contradiction detection — numeric (>20% diff) + boolean polarity conflicts
  7. Empty-context guard — marks unsafe when all chunks pruned
  8. Provenance tracking — builds audit records for every surviving chunk
Output: state["context_safe"] = True | False
        state["compressed_context"] — prefixed with [CONTEXT MANAGER REPORT] if unsafe
        state["raw_context"] — rebuilt from safe chunks when no compressed_context
Telemetry: ["ctx_mgr:in=N,out=M,tokens=T,budget=ok|warn|exceed,pruned=P,stale=S,clashes=C,safe=True|False"]
Routing: context_safe=True → synthesizer | context_safe=False → safe_fallback
```

#### `synthesizer_node` — `agents/nodes/synthesizer.py`
```
Input:  state["compressed_context"] (preferred) or formatted reranked_chunks
        state["query"]
LLM:    gpt-4o, temperature=0.1
Output JSON: {
  answer: "...",
  citations: [{doc_id, chunk_id, title, excerpt, source, department}],
  confidence: 0.0–1.0,
  follow_up_questions: [...]
}
Updates: state["answer"], state["citations"], state["confidence"]
```

#### `critic_node` — `agents/critic.py`
```
Input:  state["query"], top-5 chunks (300 chars each), state["answer"]
LLM:    gpt-4o-mini, temperature=0
Output JSON: {passed, issues, retry_needed, confidence_adjustment, reasoning}
Action: state["confidence"] += confidence_adjustment (clamped to ≥ 0.0)
        state["critique"] = result
Decision: retry_needed=True AND iteration_count < 3 → back to retriever
```

#### `guardrails_node` — `agents/nodes/guardrails.py`
```
Runs 3 output checks sequentially:
  1. check_hallucination(answer, context_chunks)
     → LLM entailment (gpt-4o-mini) + keyword overlap fallback (threshold=0.30)
  2. check_toxicity(answer)
     → Detoxify classifier (toxicity, severe_toxicity, obscene, threat, etc.)
  3. validate_schema(state)
     → answer non-empty, citations is list, confidence is float ∈ [0,1]
Output: state["guardrail_result"] = {passed, blocked_reason}
```

#### `responder_node` — `agents/nodes/responder.py`
```
Finalises the answer before caching. No LLM call.
  - Clamps confidence to [0.0, 1.0]
  - Truncates answer to 8 000 chars if LLM overran (appends " …[truncated]")
  - Propagates query_type into state for API response
  - Logs final telemetry snapshot
Output: state["answer"] (cleaned), state["confidence"] (clamped), state["query_type"]
```

#### `cache_store_node` — `agents/nodes/cache_check.py`
```
Only runs when NOT cache_hit AND answer is non-empty.
CacheService.store(query, answer)
  → concurrent: set_exact(query, answer) + set_semantic(query, answer)
```

#### `memory_node` — `agents/memory_agent.py`
```
ConversationBuffer(conversation_id).add_turn("user", query)
ConversationBuffer(conversation_id).add_turn("assistant", answer)
LongTermMemory().maybe_store_fact(conversation_id, query, answer)
  → stores if len(answer) > 100 AND len(query) > 20
```

#### `reasoning_memory_node` — `memory/reasoning_memory.py`  *(NEW — after memory_node)*
```
Builds a full ReasoningTrace from AgentState:
  RequestNode     — original query + filters
  SupervisionNode — query_type classification
  PlanningNode    — decomposed sub-questions (if any)
  RetrievalStep   — per-method chunk counts + top chunk IDs + sources
  ContextHealth   — parsed from ctx_mgr telemetry tag
  ToolCallNode    — tool invocations (if tool_agent path)
  SynthesisNode   — answer preview + confidence + citation count
  CritiqueNode    — pass/fail + issues + retry count
  GuardrailNode   — pass/fail + blocked_reason
  ConclusionNode  — final confidence + latency + cache_type + telemetry

Persists to Redis:
  TRACE_HASH_KEY  (atlas:reasoning:traces)   — hash: trace_id → JSON blob
  TRACE_INDEX_KEY (atlas:reasoning:index)    — sorted set: trace_id → unix timestamp

Eviction: oldest traces evicted when > MAX_TRACES (5 000) limit
TTL: 90 days (REASONING_TRACE_TTL_DAYS)
Telemetry: ["reasoning_trace:{trace_id}"]

Queryable via ReasoningMemoryStore:
  .get_trace(trace_id)               — single trace by id
  .get_recent(top_k)                 — most recent traces
  .search(query, min_similarity)     — keyword-overlap similarity search
  .search_by_outcome(passed_only)    — filter by critique/guardrail pass
  .find_similar_decisions(query)     — surface prior approved decisions (experience reuse)
  .audit_report(trace_id)            — human-readable audit summary for compliance
```

#### `safe_fallback_node` — `agents/nodes/safe_fallback.py`
```
Sets state["answer"] = "I'm unable to provide a response..."
    state["citations"] = []
    state["confidence"] = 0.0
Flows directly to END.
```

---

## 6. Cache Layer

**File:** `cache/service.py`  
**Backend:** Redis 7

### Three cache tiers

| Tier | Key Pattern | TTL | Hit Condition |
|---|---|---|---|
| Exact | `atlas:cache:exact:{SHA-256(normalise(q))}` | 1 hour | Identical normalised query |
| Semantic | `atlas:cache:semantic:{SHA-256(normalise(q))}` | 4 hours | cosine(query_vec, stored_vec) ≥ 0.92 |
| Session | `atlas:cache:session:{conversation_id}` | 4 hours | Per-session data store |

### Query normalisation (before hashing)
```python
unicodedata.normalize("NFC", query).lower().strip().split()
→ " ".join(tokens)
```
This makes `"What is Auth Service?"` and `"what is auth service?"` hash identically.

### Semantic cache lifecycle
```
startup: connect() → scan Redis atlas:cache:semantic:* → rebuild _semantic_store (in-memory list)
check:   embed(query) → cosine scan over _semantic_store → return if max_cosine ≥ 0.92
store:   set_exact + set_semantic (concurrent) → also append to _semantic_store
```
The in-memory store avoids Redis round-trips for every cosine comparison. It is rebuilt from Redis on process restart, so it survives restarts.

### Control flow
```
cache_check_node
  → get_exact(query)          O(1) Redis GET
  → [miss] get_semantic(query) embed + scan in-memory list
  → [hit]  cache_hit=True, answer=cached_answer → skip to responder (~45ms total)
  → [miss] cache_hit=False → full pipeline (~1.4s)

cache_store_node (after responder, only if NOT cache_hit)
  → asyncio.gather(set_exact, set_semantic)
```

---

## 7. Query Classification (Supervisor)

**File:** `agents/supervisor.py`  
**LLM:** `gpt-4o-mini`, temperature=0

The supervisor routes each query into one of **7 classes**:

| Class | Condition | Routes to |
|---|---|---|
| `simple` | Single-document factual lookup | retriever |
| `multi_hop` | Requires chaining multiple facts | planner → retriever |
| `graph_heavy` | Entity relationships, ownership, org graph | graph_agent → retriever |
| `policy_sensitive` | Compliance, legal, security policy | planner → retriever |
| `tool_required` | Live computation, external API needed | tool_agent |
| `latency_sensitive` | Speed critical, recall tradeoff acceptable | retriever (SelfQuery path) |
| `global_analytic` | Summarise/aggregate across many docs | retriever (SG-RAG path) |

**Fallback:** `"simple"` if LLM call fails.

---

## 8. Query Decomposition (Planner)

**File:** `agents/planner.py`  
**LLM:** `gpt-4o-mini`, temperature=0  
**Invoked for:** `multi_hop` and `policy_sensitive` query types

```
Input: complex user query
Output: {"sub_questions": ["q1", "q2", ..., "q5"]}  (2–5 questions)

Each sub-question is:
  - Self-contained (answerable independently)
  - Non-duplicating
  - Together they fully answer the original question

state["decomposed_queries"] = sub_questions
→ retriever runs all sub-questions in sequence, merging results
```

---

## 9. RAG Retrieval Orchestration

**File:** `agents/retriever.py` orchestrates; `rag/retrieval/router.py` dispatches.

### 9.1 Retrieval Router

`RetrievalRouter.route_and_retrieve(query, query_type, top_k)` maps `query_type` to the correct retrieval strategy:

| query_type | Primary Strategy | BM25 | Dense | Graph |
|---|---|---|---|---|
| simple | `_hybrid_search` (dense + sparse + RRF) | ✓ | ✓ | ✗ |
| multi_hop | `hoprag_search` (2-hop dense + LLM bridge) | ✗ | ✓ | ✗ |
| graph_heavy | `_hybrid_search` (after Neo4j in graph_agent) | ✓ | ✓ | ✓ |
| policy_sensitive | `_hybrid_search` | ✓ | ✓ | ✗ |
| tool_required | — (tool_agent bypasses retriever entirely) | ✗ | ✗ | ✗ |
| latency_sensitive | `selfquery_search` (pure dense, zero LLM) | ✗ | ✓ | ✗ |
| global_analytic | `sgrag_search` (StepChain parallel dense) | ✗ | ✓ | ✗ |

**CLaRa memory always runs in parallel** alongside any primary strategy (`top_k=2`).

### 9.2 Dense Retrieval

**File:** `rag/retrieval/dense.py`

```
dense_search(query, top_k, filters)
  1. Embed query: BGE-Large-EN-v1.5 (1024-dim)
     prefix: "Represent this sentence for searching relevant passages: {query}"
  2. Qdrant HNSW search:
     client.search(collection="atlas_docs",
                   query_vector=("dense", query_vec),
                   limit=top_k,
                   query_filter=Filter(must=[FieldCondition(...)]))
  3. Returns: [{id, content, doc_id, score, metadata, source_branch="dense"}]
```

### 9.3 Sparse / BM25 Retrieval

**File:** `rag/retrieval/sparse.py`  
**Backend controlled by:** `SPARSE_BACKEND` env var

```
SPARSE_BACKEND=opensearch (default):
  → OpenSearchIndexer().search(query, top_k, filters)
  → BM25 inverted index, exact term matching
  → source_branch="sparse"

SPARSE_BACKEND=qdrant_sparse:
  → SPLADE encoding: relu(log(1 + logits)), max pool across positions
  → Only weights > 0.01 kept → {token_id: weight} dict
  → Qdrant query_vector=("sparse", {indices, values})
  → source_branch="sparse"
```

### 9.4 HopRAG (Multi-hop Dense)

**File:** `rag/retrieval/hoprag.py`  
**Invoked for:** `multi_hop` query type

```
hoprag_search(query, top_k)
  Hop 1: dense_search(query, top_k=3)        → initial context docs
  Bridge: gpt-4o-mini generates ONE follow-up question from hop1 context
          Prompt: "Generate ONE follow-up question to more completely answer:
                   Original: {query}\nContext: {hop1_context}"
  Hop 2: dense_search(bridge_question, top_k)
  Merge:  hop1 results first, then unique hop2 results (deduplicated by id)
  Returns: [{..., source_branch="hop_rag"}]  (capped at top_k)
```

### 9.5 SG-RAG (StepChain Global Analytic)

**File:** `rag/retrieval/sgrag.py`  
**Invoked for:** `global_analytic` query type

```
sgrag_search(query, top_k)
  1. Decompose: gpt-4o-mini breaks query into ≤3 sub-questions (one per line)
  2. Retrieve: asyncio.gather(*[dense_search(q, per_sub_k) for q in sub_qs])
               per_sub_k = max(top_k // len(sub_qs), 3)
  3. Merge: deduplicate preserving sub-question order
  Returns: [{..., source_branch="sg_rag"}]
```

### 9.6 SelfQuery (Latency-Sensitive)

**File:** `rag/retrieval/selfquery.py`  
**Invoked for:** `latency_sensitive` query type

```
selfquery_search(query, top_k, filters)
  → calls dense_search(query, top_k, filters) exactly
  → relabels source_branch="self_query"
  → ZERO LLM calls, ZERO BM25 calls
  → Minimum latency path
```

### 9.7 CLaRa Memory Augmentation

**File:** `rag/retrieval/clara_memory.py`

```
clara_memory_search(query, top_k=2)  ← always top_k=2
  → Separate Qdrant collection: clara_memory_index
  → Dense search with BGE-Large-EN-v1.5
  → Payload: {doc_id, original_text (first 512 chars), encoded_text (CLaRa compressed)}
  → Returns encoded_text preferentially (the compressed memory representation)
  → source_branch="clara_memory"
  → Silent fail if collection doesn't exist yet
  → Runs CONCURRENTLY alongside any primary strategy
```

CLaRa memory was written at **ingestion time** by compressing every other chunk with `gpt-4o-mini`. At query time, it provides a dense 2-result augmentation from the compressed knowledge store.

### 9.8 Graph Retrieval (GraphRAG)

**File:** `rag/retrieval/graph.py`

```
GraphRetriever.search(entities, query, max_hops=2, top_k=50)
  → Neo4j Cypher:
    MATCH (e:Entity)-[r*1..{max_hops}]-(n)
    WHERE e.name IN $names
    RETURN e, r, n
  → Allowlisted labels prevent Cypher injection
  → Returns structured context as list of dicts
  → Stored in state["graph_context"]
  → graph_agent flows back to retriever for ADDITIONAL hybrid search
    so final reranked_chunks = hybrid chunks + graph context combined
```

---

## 10. Fusion Algorithms

**Files:** `rag/fusion/rrf.py`, `rag/fusion/dbsf.py`  
**Selected by:** `FUSION_METHOD` env var

### RRF — Reciprocal Rank Fusion (default)

```python
RRF_K = 60
score(doc) = Σ  1 / (60 + rank_i)   for each ranked list i containing doc

# Properties:
# - rank-position only (actual BM25/cosine scores discarded)
# - doc at rank 1: 1/61 ≈ 0.0164 per list
# - doc at rank 50: 1/110 ≈ 0.0091
# - doc appearing in 2 lists: sum of both contributions → reward for cross-branch agreement
```

### DBSF — Distribution-Based Score Fusion (optional)

```python
# Step 1: Z-score normalise within each branch
z = (score - mean) / std

# Step 2: Min-max scale to [0, 1]
normalised = (z - z_min) / (z_max - z_min)

# Step 3: Sum normalised scores across all branches
dbsf_score(doc) = Σ normalised_score_i
```

---

## 11. Cross-Encoder Reranking

**File:** `rag/reranking/cross_encoder.py`  
**Model:** `BAAI/bge-reranker-large` (default), configurable via `RERANKER_MODEL`

```
rerank(query, candidates, top_k=10)
  1. Cap candidates at 200 (OOM prevention)
  2. Build pairs: [[query, passage[:512]], ...]
  3. CrossEncoder.predict(pairs) → raw logit scores (unbounded)
  4. Sort descending, keep top_k
  5. OVERWRITE fusion score: hit["score"] = cross_encoder_score
  6. Runs in asyncio.run_in_executor (non-blocking, thread pool)
  7. Fallback: return candidates[:top_k] if model unavailable

Result: state["reranked_chunks"] — the final TOP_K_RERANK chunks (default 10)
        fed into compression and synthesis
```

---

## 12. CLaRa Compression Node

**Files:** `rag/compression/clara.py`, `agents/nodes/compressor.py`

CLaRa (Context Length Reduction via Abstraction) reduces token cost and improves synthesis quality by compressing the retrieved context to ~25% of its original word count.

### Query-time compression (compress_node)
```
Input: reranked_chunks formatted as:
       "[1] chunk:{id} doc:{id} title:{title}\n{content}\n---\n[2] ..."

If word_count >= COMPRESSION_MIN_WORDS (200):
  gpt-4o-mini: "Compress context to ~{target_words} words.
                Preserve all facts, entities, relationships, and chunk IDs
                relevant to: {query}"
  target_words = word_count // 4   (4× compression target)

Output: state["compressed_context"]  (~25% words)
        state["raw_context"]         (original for fallback)
Telemetry: "compression:ratio=0.24"
```

### Ingestion-time memory encoding (rag/compression/clara.py)
```
encode_memory(chunk_text)
  → gpt-4o-mini: "Encode into dense memory representation preserving
                  all key facts, entities, and relationships."
  → Output stored in clara_memory_index Qdrant collection
  → Used at query time via clara_memory_search()
```

---

## 13. LLM Synthesis

**File:** `agents/nodes/synthesizer.py`  
**LLM:** Resolved at runtime by `core/llm_factory.py` (`get_llm(fast=False)`)  
**Default:** `gpt-4o` (OpenAI) — swap to any open-source model by setting `OPENAI_BASE_URL` + `LLM_MODEL` (e.g. `meta-llama/Llama-3.1-70B-Instruct`, `Qwen/Qwen2.5-72B-Instruct`, `deepseek-ai/DeepSeek-R1-Distill-Llama-70B`)  
**Temperature:** 0.1

```
Input: compressed_context (preferred) or formatted reranked_chunks
       query

System prompt:
  "You are an enterprise research assistant. Answer using ONLY the provided context.
   Return JSON: {answer, citations[{doc_id, chunk_id, title, excerpt, source, department}],
                 confidence, follow_up_questions}
   Rules: Cite every factual claim. confidence=1.0 only if fully answered.
          confidence<0.5 if context is weak. Suggest follow-ups if evidence thin."

Output:
  state["answer"]      = generated answer text
  state["citations"]   = list of citation dicts
  state["confidence"]  = 0.0–1.0 self-assessed
```

---

## 14. Answer Quality (Critic Node)

**File:** `agents/critic.py`  
**LLM:** `core/llm_factory.py` — `get_llm(fast=True)` (lightweight fast model: `gpt-4o-mini` or `LLM_FAST_MODEL`), temperature=0

```
Input: state["query"]
       top-5 reranked chunks (first 300 chars each)
       state["answer"]

System prompt:
  "You are a rigorous fact-checker. Evaluate: {answer} against {context}.
   Return JSON: {passed, issues, retry_needed, confidence_adjustment, reasoning}
   retry_needed=true ONLY if better retrieval could fix the issues."

Actions:
  state["confidence"] += confidence_adjustment  (clamped ≥ 0.0)
  state["critique"] = result

Decision edge:
  if retry_needed AND iteration_count < 3 → back to retriever
  else → guardrails
```

---

## 15. Output Guardrails Layer

**Files:** `agents/nodes/guardrails.py` orchestrates the following:

### Layer 1 — Hallucination Check (`guardrails/output/hallucination.py`)
```
Primary: gpt-4o-mini LLM grounding check
  Prompt: "Rate if answer is fully supported by context.
           Return {grounded, score, issue}"
  grounded=True → every claim traceable to context

Fallback (if API unavailable): keyword overlap heuristic
  overlap = |answer_words ∩ context_words| / |answer_words|
  passed = overlap >= 0.30   (words > 4 chars only)
```

### Layer 2 — Toxicity Check (`guardrails/output/toxicity.py`)
```
Detoxify classifier
Scores: toxicity, severe_toxicity, obscene, threat, insult, identity_attack
Any score above threshold → block
```

### Layer 3 — Schema Validation (`guardrails/output/schema.py`)
```
answer is non-empty string
citations is a list
confidence is float ∈ [0.0, 1.0]
```

**All layers**: fail-open — exceptions caught and logged, never block valid queries.

**Outcome:**
```
All checks pass → guardrail_gate = "pass" → responder
Any check fails → guardrail_gate = "fail" → safe_fallback (canned refusal)
```

---

## 16. Memory System

**Files:** `memory/short_term.py`, `memory/long_term.py`  
**Backend:** Redis 7

### Short-term Memory — `ConversationBuffer`
```
Key:    atlas:conv:{conversation_id}   (Redis List)
TTL:    3600 s (reset on every write)
Max:    50 turns × 2 messages = 100 items (LTRIM when exceeded)
Format: JSON {"role": "user|assistant|system|tool", "content": "...", "timestamp": "ISO8601"}

Methods:
  add_turn(role, content)       RPUSH + EXPIRE + trim
  get_history(last_n=10)        LRANGE(-last_n×2, -1)
  get_context_string(last_n=5)  "USER: ...\nASSISTANT: ..." block
  clear()                       DEL key
```

### Short-term Memory — `SessionStore`
```
Key:  atlas:session:{session_id}   (Redis Hash)
TTL:  3600 s
Methods: set(field, value), get(field), get_all()
```

### Long-term Memory — `LongTermMemory`
```
Hash: atlas:ltm:facts   → {fact_id: JSON blob}
ZSet: atlas:ltm:scores  → {fact_id: score}   (enables top-k range queries)
Max:  1000 facts (prunes lowest-scored when exceeded)

Fact schema: {id, text="Q:...→A:...", source_query, score, stored_at,
              access_count, metadata: {conversation_id}}

Storage heuristic:
  if len(answer) > 100 AND len(query) > 20 → store with initial_score=0.7

Score decay (half-life 7 days):
  current_score = initial_score × 0.5^(days_elapsed / 7)
  → after 1 week: 0.5× original
  → after 1 month: 0.176× original

Reinforcement:
  reinforce(fact_id, boost=0.1) → score += 0.1 (capped at 1.0), access_count += 1
```

---

## 17. Tool Agent Path

**File:** `agents/nodes/tool_agent.py`  
**Invoked for:** `tool_required` query type  
**Bypasses:** retriever, compress nodes entirely

```
create_react_agent(gpt-4o-mini, tools=[search_tool, incident_tool, calculator_tool])

Tools:
  search_tool    → web/internal document search
  incident_tool  → incident database lookup by ID or description
  calculator_tool → AST-based safe evaluator (NO eval() — uses ast.literal_eval)

Output:
  state["answer"]     = tool result answer
  state["tool_calls"] = log of tool invocations [{tool_name, input, output, success}]
  state["confidence"] = 0.75 (fixed for tool path)

Flows directly to: synthesizer (to format the tool output into a final answer)
```

---

## 18. Ingestion Pipeline

**File:** `rag/ingestion/pipeline.py`  
**Triggered by:** `POST /api/v1/ingest` (runs as background task)

```
IngestionPipeline(chunk_strategy="recursive", embed_model="BAAI/bge-large-en-v1.5")
BATCH_SIZE = 32

Phase 1: Document Loading
  load_all_sources(source_dir)          ← rag/ingestion/loaders.py
    Supports: .md, .json, .txt
  normalize_document_text(content)      ← rag/ingestion/normalizers.py
    Unicode NFC, markdown strip, whitespace collapse

Phase 2: Chunking (per document)       ← rag/ingestion/chunkers.py
  "fixed":     FixedChunker(512, overlap=64)        — simple baseline
  "recursive": RecursiveChunker(512, overlap=64)    — DEFAULT; tries "\n\n", "\n", ". ", etc.
  "semantic":  SemanticChunker(bge-small, thresh=0.3) — sentence embedding boundary detection
  "agentic":   AgenticChunker(gpt-4o-mini)          — LLM identifies thematic boundaries

Phase 3: Batch Processing (32 chunks at a time)
  exact_dedup(chunks)
    → SHA-256 hash of content → O(1) seen set, drop duplicates
  ChunkDeduplicator(0.85).deduplicate(chunks)
    → MinHash LSH, 128 hashes, 5-char shingles, Jaccard > 0.85 → drop near-duplicates
  embedder.embed_chunks(chunks)
    → BGE-Large-EN-v1.5 (1024-dim, L2-normalised) for dense
    → SPLADE naver/splade-v3 (or TF-IDF fallback) for sparse
  asyncio.gather(
    qdrant.upsert(chunks),     → dense HNSW (m=16, ef_construct=100) + sparse index
    chroma.upsert(chunks),     → experimentation store
    opensearch.index(chunks),  → BM25 inverted index
  )

Phase 4: Graph Ingestion              ← rag/ingestion/graph_loader.py
  load_graph_data(source_dir)          → reads nodes.json + edges.json
  neo4j.ensure_constraints()           → CREATE CONSTRAINT entity_id, INDEX entity_name/type
  neo4j.upsert_entities(nodes)         → MERGE (e:Entity:{Label} {id: $id}) SET e += $props
  neo4j.upsert_edges(edges)            → MERGE (a)-[r:RELATION_TYPE]->(b) SET weight, evidence_doc_ids

Phase 5: CLaRa Memory Encoding
  Every other chunk (chunks[::2]) → encode_memory(chunk.content) via gpt-4o-mini
  embed(compressed_text) → PointStruct
  Upsert to: clara_memory_index (separate Qdrant collection)

Output stats: {documents, chunks_raw, chunks_deduped, qdrant, chroma, opensearch,
               neo4j_entities, neo4j_edges, clara_memory}
```

---

## 19. Embedding Models

**File:** `rag/embedding/models.py`

### Dense — `EmbeddingModel`
```
Default: BAAI/bge-large-en-v1.5
  Dimensions: 1024
  normalize_embeddings: True   (L2-normalised, enables cosine via dot product)
  Query prefix: "Represent this sentence for searching relevant passages: {query}"
  Cached globally in _MODEL_CACHE dict (model loaded once per process)

Alternatives:
  bge-small  → 384-dim (fastest)
  bge-base   → 768-dim
  e5-large-v2 → 1024-dim
```

### Sparse — `SparseEmbeddingModel` (SPLADE)
```
Default: naver/splade-v3
  Formula: relu(log(1 + logits)), max pooled across positions
  Output: {token_id: weight}   (only weights > 0.01 kept)

Fallback (if transformers unavailable):
  TF-style {hash(token) % 30000: count/total} for top-50 tokens
```

---

## 20. Index and Storage Architecture

### Qdrant — Vector Store
```
Main collection: atlas_docs (env: QDRANT_COLLECTION)
  Dense index:   VectorParams(size=1024, distance=COSINE, HNSW m=16, ef_construct=100)
  Sparse index:  SparseVectorParams(on_disk=False)
  Optimizer:     indexing_threshold=10_000

CLaRa collection: clara_memory_index
  Dense only:    VectorParams(size=1024, distance=COSINE)
  Payload per point: {doc_id, original_text[:512], encoded_text}
```

### OpenSearch — BM25 Lexical Store
```
Index: atlas_docs (env: OPENSEARCH_INDEX)
Used for: sparse_search() when SPARSE_BACKEND=opensearch
BM25 inverted index on chunk content + metadata
```

### Neo4j — Knowledge Graph
```
Version: Neo4j 5
Labels: Entity, Person, Team, Service, Incident, Customer, System
Relationships: MEMBER_OF, OWNS, DEPENDS_ON, CAUSED_BY, AFFECTED, RESOLVED, ESCALATED_TO
Constraints: UNIQUE on entity.id
Indexes: entity.name, entity.type

Sample nodes:
  Person (EMP-xxxx): name, department, team, email, manager_id
  Team (TEAM-xxx):   name (e.g. "Identity Platform")
  Service:           name (e.g. "Auth Service")
  Incident (INC-xxxx): title, date, root_cause, impacted_customers

Sample edges:
  (Identity Platform)-[:OWNS]→(Auth Service)
  (Billing Service)-[:DEPENDS_ON]→(Postgres)
  (EMP-0042)-[:MEMBER_OF]→(TEAM-PLATFORM_ENGINEERING)
```

### Redis — Cache + Memory
```
atlas:cache:exact:{hash}    → answer string            (TTL 1h)
atlas:cache:semantic:{hash} → JSON {query, vec, answer} (TTL 4h)
atlas:cache:session:{id}    → JSON array               (TTL 4h)
atlas:conv:{id}             → Redis List (conv buffer)  (TTL 1h)
atlas:session:{id}          → Redis Hash (session)      (TTL 1h)
atlas:ltm:facts             → Redis Hash (LTM facts)
atlas:ltm:scores            → Redis ZSet (decay scores)
```

### ChromaDB — Experimentation Store
```
Upserted alongside Qdrant during ingestion.
Not used in query path (for notebook experiments).
```

---

## 21. Frontend Architecture

**Directory:** `frontend/`  
**Stack:** React 19, TypeScript 5.9, Vite 7, TailwindCSS 3.4, Zustand 5, TanStack Query 5

### Component tree
```
main.tsx
└── App.tsx (RouterProvider)
    └── Layout.tsx (sidebar + main)
        ├── Sidebar.tsx             ← conversation list, new chat button
        └── ChatPage.tsx            ← main chat view
            ├── ChatHeader.tsx
            ├── MessageList.tsx     ← user/assistant turns + citation chips
            │   └── SourceCards.tsx ← citation source tile grid
            ├── Composer.tsx        ← query input + send button
            ├── InsightsPanel.tsx   ← query type, routing, confidence, telemetry
            └── SourceDrawer.tsx    ← slide-out drawer with full citation detail
```

### State architecture
```
Client state (Zustand + localStorage persist)
  useConversationsStore:
    conversations[]        ← persisted to localStorage "atlas-forge-conversations"
    createConversation()
    addMessage()
    updateInsights()
    updateLastAssistantMessage()
    Max: 30 conversations, 50 messages each

  useUIStore:
    sidebarOpen, activeDrawer, etc.

Server state (TanStack Query)
  useQuery: eval results, health
  useMutation: sendMessage, submitFeedback
```

### Key design decision
The backend has **no GET /chats endpoint**. Conversation metadata (title, message history, source cards, insights) is **owned entirely by the client** (localStorage + Zustand). The backend owns retrieval state via LangGraph checkpoints keyed by `conversation_id`. Multi-turn context is maintained by passing the same `conversation_id` on every request — LangGraph's checkpointer reconstructs the conversation state from that key.

### API client (`frontend/src/lib/api.ts`)
```typescript
const API_BASE = '/api/v1';   // always relative — Vite proxies to :8080
credentials: 'include'        // forwards httpOnly cookies for future auth

api.sendMessage({query, conversation_id})  → BackendQueryResponse
api.submitFeedback(payload)               → BackendFeedbackResponse
api.health()                              → {status, version}
api.triggerIngest({source_dir?, chunk_strategy?})
api.evalResults()
```

### Data transformation pipeline
```
BackendQueryResponse (raw API JSON)
  ↓ backendCitationToSourceCard()
SourceCard[] (displayed in SourceCards.tsx)
  ↓ backendCitationToUICitation()
Citation[] (inline chips in MessageList.tsx)
  ↓ deriveQueryAnalysis(), deriveRetrievalStats()
QueryAnalysis, RetrievalStats (displayed in InsightsPanel.tsx)
```

---

## 22. Observability Stack

### Langfuse — LLM Tracing (`observability/langfuse_client.py`)
```
TraceContext(name, session_id, metadata) — context manager
  → creates Langfuse trace on entry
  → trace.score("confidence", value) after synthesis
  → log_feedback(trace_id, score, comment) on user thumbs up/down

Every request gets a trace_id returned in the API response.
Frontend shows trace_id in InsightsPanel for debugging.
```

### Prometheus — Metrics (`observability/metrics.py`)
Metrics server starts on port 8002 at startup.

| Metric | Type | Labels |
|---|---|---|
| `atlas_query_duration_seconds` | Histogram | query_type, status |
| `atlas_queries_total` | Counter | query_type, status |
| `atlas_active_queries` | Gauge | — |
| `atlas_cache_hit_total` | Counter | cache_type |
| `atlas_guardrail_blocks_total` | Counter | layer |
| `atlas_retrieval_recall_at_k` | Gauge | k |
| `atlas_ragas_faithfulness` | Gauge | — |
| `atlas_token_usage_total` | Counter | model, call_type |

### OpenTelemetry (`observability/otel.py`)
OTLP spans for distributed tracing (complements Langfuse).

### Grafana
Dashboards for: latency P50/P95/P99, cache hit rate, guardrail block rate, token usage, retrieval recall.

---

## 23. Evaluation Framework

**Files:** `evals/ragas_suite.py`, `evals/deepeval_suite.py`, `evals/metrics/`

### Golden Dataset
```
datasets/evals/golden/golden_questions.jsonl
  121 Q&A pairs (GOLD-0001 through GOLD-0121)
  Fields: {id, question, answer, evidence: [file_paths], category}
  Categories: lookup, incident, multi-hop, graph, policy
  Examples:
    "Who owns Auth Service?" → "Identity Platform"
    "What caused duplicate invoices?" → "Idempotency mismatch, Kafka replay, retry storm"
    "Which service depends on Neo4j?" → "Graph Query API"
```

### Ragas Metrics
```python
metrics = [faithfulness, answer_relevancy, context_precision, context_recall]

faithfulness:        supported_claims / total_claims  (LLM entailment)
answer_relevancy:    embed reverse-generated questions → cosine vs original
context_precision:   fraction of retrieved chunks actually relevant
context_recall:      does retrieved context cover all ground truth info

CI gate thresholds:
  faithfulness  >= 0.85   ← blocks PR merge if below
  context_recall >= 0.80  ← blocks PR merge if below
```

### Custom Metrics (`evals/metrics/retrieval.py`)
```
Recall@k     = |relevant ∩ top_k| / |relevant|
Precision@k  = |relevant ∩ top_k| / k
MRR          = (1/|Q|) × Σ (1 / rank_first_relevant)
nDCG@k       = DCG@k / IDCG@k
```

### DeepEval (`evals/deepeval_suite.py`)
```
HallucinationMetric       — NLI-based factuality check
ContextualRelevancyMetric — semantic similarity vs expected context
AnswerCorrectnessMetric   — end-to-end factual correctness
```

### CI Integration
```
GitHub Actions → every PR to main:
  python -m evals.ragas_suite --limit 50
  Reads: evals/results/ragas_results.json
  Fails build if faithfulness < 0.85 OR context_recall < 0.80
```

---

## 24. Infrastructure Services

### Local Development — Docker Compose

**File:** `infrastructure/docker-compose.yml`

| Service | Image | Port | Role |
|---|---|---|---|
| qdrant | qdrant/qdrant | 6333 | Dense + sparse vector search + CLaRa memory |
| chroma | chromadb/chroma | 8000 | Experimentation vector store |
| neo4j | neo4j:5 | 7474 (HTTP), 7687 (Bolt) | Knowledge graph |
| opensearch | opensearchproject/opensearch:2 | 9200 | BM25 lexical search |
| redis | redis:7 | 6379 | Cache + conversation memory + LTM |
| langfuse | langfuse/langfuse | 3000 | LLM observability traces |
| postgres | postgres:15 | 5432 | Langfuse backend storage |
| prometheus | prom/prometheus | 9090 | Metrics collection |
| grafana | grafana/grafana | 3001 | Dashboards |

### AWS Production — Managed Service Equivalents

| Local Service | AWS Managed Equivalent | Notes |
|---|---|---|
| Qdrant (Docker) | Qdrant on ECS Fargate + EFS | Stateful, persistent HNSW index |
| OpenSearch (Docker) | Amazon OpenSearch Service | Multi-AZ, KMS encryption, FGAC |
| Neo4j (Docker) | Neo4j on ECS + EFS, or Amazon Neptune | Neptune uses openCypher, not full Cypher |
| Redis (Docker) | Amazon ElastiCache for Redis (Cluster Mode) | TLS + AUTH, Multi-AZ, 3 shards |
| Postgres (Docker) | Amazon RDS PostgreSQL Multi-AZ | Langfuse backend; automated backups |
| Prometheus (Docker) | Amazon Managed Service for Prometheus | Scrapes ECS task metrics |
| Grafana (Docker) | Amazon Managed Grafana | Dashboards linked to AMP |
| LLM (API call) | Lambda Container or SageMaker Endpoint | Open-source model: Llama/Qwen/DeepSeek |

> **Full AWS microservice mapping** (which files deploy to which service, security groups, IAM roles, VPC topology): see **[`atlas-forge/aws_guide.md`](./atlas-forge/aws_guide.md)**.

---

## 25. Complete Data Flow Diagram (ASCII)

```
USER BROWSER
│
│  type query "Who owns Auth Service and what systems does it depend on?"
│
▼
frontend/src/components/chat/Composer.tsx
│  POST /api/v1/query  {query, conversation_id}
▼
apps/api/routers/query.py :: query_endpoint()
│
├─ [PII Check] guardrails/input/pii.py
│    sanitize: "Auth Service" → unchanged (no PII)
│
├─ [Jailbreak Check] guardrails/input/jailbreak.py
│    → clean, continue
│
├─ active_queries_gauge.inc()
├─ TraceContext("query", session_id) → Langfuse trace created
│
▼
agents/graph.py :: graph.ainvoke(initial_state)
│
│  AgentState = {query: "Who owns Auth Service...", cache_hit: False, ...}
│
▼
[NODE: cache_check]  agents/nodes/cache_check.py
│  → cache/service.py :: CacheService.check("Who owns Auth Service...")
│  → exact: SHA-256 → Redis GET → MISS
│  → semantic: embed → cosine scan → MISS (new query)
│  state["cache_type"] = "miss"
│  telemetry = ["cache:miss"]
│
▼ (route_after_cache → "supervisor")
│
[NODE: supervisor]  agents/supervisor.py
│  → gpt-4o-mini classifies query
│  → "graph_heavy" (entity relationships: owns, depends_on)
│  state["query_type"] = "graph_heavy"
│  telemetry += ["classify:graph_heavy"]
│
▼ (route_by_query_type → "graph_agent")
│
[NODE: graph_agent]  agents/nodes/graph_agent.py
│  Step 1: gpt-4o-mini entity extraction
│    → {"entities": [{"name":"Auth Service","type":"Service"}]}
│  Step 2: rag/retrieval/graph.py :: GraphRetriever.search()
│    → Neo4j Cypher: MATCH (e:Entity)-[r*1..2]-(n) WHERE e.name IN ["Auth Service"]
│    → Returns: Identity Platform OWNS Auth Service,
│               Auth Service DEPENDS_ON Postgres, Redis
│  state["graph_context"] = [{entity, relation, neighbor}, ...]
│  state["decomposed_queries"] = ["Who owns Auth Service and what systems does it depend on?"]
│
▼ (edge: graph_agent → retriever)
│
[NODE: retriever]  agents/retriever.py
│  For query "Who owns Auth Service...":
│  rag/retrieval/router.py routes to: _hybrid_search (graph_heavy)
│
│  CONCURRENT:
│  ├─ rag/retrieval/dense.py :: dense_search()
│  │    embed("Who owns Auth Service...") → 1024-dim BGE vector
│  │    Qdrant HNSW → top 100 dense candidates
│  │
│  ├─ rag/retrieval/sparse.py :: sparse_search()
│  │    OpenSearch BM25 → top 100 lexical matches
│  │
│  └─ rag/retrieval/clara_memory.py :: clara_memory_search()
│       embed → clara_memory_index → top 2 compressed memories
│
│  rag/fusion/rrf.py :: reciprocal_rank_fusion(dense, sparse, graph_context)
│    → RRF score = Σ 1/(60 + rank_i) for each list
│    → Merged ranked list (source_branches: dense, sparse, hop_rag, clara_memory)
│
│  rag/reranking/cross_encoder.py :: rerank(query, fused, top_k=10)
│    → BAAI/bge-reranker-large scores all pairs
│    → Cross-encoder score OVERWRITES fusion score
│    → Final top 10 chunks
│
│  state["retrieved_chunks"] = 200 raw candidates
│  state["fused_chunks"]     = RRF-merged list
│  state["reranked_chunks"]  = final top 10
│  state["iteration_count"]  = 1
│  telemetry += ["retrieved:10", "strategy:graph_heavy"]
│
▼ (edge: retriever → compress)
│
[NODE: compress]  agents/nodes/compressor.py
│  Format: "[1] chunk:abc doc:xyz title:Auth Service Overview\n{content}\n---\n..."
│  word_count = 850 >= 200 → compress
│  rag/compression/clara.py :: ClaraCompressor.compress(raw_context, query)
│    → gpt-4o-mini: compress to ~212 words (850 ÷ 4)
│    → Output: dense paragraph preserving all key facts
│  state["raw_context"]        = 850-word formatted context
│  state["compressed_context"] = ~212-word CLaRa output
│  telemetry += ["compression:ratio=0.25"]
│
▼ (edge: compress → synthesizer)
│
[NODE: synthesizer]  agents/nodes/synthesizer.py
│  Input: compressed_context + query
│  gpt-4o (temperature=0.1):
│    System: "Answer using ONLY context. Return JSON {answer, citations, confidence, follow_ups}"
│    → "Auth Service is owned by the Identity Platform team. It depends on Redis for session
│       management and Postgres for user data storage."
│    → citations: [{doc_id:..., title:"Auth Service Overview", excerpt:"Identity Platform OWNS..."}]
│    → confidence: 0.97
│  state["answer"]     = "Auth Service is owned..."
│  state["citations"]  = [{...}]
│  state["confidence"] = 0.97
│
▼ (edge: synthesizer → critic)
│
[NODE: critic]  agents/critic.py
│  gpt-4o-mini fact-checks answer against top-5 chunk excerpts
│  → {passed: true, issues: [], retry_needed: false, confidence_adjustment: 0.0}
│  state["confidence"] += 0.0  → 0.97 (unchanged)
│  state["critique"] = {passed: true, ...}
│
▼ (should_retry → "continue")
│
[NODE: guardrails]  agents/nodes/guardrails.py
│  guardrails/output/hallucination.py
│    → gpt-4o-mini: "grounded: true, score: 0.98"
│  guardrails/output/toxicity.py
│    → Detoxify: all scores < threshold
│  guardrails/output/schema.py
│    → answer non-empty ✓, citations is list ✓, confidence = 0.97 ✓
│  state["guardrail_result"] = {passed: true}
│
▼ (guardrail_gate → "pass")
│
[NODE: responder]  agents/nodes/responder.py
│  Formats final state for API extraction (pass-through)
│
▼ (edge: responder → cache_store)
│
[NODE: cache_store]  agents/nodes/cache_check.py
│  cache_hit=False AND answer non-empty → store
│  cache/service.py :: CacheService.store(query, answer)
│    → concurrent: set_exact(SHA-256 → Redis SET EX 3600)
│                  set_semantic(embed → Redis SET EX 14400 + append to _semantic_store)
│
▼ (edge: cache_store → memory)
│
[NODE: memory]  agents/memory_agent.py
│  memory/short_term.py :: ConversationBuffer.add_turn("user", query)
│  memory/short_term.py :: ConversationBuffer.add_turn("assistant", answer)
│  memory/long_term.py  :: LongTermMemory.maybe_store_fact(...)
│    → len(answer)=120 > 100 AND len(query)=54 > 20 → STORE
│    → atlas:ltm:facts HSET fact_id = {text, score=0.7, stored_at, ...}
│    → atlas:ltm:scores ZADD fact_id 0.7
│
▼ (edge: memory → END)
│
graph.ainvoke() RETURNS AgentState
│
apps/api/routers/query.py
│  trace.score("confidence", 0.97)
│  record_query("graph_heavy", "success", latency_s=1.38)
│  Build QueryResponse:
│    answer = "Auth Service is owned..."
│    citations = [{doc_id, chunk_id, title, source, department, excerpt, score}]
│    confidence = 0.97
│    query_type = "graph_heavy"
│    cache_type = "miss"
│    telemetry = ["cache:miss", "classify:graph_heavy", "retrieved:10",
│                 "strategy:graph_heavy", "compression:ratio=0.25"]
│    latency_ms = 1380.0
│
▼  HTTP 200 JSON
│
frontend/src/components/chat/ChatPage.tsx
│  store.addMessage(assistantMessage)
│
├─ MessageList.tsx → renders answer with inline citation chips
├─ SourceCards.tsx → renders 1 source tile per citation
└─ InsightsPanel.tsx → shows query_type=graph_heavy, confidence=0.97,
                        cache_type=miss, telemetry timeline
```

---

## Summary — Key Design Decisions

| Decision | Rationale |
|---|---|
| LangGraph StateGraph | Explicit node-edge graph with typed state; supports conditional branching, retry loops, checkpointing |
| Cache before supervisor | Eliminates LLM cost entirely on repeat queries (~35% hit rate, 45ms vs 1.4s) |
| 7-type query router | Different query types genuinely need different retrieval strategies; single strategy degrades quality |
| Hybrid RRF fusion | Combining dense (semantic) + sparse (lexical) + graph with RRF rewards cross-source agreement |
| Cross-encoder reranking | Fusion scores alone are noisy; cross-encoder with query-document pairs is more accurate |
| CLaRa compression | Reduces token cost ~4× and improves synthesis by removing irrelevant context noise |
| Critic → retry loop | Self-correcting: poor retrieval identified after synthesis, re-tried up to 3× |
| Dual guardrail layers | Input: block before any compute; Output: after synthesis before user sees it |
| Client-owned conversation state | Avoids backend GET /chats complexity; LangGraph handles retrieval state via thread_id |
| Semantic cache in-memory | Avoids Redis round-trip per cosine comparison; rebuilt from Redis on restart |
| BGE-Large 1024-dim | Higher recall than smaller models; L2-normalisation enables cosine via dot product |
| Detoxify + LLM hallucination | Two different signals for output safety; LLM entailment + token overlap fallback |
