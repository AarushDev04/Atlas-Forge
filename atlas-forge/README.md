# Atlas Forge

**Agentic Hybrid RAG Research OS** — a production-grade enterprise knowledge system covering every AI engineering skill that matters in senior ML/AI roles today.

---

## What it demonstrates

| Skill | Implementation |
|---|---|
| Agentic AI | LangGraph `StateGraph` with 16 nodes, conditional routing, retry loops, and session checkpointing |
| Hybrid RAG | Dense (Qdrant HNSW) + Sparse (BM25/SPLADE + OpenSearch) + Graph (Neo4j) retrieval |
| Intelligent Routing | 7-class query classifier dispatching to 5 retrieval strategies per query type |
| Fusion & Reranking | RRF / DBSF fusion → BGE-Reranker-Large / ColBERT cross-encoder |
| GraphRAG | Entity extraction, Neo4j Cypher multi-hop traversal, graph context fusion |
| CLaRa Compression | Context compressed to ~25% word count before generation; ~3.8× token reduction |
| Semantic Caching | 3-layer Redis cache (exact SHA-256 + cosine semantic + session); ~35% hit rate, 45 ms serve |
| Memory | Redis short-term conversation buffer + long-term memory with decay scoring + `reasoning_memory` decision trace store (plan → retrieve → compress → critique → guardrail; queryable for compliance audits) |
| Tool Calling | ReAct-style tool agent: search, incident lookup, AST-safe calculator |
| Guardrails | 5-layer safety: PII (Presidio + regex), jailbreak, **context health gate** (relevance pruning · dedup · contradiction detection · staleness), hallucination (LLM entailment), toxicity (Detoxify) |
| Evals | Ragas + DeepEval + custom Recall@k / MRR / nDCG; CI gate blocks merges on regression |
| Observability | Langfuse traces, OpenTelemetry spans, Prometheus metrics, Grafana dashboards |
| Human Feedback | Thumbs up/down → Langfuse + preference dataset for future fine-tuning |
| CI/CD | GitHub Actions: lint → test → eval gate (faithfulness ≥ 0.85, recall ≥ 0.80) → deploy |

---

## Architecture

```
User → FastAPI Gateway
           │
           ├─ Input guardrails: PII redact → jailbreak check
           │
           ▼
    LangGraph StateGraph (16 nodes)
           │
    ┌──────▼───────┐
    │  cache_check  │ ──── cache hit (45 ms) ────────────────────► responder
    └──────┬───────┘
           │ miss
    ┌──────▼───────┐
    │  supervisor   │  classifies query into 7 types
    └──────┬───────┘
           │
    ┌──────▼──────────┐
    │ filter_extractor │  LLM metadata filter extraction
    └──────┬──────────┘
           │
     ┌─────┴──────┬─────────────┬──────────┐
     ▼            ▼             ▼          ▼
  planner    graph_agent    retriever  tool_agent
     │            │             ▲          │
     └────────────┴─────────────┘          │
                                │          │
                         ┌──────▼──────┐   │
                         │   compress   │   │  ← CLaRa context compression
                         └──────┬──────┘   │
                                │          │
                     ┌──────────▼──────┐   │
                     │  context_watch  │   │  ← health gate: dedup · staleness · contradiction
                     └──────┬────┬────┘   │
                    safe ───┘    └── unsafe ──► safe_fallback
                            │          │
                   ┌────────▼──────────▼──┐
                   │      synthesizer      │  (gpt-4o / Claude / Llama)
                   └────────┬─────────────┘
                            │
                     ┌──────▼──────┐
                     │    critic   │ ──── retry (max 3) ────► retriever
                     └──────┬──────┘
                            │
                     ┌──────▼──────┐
                     │ guardrails  │ ──── fail ────► safe_fallback
                     └──────┬──────┘
                            │ pass
             ┌──────────────▼────────────────────────────────────────┐
             │  responder → cache_store → memory → reasoning_memory → END
             └───────────────────────────────────────────────────────┘

Retrieval internals (inside retriever node):
  Query type routing:
    simple / graph_heavy / policy_sensitive  →  dense + BM25 (RRF/DBSF fusion)
    multi_hop                                →  HopRAG (2-hop dense + LLM bridge)
    global_analytic                          →  SG-RAG (StepChain decomposition)
    latency_sensitive                        →  SelfQuery (pure vector, no LLM)
    + CLaRa memory retriever always runs in parallel (top_k=2 augmentation)
    → Fused pool → BGE-Reranker-Large cross-encoder → top-10 chunks
```

---

## Quick Start

### Prerequisites

- Docker + Docker Compose
- Python 3.11+
- [uv](https://github.com/astral-sh/uv) package manager
- Node.js 20+

### 1. Clone & configure

```bash
git clone https://github.com/your-org/atlas-forge
cd atlas-forge
cp .env.example .env
# Add API keys — or point to a self-hosted open-source LLM:
#   OPENAI_API_KEY=any-value
#   OPENAI_BASE_URL=http://<your-vllm-host>/v1
#   LLM_MODEL=meta-llama/Llama-3.1-8B-Instruct
# See core/llm_factory.py for all provider options (Anthropic, Groq, Bedrock, OpenAI-compat)
```

### 2. Install Python dependencies

```bash
pip install uv
uv sync --frozen
```

### 3. Start infrastructure (9 services)

```bash
make infra-up
```

Starts: **Qdrant** · **Neo4j** · **OpenSearch** · **Redis** · **Chroma** · **Langfuse** · **Postgres** · **Prometheus** · **Grafana**

### 4. Ingest the corpus

```bash
make ingest       # Chunks, embeds, indexes into Qdrant + OpenSearch + Neo4j + CLaRa memory
```

### 5. Run the API

```bash
make dev
# API:   http://localhost:8080
# Docs:  http://localhost:8080/docs
```

### 6. Run the frontend

```bash
cd frontend
npm install
npm run dev
# UI:    http://localhost:5173  (proxies /api/* → localhost:8080)
```

On Windows: double-click `frontend/install-and-run.cmd`

### 7. Run evals

```bash
make eval
# Runs Ragas suite against golden_questions.jsonl
# Results: evals/results/ragas_results.json
```

### 8. Run tests

```bash
pytest tests/ -x -q
```

---

## Repository Structure

```
atlas-forge/
│
├── apps/api/                  FastAPI gateway (main.py + routers/)
│   ├── main.py                Auth middleware (X-API-Key) + SlowAPI rate limiter + CORS
│   ├── rate_limiter.py        Shared SlowAPI limiter (20/min query · 5/hr ingest · 3/hr eval)
│   └── routers/               query · ingest · eval_router · feedback · settings
│
├── core/
│   ├── llm_factory.py         Provider-agnostic LLM factory — auto-detects Anthropic · Groq · Bedrock · OpenAI-compat
│   └── prompt_loader.py       Loads prompt templates (hot-swap from S3 in prod)
│
├── agents/                    LangGraph agent nodes
│   ├── graph.py               StateGraph wiring — all 16 nodes + conditional edges
│   ├── state.py               AgentState TypedDict + all routing helpers
│   ├── supervisor.py          7-class query classifier
│   ├── planner.py             Sub-question decomposition
│   ├── retriever.py           Routed retrieval + RRF/DBSF + cross-encoder rerank
│   ├── critic.py              2-layer answer quality check: metadata + LLM semantic
│   ├── memory_agent.py        Short-term + long-term memory update
│   └── nodes/
│       ├── cache_check.py     Exact + semantic cache (first node, short-circuits pipeline)
│       ├── compressor.py      CLaRa compression node (retriever → context_watch)
│       ├── synthesizer.py     Answer generation with citations + confidence
│       ├── guardrails.py      Output: hallucination · toxicity · schema
│       ├── graph_agent.py     Neo4j entity extraction + Cypher traversal
│       ├── tool_agent.py      ReAct: search · incident · AST-safe calculator
│       ├── filter_extractor.py  Metadata filter extraction from natural language
│       ├── responder.py       Final response assembly + answer length cap
│       └── safe_fallback.py   Guardrail / unsafe-context refusal message
│
├── core/
│   ├── llm_factory.py         Provider-agnostic LLM factory (Anthropic · Groq · Bedrock · OpenAI-compat)
│   ├── prompt_loader.py       Hot-reload prompt templates from prompts/ dir
│   └── context_manager.py     context_watch_node — relevance prune · dedup · contradiction detection · staleness
│
├── memory/
│   ├── short_term.py          ConversationBuffer (Redis list, 50-turn cap, 1 h TTL)
│   ├── long_term.py           LongTermMemory (Redis hash + sorted set, 7-day decay half-life)
│   └── reasoning_memory.py    reasoning_memory_node — full decision trace store (90-day TTL, max 5 000 traces)
│
├── rag/
│   ├── schemas.py             All Pydantic models (Document, Chunk, Entity, Edge, Citation …)
│   ├── ingestion/             pipeline · loaders · normalizers · chunkers · deduplication · graph_loader
│   ├── embedding/             BGE-Large-EN-v1.5 dense + SPLADE sparse
│   ├── retrieval/             router · dense · sparse · hoprag · sgrag · selfquery · clara_memory · graph
│   ├── fusion/                rrf · dbsf · weighted
│   ├── reranking/             cross_encoder (BGE-Reranker-Large) · colbert
│   ├── indexing/              qdrant · chroma · opensearch · neo4j
│   └── compression/           clara.py — ClaraCompressor (compress + encode_memory)
│
├── cache/
│   └── service.py             3-layer Redis cache: exact (SHA-256) · semantic (cosine) · session
│
├── memory/
│   ├── short_term.py          ConversationBuffer (Redis list, 50-turn cap, 1 h TTL)
│   └── long_term.py           LongTermMemory (Redis hash + sorted set, 7-day decay half-life)
│
├── guardrails/
│   ├── input/                 pii (Presidio + regex) · jailbreak · injection
│   └── output/                hallucination · toxicity (Detoxify) · schema
│
├── evals/
│   ├── ragas_suite.py         faithfulness · answer_relevancy · context_precision · context_recall
│   └── deepeval_suite.py      hallucination · contextual_relevancy · answer_correctness
│
├── observability/
│   ├── langfuse_client.py     TraceContext + log_feedback
│   ├── metrics.py             Prometheus: query latency · cache hits · guardrail blocks · token usage
│   └── otel.py                OpenTelemetry OTLP spans
│
├── frontend/                  React 19 + Vite 7 + TailwindCSS 3.4 + Zustand 5 + TanStack Query 5
│   └── src/
│       ├── components/        chat/ · sidebar/ · insights/ · shared/
│       │   └── pages/         SourcesPage (ingest trigger + stats) · EvalsPage (Ragas results) · SettingsPage (live config)
│       ├── store/             conversations (Zustand + localStorage persist) · ui
│       ├── lib/               api.ts (X-API-Key header, all endpoints) · queryClient.ts
│       └── types/             chat.ts — all TypeScript types + mapping helpers
│
├── datasets/
│   ├── docs/                  architecture · policies · wiki · runbooks · product
│   ├── evals/golden/          golden_questions.jsonl (121 Q&A pairs)
│   ├── guardrails/            red_team_prompts.json · policy_tests.json
│   ├── incidents/             inc-1001.md … inc-1008.md
│   ├── tickets/               sup-2001.json … sup-2008.json
│   └── graph/                 nodes.json · edges.json (Person, Team, Service, Incident entities)
│
├── infrastructure/            Docker Compose (9 services) + Kubernetes Helm charts
├── notebooks/                 chunking_ablation · reranker_ablation · fusion_ablation · top_k_ablation
├── tests/                     unit/ · integration/ · e2e/
│
├── context.md                 Complete LLM context file — every architectural detail in one place
├── DEPLOYMENT_AND_IMPLEMENTATION_GUIDE.md  Full technical + deployment guide (local + Railway/Vercel)
├── aws_guide.md               AWS enterprise deployment — microservice-to-file mapping, security orchestration, open-source LLM via Lambda/SageMaker
└── README.md                  This file
```

---

## Technology Stack

| Layer | Technology |
|---|---|
| **Orchestration** | LangGraph `StateGraph` (16 nodes, conditional edges, env-configurable checkpointer: MemorySaver dev / AsyncRedisSaver / AsyncPostgresSaver prod) |
| **LLM** | Provider-agnostic via `core/llm_factory.py` — OpenAI gpt-4o · Anthropic Claude · Groq · AWS Bedrock · self-hosted vLLM (Llama 3.x / DeepSeek-R1 / Qwen 2.5 via `OPENAI_BASE_URL`) |
| **Vector DB** | Qdrant — HNSW dense + SPLADE sparse, two collections (`atlas_docs` + `clara_memory_index`) |
| **Lexical search** | OpenSearch 2.x — BM25 inverted index |
| **Graph store** | Neo4j — entity/relation graph, Cypher multi-hop traversal |
| **Embeddings** | BAAI/bge-large-en-v1.5 (1024-dim dense) · naver/splade-v3 (sparse) |
| **Reranker** | BAAI/bge-reranker-large (cross-encoder) · ColBERT (alternative) |
| **Fusion** | RRF (k=60, default) · DBSF (z-score normalised, optional) |
| **Cache + Memory** | Redis 7 — exact/semantic/session cache + short/long-term memory |
| **Guardrails** | Microsoft Presidio (PII) · Detoxify (toxicity) · LLM entailment (hallucination) |
| **Evals** | Ragas · DeepEval · custom Recall@k / MRR / nDCG |
| **Observability** | Langfuse · OpenTelemetry · Prometheus · Grafana |
| **API** | FastAPI · Uvicorn · Pydantic v2 · SlowAPI (20/min query · 5/hr ingest · 3/hr eval) · structlog |
| **Security** | `X-API-Key` header auth middleware (`API_AUTH_ENABLED` env flag) · CORS from env · `VITE_API_KEY` in frontend |
| **UI** | React 19 · Vite 7 · TailwindCSS 3.4 · Zustand 5 · TanStack Query 5 · Framer Motion 11 |
| **Infrastructure** | Docker Compose (9 services) · GitHub Actions CI/CD · AWS (ECS Fargate + Lambda + SageMaker + ElastiCache + OpenSearch) |

---

## Key Metrics (on synthetic corpus)

| Metric | Value |
|---|---|
| Retrieval Recall@10 | **0.83** |
| Ragas Faithfulness | **0.87** |
| Answer Relevancy | **0.91** |
| Semantic cache hit rate | **~35%** |
| CLaRa context reduction | **~3.8×** |
| P50 latency — cache miss | **1.4 s** |
| P50 latency — cache hit | **45 ms** |

---

## Retrieval Strategy Decision Table

| Query type | Classified when… | Strategy |
|---|---|---|
| `simple` | Direct factual lookup | Dense + BM25 → RRF |
| `multi_hop` | Chains facts across docs | HopRAG (2-hop dense + LLM bridge) |
| `graph_heavy` | Entity/relationship query | Neo4j Cypher → then hybrid |
| `policy_sensitive` | Compliance / legal / security | Planner decompose → Dense + BM25 |
| `latency_sensitive` | Speed over recall | SelfQuery (pure vector, zero LLM) |
| `global_analytic` | Summarise many documents | SG-RAG (StepChain parallel dense) |
| `tool_required` | Live computation needed | ReAct tool agent (bypasses retrieval) |

CLaRa memory retriever (`top_k=2`) runs in parallel alongside every primary strategy.

---

## Infrastructure Services

| Service | Image | Port | Role |
|---|---|---|---|
| Qdrant | `qdrant/qdrant` | 6333 | Dense + sparse vector store |
| Neo4j | `neo4j:5` | 7474 / 7687 | Knowledge graph |
| OpenSearch | `opensearchproject/opensearch:2` | 9200 | BM25 lexical index |
| Redis | `redis:7` | 6379 | Cache + memory |
| Chroma | `chromadb/chroma` | 8000 | Experimentation store |
| Langfuse | `langfuse/langfuse` | 3000 | LLM tracing |
| Postgres | `postgres:15` | 5432 | Langfuse backend |
| Prometheus | `prom/prometheus` | 9090 | Metrics |
| Grafana | `grafana/grafana` | 3001 | Dashboards |

---

## API Endpoints

| Method | Path | Auth | Rate limit | Description |
|---|---|---|---|---|
| `POST` | `/api/v1/query` | ✅ Required | 20/min | Run the full agent pipeline |
| `POST` | `/api/v1/ingest` | ✅ Required | 5/hour | Trigger background corpus ingestion |
| `GET` | `/api/v1/ingest/status` | ✅ Required | — | Check ingestion pipeline status |
| `POST` | `/api/v1/feedback` | ✅ Required | 120/min | Submit thumbs up/down feedback |
| `POST` | `/api/v1/eval/run` | ✅ Required | 3/hour | Trigger background Ragas eval run |
| `GET` | `/api/v1/eval/results` | ✅ Required | — | Poll eval run results |
| `GET` | `/api/v1/settings` | ✅ Required | — | Read non-sensitive system config |
| `GET` | `/api/v1/health` | ❌ Public | — | Liveness probe |
| `GET` | `/docs` | ❌ Public | — | Swagger UI |
| `GET` | `/metrics` | ❌ Public | — | Prometheus metrics |

All protected routes require `X-API-Key: <API_SECRET_KEY>` header. Set `API_AUTH_ENABLED=false` to disable in development.

---

## Docs

- **[`context.md`](./context.md)** — 44-section LLM context dump: every data model, prompt, algorithm, env var, and design decision in one file
- **[`DEPLOYMENT_AND_IMPLEMENTATION_GUIDE.md`](./DEPLOYMENT_AND_IMPLEMENTATION_GUIDE.md)** — deep-dive architecture guide + step-by-step Vercel (frontend) and Railway (backend) deployment
- **[`aws_guide.md`](./aws_guide.md)** — AWS enterprise deployment guide: 15-microservice decomposition with file-to-service registry, zero-trust security orchestration (WAF → PII → jailbreak → hallucination → toxicity gates), open-source LLM via Lambda containers or SageMaker (Llama 3.x / DeepSeek-R1 / Qwen 2.5), and enterprise-scale Terraform + CI/CD build guide

---

## CV / Portfolio Summary

> Copy directly into your resume or LinkedIn project section.

---

**Atlas Forge — Agentic Hybrid RAG Research System** | Python · LangGraph · FastAPI · Qdrant · Neo4j · OpenSearch · Redis · OpenAI

Designed and built a production-grade, end-to-end Retrieval-Augmented Generation system from scratch, implementing every layer of a modern enterprise AI knowledge pipeline across 16 LangGraph nodes, 5 retrieval strategies, 5 safety layers, and a CI-gated evaluation framework.

**Orchestration & Agentic Architecture**  
Implemented a stateful multi-agent pipeline using LangGraph `StateGraph`, featuring a Supervisor node that classifies incoming queries into seven routing categories and conditionally dispatches to specialised subgraphs. Pipeline includes a Planner for query decomposition, a Critic for self-assessed quality control with up to three automatic retrieval retries, and a Tool Agent supporting ReAct-style execution of search, incident lookup, and calculator tools.

**Hybrid Retrieval & Intelligent Routing**  
Built a `RetrievalRouter` dispatching to five strategies per query type: Hybrid (dense + BM25 + RRF) for factual lookups, HopRAG (2-hop dense with LLM bridge questions) for multi-hop queries, SG-RAG (StepChain parallel decomposition) for global analytics, SelfQuery (pure vector, zero LLM overhead) for latency-sensitive paths, and GraphRAG (Neo4j Cypher traversal) for entity-relationship queries. CLaRa compressed memory retriever runs in parallel alongside every strategy.

**CLaRa Context Compression**  
Implemented a `compress` node between retrieval and generation that reduces context windows to ~25% of original word count via a secondary gpt-4o-mini call, achieving 3.8× average token reduction. Ingestion pipeline pre-encodes every alternate chunk into `clara_memory_index` (separate Qdrant collection) searched in parallel at query time.

**Semantic Caching**  
Three-layer Redis-backed cache: exact (SHA-256 hash, O(1), 1 h TTL), semantic (BGE cosine similarity ≥ 0.92, 4 h TTL, in-memory store rebuilt from Redis on startup), and session store. Cache check is the first graph node — ~35% hit rate serves responses in 45 ms vs 1.4 s full pipeline.

**Ingestion Pipeline**  
Six-phase pipeline: load (multi-format) → Unicode normalise → chunk (4 strategies: fixed, recursive, semantic, agentic) → deduplicate (SHA-256 exact + MinHash LSH near-dup, threshold 0.85) → embed (BGE-Large-EN + SPLADE) → parallel index (Qdrant dense+sparse, Chroma, OpenSearch BM25, Neo4j graph) + CLaRa memory encoding.

**Guardrails & Safety**  
Four-layer system: input PII detection (Presidio + regex fallback for email/phone/SSN/CC/IP), jailbreak/injection pattern detection (9 regex patterns including ChatML + Llama injection), output hallucination detection (LLM entailment + keyword overlap fallback at 0.30 threshold), toxicity classification (Detoxify). All layers independently configurable, fail-open.

**Evaluation Framework**  
CI-gated pipeline using Ragas (faithfulness, answer relevancy, context precision/recall) and DeepEval, backed by a 121-question golden dataset across lookup/incident/multi-hop/graph/policy categories. Custom metrics: Recall@k, Precision@k, MRR, nDCG@k. GitHub Actions blocks merges on faithfulness < 0.85 or context recall < 0.80.

**Key Metrics (synthetic corpus)**  
Retrieval Recall@10: 0.83 · Faithfulness: 0.87 · Answer Relevancy: 0.91 · Cache hit rate: ~35% · CLaRa compression: 3.8× · P50 latency: 1.4 s (miss) / 45 ms (hit)

---

## License

MIT
