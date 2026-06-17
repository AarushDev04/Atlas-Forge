# Atlas Forge — Architecture Reference

## System Overview

Atlas Forge is a multi-agent RAG system designed to answer complex enterprise knowledge questions. The architecture separates concerns into distinct layers: ingestion, retrieval, fusion, generation, safety, and observability.

## Component Diagram

```
                         USER QUERY
                              │
                              ▼
                    ┌─────────────────┐
                    │   FastAPI API   │
                    │  Input Guards   │
                    │ (PII, Jailbreak)│
                    └────────┬────────┘
                             │
                             ▼
                    ┌─────────────────┐
                    │  LangGraph      │
                    │  Supervisor     │ ← classifies query type
                    └────────┬────────┘
                             │
           ┌─────────────────┼─────────────────┐
           │                 │                  │
           ▼                 ▼                  ▼
    ┌────────────┐   ┌─────────────┐   ┌──────────────┐
    │  Planner   │   │ Graph Agent │   │  Tool Agent  │
    │(decompose) │   │(entity extr)│   │(SQL,calc,API)│
    └─────┬──────┘   └──────┬──────┘   └──────┬───────┘
          │                 │                  │
          └─────────────────┼──────────────────┘
                            │
                            ▼
                   ┌──────────────────┐
                   │ Retrieval Agent  │
                   │  ┌────────────┐  │
                   │  │Dense (Qdrant│  │
                   │  │HNSW top-100│  │
                   │  └────────────┘  │
                   │  ┌────────────┐  │
                   │  │Sparse/BM25 │  │
                   │  │(OpenSearch)│  │
                   │  └────────────┘  │
                   │  ┌────────────┐  │
                   │  │Graph (Neo4j│  │
                   │  │traversal)  │  │
                   │  └────────────┘  │
                   └────────┬─────────┘
                            │
                            ▼
                   ┌──────────────────┐
                   │  Fusion Layer    │
                   │  RRF / DBSF /    │
                   │  Weighted        │
                   └────────┬─────────┘
                            │
                            ▼
                   ┌──────────────────┐
                   │Cross-Encoder     │
                   │Reranker (top-10) │
                   └────────┬─────────┘
                            │
                            ▼
                   ┌──────────────────┐
                   │ Answer Synthesis │
                   │ + Citations      │
                   │ + Confidence     │
                   └────────┬─────────┘
                            │
                            ▼
                   ┌──────────────────┐
                   │  Critic Agent   │
                   │ (grounding check│  ─── retry → Retrieval
                   │  completeness)  │
                   └────────┬─────────┘
                            │
                            ▼
                   ┌──────────────────┐
                   │ Guardrail Layer  │
                   │ Hallucination    │
                   │ Toxicity         │
                   │ Schema           │
                   └────────┬─────────┘
                            │
                     ┌──────┴──────┐
                     │             │
                   PASS           FAIL
                     │             │
                     ▼             ▼
               ┌──────────┐  ┌──────────┐
               │ Responder│  │  Safe    │
               │+ Memory  │  │ Fallback │
               └──────────┘  └──────────┘
```

## Data Flow

### Ingestion Time

```
Raw Documents → Normalise → Chunk (recursive/semantic) → Deduplicate
    → Embed (bge-large-en) → Index into:
        ├── Qdrant (dense + sparse hybrid)
        ├── Chroma (dev/experimentation)
        ├── OpenSearch (BM25 lexical)
        └── Neo4j (entities + relationships)
```

### Query Time (≤ 2s P95 target)

```
Query → Input Guards → Supervisor (route, 50ms)
    → Retrieval (parallel, 200ms)
        ├── Dense: embed(query) → Qdrant top-100
        ├── Sparse: tokenise(query) → OpenSearch BM25 top-100
        └── Graph: NER → Neo4j traversal top-50
    → Fusion: RRF merge → 200 unique candidates
    → Rerank: CrossEncoder top-10 (300ms)
    → Synthesis: LLM answer + citations (800ms)
    → Critic: grounding check (200ms)
    → Guardrails: safety check (100ms)
    → Memory: persist turn (async)
    → Response
```

## Technology Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Orchestration | LangGraph | Stateful, branching, checkpointing built-in |
| Vector DB | Qdrant | Native hybrid (dense+sparse), RRF/DBSF built-in |
| Dev store | Chroma | Lightweight, metadata queries, easy reset |
| Lexical search | OpenSearch | True BM25, not approximation |
| Graph DB | Neo4j | Industry standard, APOC + GDS plugins |
| Reranker | bge-reranker-large | Best precision/speed tradeoff at time of build |
| Eval | Ragas + DeepEval | Complementary: Ragas for RAG-specific, DeepEval for agent |
| Observability | Langfuse | Purpose-built for LLM traces and eval scoring |
| LLM serving | vLLM | OpenAI-compat API, supports open-weight models |

## State Persistence

Short-term: Redis TTL conversation buffers (1h)
Long-term: Redis sorted set with exponential decay scoring
Graph: LangGraph MemorySaver (in-memory dev) → PostgreSQL/Redis checkpointer (production)
