# Atlas Forge — AWS Architecture & Implementation Guide

> **Audience:** Senior ML/AI Engineers, Platform Engineers, and Cloud Architects deploying Atlas Forge to AWS at enterprise scale.  
> **Priority:** Data security is non-negotiable — every architectural decision in this guide defaults to the most secure option.  
> **LLM Inference:** Designed for open-source models (Llama 3.x, DeepSeek-R1, Qwen 2.5) served via AWS Lambda containers or Amazon SageMaker. Provider is TBD and swappable via a single environment variable (`LLM_MODEL`).

---

## Table of Contents

1. [Architecture Philosophy & Three-Tier Overview](#1-architecture-philosophy--three-tier-overview)
2. [AWS Service Layer Mapping](#2-aws-service-layer-mapping)
3. [Microservice Decomposition — File-to-Service Registry](#3-microservice-decomposition--file-to-service-registry)
4. [Security Orchestration — Zero-Trust Enterprise Posture](#4-security-orchestration--zero-trust-enterprise-posture)
5. [Service Connections & Orchestration Map](#5-service-connections--orchestration-map)
6. [Open-Source LLM Inference on AWS](#6-open-source-llm-inference-on-aws)
7. [Complete Data Flow Walkthrough](#7-complete-data-flow-walkthrough)
8. [Enterprise-Scale Technical Build Guide](#8-enterprise-scale-technical-build-guide)

---

## 1. Architecture Philosophy & Three-Tier Overview

Atlas Forge maps onto three progressively complex AWS deployment tiers, each corresponding to a real-world scale point.

### Tier 1 — Student / Developer (Serverless-First)

```
User → Lambda Function URL (API)
         │
         ├─ Input Guardrails Lambda (PII + jailbreak)
         │
         ├─ Qdrant on EC2 (vector_db)
         ├─ DynamoDB (metadata + semantic_cache with TTL)
         └─ S3 (storage_raw)
              │
              └─ CloudWatch Logs (observability)
```

**Cost target:** < $10/month. Suitable for portfolios and proof-of-concept.  
**LLM:** Lambda container with Llama 3.1 8B or Qwen2.5-7B (quantized, fits within 10 GB Lambda memory).

---

### Tier 2 — Production (VPC + ECS Fargate + Managed Services)

```
User → CloudFront → WAF → ALB
                           │
                    ECS Fargate: API Service
                           │
                    ECS Fargate: Orchestrator (LangGraph)
                    ┌──────┴───────────────────────────────────┐
                    │              │             │              │
              ECS: Retrieval  Lambda: LLM   Lambda:         ECS: Ingestion
              Service         Inference     Guardrails       Pipeline
                    │                                          │
         ┌──────────┼──────────────┐                ┌─────────┼──────────┐
         │          │              │                │         │          │
      Qdrant     Neptune/     OpenSearch         S3 (raw)  OpenSearch  Qdrant
      (ECS)      Neo4j (ECS)  (managed)                    (indexing)  (indexing)

ElastiCache Redis Cluster ←──── All services (cache + memory)
RDS PostgreSQL ←──────────────── Langfuse backend
CloudWatch + X-Ray ←────────────── All services (logs + traces)
Secrets Manager ←────────────────── All services (credentials)
KMS ←────────────────────────────── All storage (encryption)
```

**Cost target:** ~$500–800/month. Suitable for team or enterprise internal deployment.

---

### Tier 3 — Enterprise / Multi-Region (Full SOC 2 / HIPAA Posture)

```
Route 53 (Global DNS + Health Checks)
    │
    ├─ us-east-1 (primary)
    │       │
    │   CloudFront + WAF (OWASP managed rules + custom RAG rules)
    │       │
    │   ALB (Multi-AZ) → ECS Fargate (API + Orchestrator)
    │       │
    │   SageMaker Real-Time Endpoint (LLM, multi-AZ, auto-scaling)
    │       │
    │   ElastiCache for Redis (Cluster Mode, Multi-AZ, TLS + auth)
    │   Amazon OpenSearch Service (Multi-AZ, encryption, VPC)
    │   Qdrant on ECS with EFS (stateful, Multi-AZ)
    │   Amazon Neptune / Neo4j Enterprise (graph store)
    │   RDS PostgreSQL Multi-AZ (Langfuse + metadata)
    │   S3 (Object Lock + Intelligent Tiering + KMS)
    │
    └─ us-west-2 (DR / replica)
            │
        Read replicas + S3 replication + DynamoDB Global Tables

Security Plane (cross-cutting):
    AWS Shield Advanced → GuardDuty → Macie → Security Hub
    CloudTrail (all regions) → S3 (immutable log bucket, Object Lock)
    AWS Config → Conformance Packs (SOC 2, HIPAA)
    VPC Flow Logs → CloudWatch → Athena (queryable audit trail)
```

**Cost target:** $3,000–8,000/month depending on traffic.

---

## 2. AWS Service Layer Mapping

The five architectural layers from the system design diagrams map to Atlas Forge components as follows:

| Layer | Diagram Name | AWS Services | Atlas Forge Components |
|---|---|---|---|
| **Layer 1** | Data & Storage | S3, DynamoDB, RDS PostgreSQL, OpenSearch | `datasets/`, `rag/schemas.py`, `rag/indexing/` |
| **Layer 2** | Compute & Interface | ECS Fargate, Lambda, ALB, API Gateway | `apps/api/`, `agents/`, `rag/retrieval/` |
| **Layer 3** | AI & Inference | SageMaker / Lambda Container, vLLM/TGI | `core/llm_factory.py`, `agents/nodes/synthesizer.py`, `rag/compression/clara.py` |
| **Layer 4** | Caching & Memory | ElastiCache Redis (Cluster Mode + TLS) | `cache/service.py`, `memory/short_term.py`, `memory/long_term.py` |
| **Layer 5** | Monitoring | CloudWatch, X-Ray, Prometheus, Grafana | `observability/langfuse_client.py`, `observability/metrics.py`, `observability/tracing.py` |

---

## 3. Microservice Decomposition — File-to-Service Registry

Every file in the Atlas Forge codebase is assigned to exactly one AWS-hosted microservice. Services communicate exclusively over private VPC endpoints with mTLS.

---

### MS-01: Edge & API Gateway Service

**AWS:** CloudFront Distribution → AWS WAF (WebACL) → Application Load Balancer → API Gateway (HTTP API) or ECS Service (FastAPI)  
**VPC Layer:** Public Subnet (ALB only) — all other services live in Private Subnets  
**IAM Role:** `atlas-api-role` — read-only access to Secrets Manager; no direct DB access

| File | Purpose |
|---|---|
| `apps/api/main.py` | FastAPI application entry point; CORS, Prometheus metrics startup, cache init |
| `apps/api/routers/query.py` | `POST /api/v1/query` — validates request, triggers guardrails, invokes LangGraph |
| `apps/api/routers/ingest.py` | `POST /api/v1/ingest` — triggers Step Functions ingestion workflow |
| `apps/api/routers/eval_router.py` | `GET /api/v1/eval` — fires evaluation pipeline, returns Ragas scores |
| `apps/api/routers/feedback.py` | `POST /api/v1/feedback` — writes thumbs up/down to Langfuse + DynamoDB |

**Dockerfile target:** `apps/api/` — build with `uvicorn apps.api.main:app --host 0.0.0.0 --port 8080`  
**Environment variables (from Secrets Manager):** `REDIS_URL`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `OPENAI_API_KEY` (vLLM proxy key)

**Security hardening:**
- WAF rules: OWASP Core Rule Set + rate limiting (1000 req/IP/minute)
- CORS: restricted to CloudFront distribution domain only (`allow_origins` in `main.py` updated to CloudFront URL)
- ALB access logs → S3 (encrypted, KMS)
- Request size limit: 1 MB max via WAF

---

### MS-02: Orchestrator Service (LangGraph Agent Core)

**AWS:** ECS Fargate — `rag-orchestrator` task definition; 2 vCPU, 8 GB memory; Private App Subnet  
**IAM Role:** `atlas-orchestrator-role` — invoke Lambda (LLM, Guardrails), read ElastiCache, write CloudWatch metrics  
**Triggered by:** MS-01 API Service via internal ALB (VPC-internal target group)

| File | Purpose |
|---|---|
| `agents/graph.py` | Full compiled `StateGraph` — 14 nodes, all conditional edges |
| `agents/state.py` | `AgentState` TypedDict; routing helpers: `route_after_cache`, `route_by_query_type`, `should_retry`, `guardrail_gate` |
| `agents/supervisor.py` | 7-class query classifier (`simple`, `multi_hop`, `graph_heavy`, `policy_sensitive`, `latency_sensitive`, `global_analytic`, `tool_required`) |
| `agents/planner.py` | Sub-question decomposer — breaks complex queries into 2–5 sub-questions |
| `agents/retriever.py` | Retrieval orchestrator — invokes MS-04 Retrieval Service via HTTP; fuses + reranks results |
| `agents/critic.py` | LLM-based quality checker — triggers retry (max 3) back to retriever if confidence < threshold |
| `agents/memory_agent.py` | Reads/writes short-term + long-term memory (MS-07 ElastiCache Redis) |
| `agents/nodes/cache_check.py` | First pipeline node — exact (SHA-256) + semantic (cosine ≥ 0.92) cache check; short-circuits if hit |
| `agents/nodes/compressor.py` | CLaRa compression node — calls LLM (fast=True) to compress retrieved context ~75% |
| `agents/nodes/synthesizer.py` | Final answer generation via primary LLM with citations + confidence score |
| `agents/nodes/guardrails.py` | Output safety gate — calls MS-06 Guardrails Lambda for hallucination + toxicity check |
| `agents/nodes/responder.py` | Final response formatter — assembles citations, confidence, metadata |
| `agents/nodes/safe_fallback.py` | Refusal message when guardrails block response |
| `agents/nodes/graph_agent.py` | Neo4j entity extraction + Cypher traversal — calls MS-09 Graph Store |
| `agents/nodes/tool_agent.py` | ReAct tool executor — search, incident lookup, AST-safe calculator |
| `core/llm_factory.py` | LLM provider factory — routes to SageMaker/Lambda via `OPENAI_BASE_URL`; supports Anthropic, Groq, Bedrock, OpenAI-compatible |
| `core/prompt_loader.py` | Loads prompt templates; prompts stored in S3 bucket for hot-swapping without redeploy |

**Scaling:** ECS Service Auto Scaling — target-tracking on ALB `RequestCountPerTarget`, min 2 / max 20 tasks  
**Checkpointer:** `MemorySaver` → swap to Redis checkpointer (`langgraph-checkpoint-redis`) in production for state persistence across tasks

---

### MS-03: LLM Inference Service (Open-Source Model Endpoint)

**AWS Option A (7B–8B models):** AWS Lambda Container Image — 10 GB memory, 15 min timeout, ARM64  
**AWS Option B (13B–70B models):** Amazon SageMaker Real-Time Endpoint — `ml.g5.12xlarge` (4× A10G) or `ml.g5.48xlarge` (8× A10G)  
**AWS Option C (13B models, cost-optimized):** SageMaker Serverless Inference — pay-per-invocation  
**Model Serving Runtime:** vLLM (OpenAI-compatible API at `/v1`) or HuggingFace TGI  
**IAM Role:** `atlas-llm-role` — no DB access; only CloudWatch logs, ECR pull, S3 model artifacts

| File | Connection Point | Notes |
|---|---|---|
| `core/llm_factory.py` | Central connector — `get_llm()` / `get_llm(fast=True)` | Sets `OPENAI_BASE_URL` to SageMaker/Lambda endpoint URL; `LLM_MODEL` to model identifier |
| `agents/nodes/synthesizer.py` | Calls `get_llm(fast=False)` | Primary synthesis — full model (70B if budget allows, else 8B) |
| `agents/nodes/compressor.py` | Calls `get_llm(fast=True)` | CLaRa compression — fast model (7B) |
| `agents/supervisor.py` | Calls `get_llm(fast=True)` | Query classification — fast model |
| `agents/planner.py` | Calls `get_llm(fast=True)` | Sub-question planning — fast model |
| `agents/critic.py` | Calls `get_llm(fast=True)` | Quality critique — fast model |
| `rag/retrieval/hoprag.py` | Calls `get_llm(fast=True)` | Bridge question generation — fast model |
| `rag/retrieval/sgrag.py` | Calls `get_llm(fast=True)` | StepChain decomposition — fast model |

**Recommended Model Combinations:**

| Budget | Primary (`LLM_MODEL`) | Fast (`LLM_FAST_MODEL`) | AWS Service |
|---|---|---|---|
| Low ($) | `meta-llama/Llama-3.1-8B-Instruct` | same | Lambda Container |
| Medium ($$) | `Qwen/Qwen2.5-14B-Instruct` | `Qwen/Qwen2.5-7B-Instruct` | SageMaker Serverless |
| High ($$$) | `meta-llama/Llama-3.1-70B-Instruct` | `deepseek-ai/DeepSeek-R1-Distill-Qwen-7B` | SageMaker Real-Time (ml.g5.48xlarge) |
| Enterprise | `Qwen/Qwen2.5-72B-Instruct` | `Qwen/Qwen2.5-7B-Instruct` | SageMaker + Auto-Scaling (1–10) |

**Environment variable wiring (from Secrets Manager):**
```
OPENAI_API_KEY=atlas-vllm-key-any-string   # vLLM accepts any non-empty key
OPENAI_BASE_URL=https://<endpoint>.sagemaker.amazonaws.com/v1
LLM_MODEL=meta-llama/Llama-3.1-70B-Instruct
LLM_FAST_MODEL=Qwen/Qwen2.5-7B-Instruct
```

**Security:**
- SageMaker VPC config: private subnets only, no public access
- Lambda Function URL with `AWS_IAM` auth type (not NONE)
- Model artifacts in S3 with KMS-SSE, versioned, Object Lock
- VPC Endpoint for SageMaker Runtime (`com.amazonaws.region.sagemaker.runtime`)

---

### MS-04: Retrieval Service (Hybrid Search Coordinator)

**AWS:** ECS Fargate — `rag-retrieval` task definition; 4 vCPU, 16 GB memory (cross-encoder model loaded in memory); Private App Subnet  
**IAM Role:** `atlas-retrieval-role` — read access to Qdrant EFS, OpenSearch, Neptune/Neo4j; no write access to production indexes  
**Called by:** MS-02 Orchestrator via internal HTTP (VPC-only)

| File | Purpose |
|---|---|
| `rag/retrieval/router.py` | `RetrievalRouter` — dispatches query to correct strategy; runs CLaRa memory retriever in parallel via `asyncio.gather` |
| `rag/retrieval/dense.py` | `dense_search()` — Qdrant HNSW cosine similarity; `source_branch="dense"` |
| `rag/retrieval/sparse.py` | `sparse_search()` — BM25 via OpenSearch or SPLADE via Qdrant (env-switchable) |
| `rag/retrieval/hoprag.py` | `hoprag_search()` — 2-hop dense + LLM bridge question generation |
| `rag/retrieval/sgrag.py` | `sgrag_search()` — StepChain: LLM decompose → parallel dense per sub-question |
| `rag/retrieval/selfquery.py` | `selfquery_search()` — pure Qdrant vector search, zero LLM calls (latency-sensitive path) |
| `rag/retrieval/clara_memory.py` | `clara_memory_search()` — dense search on `clara_memory_index` Qdrant collection; always top_k=2 |
| `rag/retrieval/graph.py` | `GraphRetriever` — Neo4j Cypher multi-hop traversal, max_hops=2 |
| `rag/retrieval/metadata.py` | Metadata filter construction — DepartmentType, SourceType, date range filters for Qdrant payloads |
| `rag/fusion/rrf.py` | `reciprocal_rank_fusion()` — k=60, rank-position based, no score normalisation |
| `rag/fusion/dbsf.py` | `distribution_based_score_fusion()` — z-score normalise per branch then sum |
| `rag/fusion/weighted.py` | Weighted linear combination fusion (experimental) |
| `rag/reranking/cross_encoder.py` | `rerank()` — BAAI/bge-reranker-large; caps at 200 candidates; runs in executor (non-blocking) |
| `rag/reranking/colbert.py` | ColBERT late-interaction reranker (alternative to cross-encoder) |
| `rag/embedding/models.py` | `EmbeddingModel` (BGE-Large-EN-v1.5, 1024-dim) + `SparseEmbeddingModel` (SPLADE naver/splade-v3) |
| `rag/compression/clara.py` | `ClaraCompressor.compress()` + `encode_memory()` — shared with MS-05 |

**Model storage:** BGE embedding models + BGE reranker loaded from S3 on container start (cached in EFS mount)  
**Scaling:** ECS Service Auto Scaling on CPU utilization — min 2 / max 15 tasks; cross-encoder is CPU-bound

---

### MS-05: Ingestion Pipeline (Document Processing)

**AWS:** AWS Step Functions (state machine) → Lambda Functions per phase  
**Trigger:** S3 Event Notification (`s3:ObjectCreated:*` on `storage-raw` bucket) → EventBridge → Step Functions  
**Alternatively:** API-triggered via `apps/api/routers/ingest.py` → SNS/SQS → Step Functions  
**IAM Role:** `atlas-ingestion-role` — read S3 (raw), write S3 (processed), write to Qdrant/OpenSearch/Neptune/DynamoDB; KMS decrypt

**Step Functions Workflow:**

```
START
  │
  ├─ [Lambda] load_documents         → loaders.py
  │     └─ Reads from S3 storage-raw bucket
  │
  ├─ [Lambda] normalize_documents    → normalizers.py
  │     └─ Unicode NFC, markdown strip, whitespace collapse
  │
  ├─ [Lambda] chunk_documents        → chunkers.py
  │     └─ 4 strategies: FixedChunker, RecursiveChunker, SemanticChunker, AgenticChunker
  │
  ├─ [Lambda] deduplicate_chunks     → deduplication.py
  │     └─ SHA-256 exact dedup + MinHash LSH near-dup (threshold=0.85)
  │
  ├─ [Lambda] embed_chunks           → embedding/models.py
  │     └─ BGE-Large-EN-v1.5 dense + SPLADE sparse embeddings
  │
  ├─ [Map State - Parallel Indexing]
  │     ├─ [Lambda] index_qdrant     → indexing/qdrant_indexer.py
  │     ├─ [Lambda] index_opensearch → indexing/opensearch_indexer.py
  │     ├─ [Lambda] index_neo4j      → indexing/neo4j_indexer.py + ingestion/graph_loader.py
  │     └─ [Lambda] index_chroma     → indexing/chroma_indexer.py
  │
  └─ [Lambda] encode_clara_memory   → compression/clara.py (encode_memory())
        └─ Encodes alternate chunks into clara_memory_index Qdrant collection
END
```

| File | Step Functions State |
|---|---|
| `rag/ingestion/pipeline.py` | Master orchestrator (local), replaced by Step Functions on AWS |
| `rag/ingestion/loaders.py` | `load_documents` Lambda function |
| `rag/ingestion/normalizers.py` | `normalize_documents` Lambda function |
| `rag/ingestion/chunkers.py` | `chunk_documents` Lambda function |
| `rag/ingestion/deduplication.py` | `deduplicate_chunks` Lambda function |
| `rag/ingestion/graph_loader.py` | `index_neo4j` Lambda — loads `nodes.json` + `edges.json` from S3 |
| `rag/embedding/models.py` | Shared layer — Lambda Layer or container image |
| `rag/indexing/qdrant_indexer.py` | `index_qdrant` Lambda — HNSW, m=16, ef_construct=100 |
| `rag/indexing/opensearch_indexer.py` | `index_opensearch` Lambda — BM25 inverted index |
| `rag/indexing/neo4j_indexer.py` | `index_neo4j` Lambda — MERGE entities + edges, Cypher injection safety |
| `rag/indexing/chroma_indexer.py` | `index_chroma` Lambda — experimentation store |
| `rag/compression/clara.py` | `encode_clara_memory` Lambda — pre-encodes chunks → `clara_memory_index` |

**S3 Bucket Structure:**
```
atlas-storage-raw/           ← Raw PDFs, markdown, JSON (KMS-SSE, versioned, Object Lock)
atlas-storage-processed/     ← Normalized text + chunk metadata (KMS-SSE)
atlas-storage-models/        ← BGE embeddings, reranker weights (KMS-SSE)
atlas-storage-datasets/      ← datasets/ directory contents
  └── docs/
  └── incidents/
  └── tickets/
  └── graph/         ← nodes.json, edges.json
  └── evals/golden/  ← golden_questions.jsonl
atlas-storage-logs/          ← CloudTrail, ALB access logs (Object Lock, immutable)
```

---

### MS-06: Guardrails Service (Safety Enforcement)

**AWS:** AWS Lambda (dedicated function per guardrail type) — synchronous, invoked by MS-01 (input) and MS-02 (output)  
**IAM Role:** `atlas-guardrails-role` — CloudWatch logs only; zero DB access  
**Design principle:** Guardrails are stateless, isolated, fail-open (never block on Lambda cold start)

#### Input Guardrail Lambda Functions

| File | Lambda Function Name | Trigger | Action |
|---|---|---|---|
| `guardrails/input/pii.py` | `atlas-guardrail-pii` | Pre-pipeline (MS-01 router) | Detect + redact PII using Presidio + regex; replaces with `[ENTITY_TYPE]` |
| `guardrails/input/jailbreak.py` | `atlas-guardrail-jailbreak` | Pre-pipeline (MS-01 router) | 9 jailbreak patterns + 3 prompt injection patterns; hard-blocks if matched |
| `guardrails/input/injection.py` | `atlas-guardrail-injection` | Pre-pipeline (MS-01 router) | Additional ChatML + Llama injection vector detection |

#### Output Guardrail Lambda Functions

| File | Lambda Function Name | Trigger | Action |
|---|---|---|---|
| `agents/nodes/guardrails.py` | Called in-process by MS-02 | Post-synthesis (Critic → Guardrails node) | Orchestrates output checks |
| `guardrails/output/hallucination.py` | `atlas-guardrail-hallucination` | Post-synthesis | LLM entailment check (gpt-4o-mini or fast open-source) + keyword overlap fallback (threshold=0.30) |
| `guardrails/output/toxicity.py` | `atlas-guardrail-toxicity` | Post-synthesis | Detoxify classifier; blocks if any toxicity score > 0.5 |
| `guardrails/output/schema.py` | `atlas-guardrail-schema` | Post-synthesis | Validates answer non-empty, citations list present, confidence is float |
| `agents/nodes/safe_fallback.py` | Inline in MS-02 | Guardrail fail path | Returns safe refusal message, logs reason to CloudWatch |

**AWS Bedrock Guardrails** (Optional enterprise add-on):
- Amazon Bedrock Guardrails can supplement `pii.py` and `hallucination.py` for additional compliance coverage
- Configured separately in AWS Console; invoked before `LLM_INFERENCE` step

---

### MS-07: Cache & Memory Service (ElastiCache Redis)

**AWS:** Amazon ElastiCache for Redis 7.x — Cluster Mode Enabled, Multi-AZ, 3 shards × 2 replicas  
**Encryption:** TLS in-transit + at-rest (AES-256); Redis AUTH token stored in Secrets Manager  
**VPC:** Private Data Subnet — no public endpoint  
**IAM Role:** N/A (Redis AUTH token-based); accessed by MS-02 and MS-01 only

| File | Redis Keys / Data Structures | Description |
|---|---|---|
| `cache/service.py` | `atlas:cache:exact:{sha256}` → JSON string | Exact cache: SHA-256(normalized_query), TTL=1h |
| `cache/service.py` | `atlas:cache:semantic:{uuid}` → JSON (vector + answer) | Semantic cache: cosine ≥ 0.92, TTL=4h; rebuilt from Redis on startup |
| `cache/service.py` | `atlas:cache:session:{session_id}` → JSON | Session store: TTL=4h |
| `memory/short_term.py` | `atlas:conv:{session_id}` → Redis list (50 turns, TTL=1h) | Conversation buffer for multi-turn context |
| `memory/short_term.py` | `atlas:session:{session_id}` → Redis hash | Session metadata |
| `memory/long_term.py` | `atlas:ltm:facts` → Redis hash | Long-term memory facts (max 1000) |
| `memory/long_term.py` | `atlas:ltm:scores` → Redis sorted set | Score-based decay (half-life 7 days); reinforced on access |
| `agents/nodes/cache_check.py` | Reads `atlas:cache:exact:*` + `atlas:cache:semantic:*` | First pipeline node — short-circuits if cache hit |

**Cluster configuration:**
```yaml
ClusterMode: enabled
NumShards: 3
NumReplicasPerShard: 2
NodeType: cache.r7g.large   # ARM Graviton, 13.07 GB RAM
AutomaticFailover: true
TransitEncryptionEnabled: true
AtRestEncryptionEnabled: true
AuthToken: <from Secrets Manager>
```

---

### MS-08: Vector Store (Qdrant)

**AWS:** ECS Fargate (stateful) with Amazon EFS mount for persistent storage  
**Alternative:** Amazon OpenSearch Serverless (vector search) for fully managed option  
**VPC:** Private Data Subnet  
**IAM Role:** `atlas-qdrant-role` — EFS mount, ECS task execution

| File | Collection | Interaction Type |
|---|---|---|
| `rag/indexing/qdrant_indexer.py` | `atlas_docs` | Write — HNSW indexing, m=16, ef_construct=100, indexing_threshold=10000 |
| `rag/indexing/qdrant_indexer.py` | `clara_memory_index` | Write — CLaRa compressed chunk embeddings |
| `rag/retrieval/dense.py` | `atlas_docs` | Read — cosine similarity search with payload filters |
| `rag/retrieval/clara_memory.py` | `clara_memory_index` | Read — always top_k=2, parallel with primary retriever |
| `rag/retrieval/selfquery.py` | `atlas_docs` | Read — pure vector, no LLM, latency-sensitive path |

**Qdrant Collections Schema:**
```python
# atlas_docs collection
VectorParams(size=1024, distance=Distance.COSINE)          # dense: BGE-Large
SparseVectorParams(index=SparseIndexParams(on_disk=False))  # sparse: SPLADE

# clara_memory_index collection  
VectorParams(size=1024, distance=Distance.COSINE)           # dense only
```

**EFS Configuration:**
```yaml
PerformanceMode: generalPurpose
ThroughputMode: elastic
Encryption: true
KmsKeyId: <KMS key ARN>
```

---

### MS-09: Knowledge Graph (Neo4j / Amazon Neptune)

**AWS Option A:** Neo4j Enterprise on ECS (self-managed, full Cypher support)  
**AWS Option B:** Amazon Neptune (managed, Gremlin/openCypher, no Cypher extensions)  
**Recommendation:** Neo4j on ECS with EFS for v1; migrate to Neptune at scale for managed operations  
**VPC:** Private Data Subnet

| File | Interaction | Description |
|---|---|---|
| `rag/ingestion/graph_loader.py` | Write | Loads `datasets/graph/nodes.json` + `edges.json` → Entity/Edge Pydantic models |
| `rag/indexing/neo4j_indexer.py` | Write | MERGE entities + edges; label allowlist prevents Cypher injection |
| `rag/retrieval/graph.py` | Read | `GraphRetriever` — Cypher multi-hop traversal, max_hops=2; parameterized queries only |
| `agents/nodes/graph_agent.py` | Read | Entity extraction from query → Cypher traversal → returns graph context to retriever |

**Entity types stored:** `Person`, `Team`, `Service`, `Incident`  
**Relation types stored:** `OWNS`, `DEPENDS_ON`, `REPORTED_BY`, `RESOLVES`, `ESCALATED_TO`

---

### MS-10: Lexical Search (Amazon OpenSearch)

**AWS:** Amazon OpenSearch Service — 2 data nodes (r6g.large.search), dedicated master, Multi-AZ  
**Encryption:** Node-to-node + at-rest (KMS), HTTPS only  
**Fine-grained access control:** Internal users + IAM-based auth  
**VPC:** Private Data Subnet

| File | Interaction | Description |
|---|---|---|
| `rag/indexing/opensearch_indexer.py` | Write | BM25 inverted index; `atlas_docs` index with keyword + text mapping |
| `rag/retrieval/sparse.py` | Read | `sparse_search()` — BM25 via OpenSearch (or SPLADE via Qdrant if `SPARSE_BACKEND=qdrant`) |

**Index mapping:**
```json
{
  "mappings": {
    "properties": {
      "text": {"type": "text", "analyzer": "english"},
      "metadata": {"type": "object"},
      "chunk_id": {"type": "keyword"},
      "dense_embedding": {"type": "knn_vector", "dimension": 1024}
    }
  }
}
```

---

### MS-11: Document Storage (Amazon S3)

**AWS:** Amazon S3 — 5 buckets, all KMS-encrypted, versioned  
**Access:** VPC Endpoint only (`com.amazonaws.region.s3`) — no internet routing  
**IAM:** Bucket policies restrict access per role; no public ACLs

| Bucket | Contents | Atlas Forge Source |
|---|---|---|
| `atlas-storage-raw` | Original PDFs, markdown, JSON docs | `datasets/docs/`, `datasets/incidents/`, `datasets/tickets/` |
| `atlas-storage-processed` | Normalized chunks + metadata | Output of MS-05 ingestion pipeline |
| `atlas-storage-models` | BGE embeddings, reranker weights | Loaded by `rag/embedding/models.py`, `rag/reranking/cross_encoder.py` |
| `atlas-storage-datasets` | Golden eval set, graph nodes/edges | `datasets/evals/golden/golden_questions.jsonl`, `datasets/graph/nodes.json`, `datasets/graph/edges.json` |
| `atlas-storage-logs` | CloudTrail, ALB access logs | Immutable (Object Lock), compliance archive |

---

### MS-12: Metadata Store (Amazon DynamoDB)

**AWS:** DynamoDB — On-demand billing mode, Global Tables (multi-region for enterprise tier)  
**Encryption:** AWS-owned KMS key → upgrade to customer-managed KMS for HIPAA  
**VPC:** VPC Endpoint (`com.amazonaws.region.dynamodb`)

| Table | Partition Key | Contents | Atlas Forge Usage |
|---|---|---|---|
| `atlas-user-sessions` | `session_id` | Session metadata, preferences | `memory/short_term.py` SessionStore |
| `atlas-feedback` | `trace_id` | Thumbs up/down, comments | `apps/api/routers/feedback.py` |
| `atlas-semantic-cache-meta` | `cache_key` | Cache TTL metadata | `cache/service.py` semantic store |
| `atlas-ingestion-jobs` | `job_id` | Ingestion pipeline status | `apps/api/routers/ingest.py` |

---

### MS-13: Observability Stack

**AWS:** Amazon CloudWatch + AWS X-Ray + Amazon Managed Grafana + Amazon Managed Service for Prometheus  
**Log retention:** CloudWatch Log Groups — 90 days for application logs, 7 years for audit/security logs  
**Tracing:** X-Ray traces for all ECS tasks + Lambda functions; Langfuse for LLM-specific traces

| File | AWS Target | Emits |
|---|---|---|
| `observability/langfuse_client.py` | Langfuse (self-hosted on ECS or Langfuse Cloud) | Per-request spans, scores, feedback; `TraceContext` manager |
| `observability/metrics.py` | Amazon Managed Prometheus → Grafana | `query_latency_seconds`, `cache_hit_total`, `guardrail_block_total`, `token_usage_total`, `active_queries_gauge` |
| `observability/tracing.py` | AWS X-Ray via OTLP exporter | OpenTelemetry spans for each LangGraph node |

**CloudWatch Alarms (must-have):**
```yaml
- AlarmName: HighQueryLatency
  Metric: query_latency_seconds (p99 > 5s)
  Action: SNS → PagerDuty

- AlarmName: GuardrailBlockSpike
  Metric: guardrail_block_total (> 50/min)
  Action: SNS → Security team Slack

- AlarmName: LLMEndpointErrors
  Metric: Lambda/SageMaker 5xx errors (> 5%)
  Action: SNS → On-call

- AlarmName: CacheRedisEvictions
  Metric: ElastiCache Evictions > 1000/min
  Action: SNS → Platform team
```

---

### MS-14: Evaluation Pipeline

**AWS:** Step Functions (scheduled weekly) → Lambda  
**Trigger:** EventBridge rule (cron) or `GET /api/v1/eval` endpoint  
**IAM Role:** `atlas-eval-role` — read-only S3 (golden set), read Qdrant/OpenSearch; no production write access

| File | Purpose |
|---|---|
| `evals/ragas_suite.py` | Ragas metrics: faithfulness, answer_relevancy, context_precision, context_recall |
| `evals/deepeval_suite.py` | DeepEval: HallucinationMetric, ContextualRelevancyMetric, AnswerCorrectnessMetric |
| `evals/metrics/retrieval.py` | Custom metrics: Recall@k, Precision@k, MRR, nDCG@k |
| `evals/metrics/generation.py` | Generation quality metrics |
| `evals/datasets/generate_golden_set.py` | Golden set generator — reads from `datasets/evals/golden/golden_questions.jsonl` |

**CI gate:** GitHub Actions calls `/api/v1/eval` post-deploy; blocks merge if `faithfulness < 0.85` or `context_recall < 0.80`

---

### MS-15: Frontend (Static SPA)

**AWS:** Amazon CloudFront → Amazon S3 (static website bucket)  
**Build:** GitHub Actions `npm run build` → upload to S3 → CloudFront cache invalidation  
**IAM:** S3 bucket policy allows only CloudFront OAC (Origin Access Control)

| File/Directory | Description |
|---|---|
| `frontend/src/components/chat/` | `ChatPage.tsx`, `MessageList.tsx`, `Composer.tsx`, `SourceCards.tsx`, `ChatHeader.tsx` |
| `frontend/src/components/sidebar/` | `Sidebar.tsx` — conversation history, new chat button |
| `frontend/src/components/insights/` | `InsightsPanel.tsx` — query type, routing, confidence, retrieval stats |
| `frontend/src/components/shared/` | `SourceDrawer.tsx`, `ErrorState.tsx`, `EmptyState.tsx`, `SkeletonLoader.tsx`, `Badge.tsx` |
| `frontend/src/store/conversations.ts` | Zustand store + localStorage persistence; `createConversation`, `addMessage`, `updateInsights` |
| `frontend/src/store/ui.ts` | Sidebar open/close, drawer state |
| `frontend/src/lib/api.ts` | `api.sendMessage()`, `api.submitFeedback()`, `api.health()` — all calls to `/api/v1/*` |
| `frontend/src/lib/queryClient.ts` | TanStack Query client config |
| `frontend/src/types/chat.ts` | All TypeScript types + mapping helpers: `backendCitationToSourceCard`, `deriveQueryAnalysis` |

**CloudFront configuration:**
- HTTPS only, HTTP → HTTPS redirect
- Custom cache behaviors: `/api/*` → no cache, `/assets/*` → 1 year cache
- WAF WebACL attached (shared with ALB)

---

## 4. Security Orchestration — Zero-Trust Enterprise Posture

Security is enforced at every layer with no single point of trust. The system assumes breach and verifies everything.

### 4.1 Network Security Architecture

```
Internet
    │
    ▼
AWS Shield Advanced (DDoS — always-on, volumetric + protocol layer)
    │
    ▼
CloudFront (TLS 1.3 termination; certificate in ACM us-east-1)
    │
    ▼
AWS WAF v2 (WebACL on ALB)
    ├─ AWS-AWSManagedRulesCommonRuleSet (OWASP Core)
    ├─ AWS-AWSManagedRulesKnownBadInputsRuleSet
    ├─ AWS-AWSManagedRulesAmazonIpReputationList
    ├─ Custom Rule: Rate limit /api/v1/query → 100 req/IP/5min
    ├─ Custom Rule: Block requests with Content-Length > 1MB
    └─ Custom Rule: Geo-blocking (if applicable)
    │
    ▼
Application Load Balancer (HTTPS:443 only; security group: allow 443 from WAF only)
    │
    ▼
VPC (10.0.0.0/16)
    ├─ Public Subnets (10.0.1.0/24, 10.0.2.0/24) — ALB ONLY
    ├─ Private App Subnets (10.0.11.0/24, 10.0.12.0/24) — ECS Fargate tasks
    └─ Private Data Subnets (10.0.21.0/24, 10.0.22.0/24) — RDS, Redis, OpenSearch, Qdrant

NAT Gateway (private → internet outbound for model downloads during init)
VPC Endpoints (private traffic only):
    com.amazonaws.region.s3                  (Gateway endpoint)
    com.amazonaws.region.dynamodb            (Gateway endpoint)
    com.amazonaws.region.ecr.api             (Interface endpoint)
    com.amazonaws.region.ecr.dkr             (Interface endpoint)
    com.amazonaws.region.secretsmanager      (Interface endpoint)
    com.amazonaws.region.kms                 (Interface endpoint)
    com.amazonaws.region.logs                (Interface endpoint)
    com.amazonaws.region.sagemaker.runtime   (Interface endpoint)
    com.amazonaws.region.execute-api         (Interface endpoint)
```

**Security Group Rules (principle of least privilege):**

| Service | Inbound | Outbound |
|---|---|---|
| ALB | TCP 443 from 0.0.0.0/0 (WAF fronted) | TCP 8080 to ECS API SG |
| ECS API | TCP 8080 from ALB SG | TCP 443 to Orchestrator SG; TCP 443 to Secrets Manager VPC EP |
| ECS Orchestrator | TCP 8080 from API SG | TCP 6379 to Redis SG; TCP 6333 to Qdrant SG; TCP 443 to Lambda; TCP 443 to SageMaker VPC EP |
| ECS Retrieval | TCP 8081 from Orchestrator SG | TCP 6333 to Qdrant SG; TCP 9200 to OpenSearch SG; TCP 7687 to Neo4j SG |
| ElastiCache Redis | TCP 6379 from Orchestrator SG + API SG | None |
| Qdrant ECS | TCP 6333 from Orchestrator SG + Retrieval SG + Ingestion SG | TCP 2049 to EFS SG |
| OpenSearch | TCP 9200 from Retrieval SG + Ingestion SG | None |
| Neo4j ECS | TCP 7687 from Retrieval SG + Ingestion SG + Orchestrator SG | None |
| RDS PostgreSQL | TCP 5432 from Langfuse SG | None |

---

### 4.2 Identity & Access Management (IAM)

**Core principle:** One IAM role per microservice. Roles use condition keys (`aws:SourceVpc`, `aws:VpcSourceIp`) to prevent lateral movement.

```yaml
# Example: atlas-orchestrator-role (MS-02)
Trust policy: ecs-tasks.amazonaws.com
Permissions:
  - secretsmanager:GetSecretValue
      Resource: arn:aws:secretsmanager:*:*:secret:atlas/*
  - lambda:InvokeFunction
      Resource: arn:aws:lambda:*:*:function:atlas-guardrail-*
                arn:aws:lambda:*:*:function:atlas-llm-*
  - elasticache:Connect (via Redis AUTH token, not IAM)
  - cloudwatch:PutMetricData
  - xray:PutTraceSegments
  - xray:PutTelemetryRecords

# Example: atlas-ingestion-role (MS-05)
Trust policy: lambda.amazonaws.com
Permissions:
  - s3:GetObject
      Resource: arn:aws:s3:::atlas-storage-raw/*
  - s3:PutObject
      Resource: arn:aws:s3:::atlas-storage-processed/*
  - kms:Decrypt
      Resource: <KMS key ARN>
      Condition: StringEquals kms:ViaService: s3.region.amazonaws.com
  - dynamodb:PutItem, UpdateItem
      Resource: arn:aws:dynamodb:*:*:table/atlas-ingestion-jobs
```

**Service-to-service authentication:**
- ECS → Lambda: IAM invocation (no bearer tokens)
- ECS → ElastiCache: Redis AUTH token from Secrets Manager (auto-rotated every 30 days)
- ECS → OpenSearch: Fine-grained access control (IAM + internal user)
- ECS → SageMaker: SageMaker Runtime `InvokeEndpoint` via IAM role

---

### 4.3 Data Encryption Strategy

| Data State | Mechanism | Key Management |
|---|---|---|
| S3 at rest | SSE-KMS (Customer-managed key) | AWS KMS, 90-day auto-rotation |
| DynamoDB at rest | SSE-KMS | AWS KMS, 90-day auto-rotation |
| RDS at rest | AES-256 (KMS) | AWS KMS |
| ElastiCache at rest | AES-256 | ElastiCache managed |
| OpenSearch at rest | KMS | AWS KMS |
| EFS (Qdrant volumes) | AES-256 (KMS) | AWS KMS |
| All in-transit | TLS 1.3 | ACM certificates |
| Redis in-transit | TLS 1.3 + AUTH | Secrets Manager |
| LLM prompts | Never persisted | Ephemeral Lambda/ECS memory only |
| PII in queries | Redacted before storage | `guardrails/input/pii.py` — `redact_pii()` |

**KMS Key Hierarchy:**
```
aws/s3 (AWS managed)  →  atlas-data-key (Customer managed, all storage)
aws/ebs               →  atlas-compute-key (ECS volumes, EFS)
aws/secretsmanager    →  atlas-secrets-key (Secrets Manager)
```

---

### 4.4 Application-Layer Security Orchestration

The security pipeline runs as a sequential gate — any failure at any layer blocks the request:

```
Incoming Request
      │
      ▼
[Gate 1: WAF] ────── Block: rate limit, OWASP, geo-block
      │ Pass
      ▼
[Gate 2: PII Detection] ── guardrails/input/pii.py ── Redact PII → [ENTITY_TYPE], log detection event
      │ Sanitized query
      ▼
[Gate 3: Jailbreak Detection] ── guardrails/input/jailbreak.py ── Block if 9 jailbreak patterns matched
      │ Clean query
      ▼
[Gate 4: Injection Detection] ── guardrails/input/injection.py ── Block ChatML/Llama injection vectors
      │ Verified query
      ▼
[LangGraph Pipeline]
      │
      ▼ (post-synthesis)
[Gate 5: Schema Validation] ── guardrails/output/schema.py ── Block malformed response structure
      │
      ▼
[Gate 6: Hallucination Check] ── guardrails/output/hallucination.py ── LLM entailment + keyword overlap
      │
      ▼
[Gate 7: Toxicity Check] ── guardrails/output/toxicity.py ── Detoxify classifier
      │ All pass
      ▼
[Response Delivered] ── agents/nodes/responder.py
```

**Event logging for every security gate:**
```python
# Every block event goes to CloudWatch + Security Hub finding
{
  "event_type": "security.guardrail.block",
  "gate": "pii_detection",
  "session_id": "<redacted>",
  "findings_count": 3,
  "trace_id": "<X-Ray trace>",
  "timestamp": "2026-06-17T12:00:00Z"
}
```

---

### 4.5 Compliance & Audit Controls

| Control | Implementation |
|---|---|
| **CloudTrail** | Enabled all regions; log file validation ON; deliver to `atlas-storage-logs` (S3 Object Lock) |
| **AWS Config** | All resources tracked; Conformance Packs: AWS-SecurityBestPractices, HIPAA (if applicable) |
| **AWS GuardDuty** | Enabled: VPC Flow Logs, DNS logs, CloudTrail events; alert on S3 anomalies + credential exfiltration |
| **Amazon Macie** | Daily S3 scans for PII in `atlas-storage-raw` + `atlas-storage-processed` |
| **AWS Security Hub** | Aggregates findings from GuardDuty, Macie, Config, Inspector; CRITICAL findings → PagerDuty |
| **VPC Flow Logs** | Published to CloudWatch; 90-day retention; Athena table for forensic queries |
| **Lambda Permissions Boundary** | All Lambda roles bounded by `atlas-lambda-boundary` — prevents privilege escalation |
| **ECR Image Scanning** | Scan on push; block deploys if CRITICAL CVEs found |
| **Secrets Manager Rotation** | Redis AUTH: 30 days; DB passwords: 14 days; API keys: manual rotation with alerting |

---

### 4.6 PII Data Handling — End-to-End Protocol

```
User Input (may contain PII)
        │
        ▼
guardrails/input/pii.py → detect_pii() [Presidio + regex]
        │
        ├─ PII found → redact_pii() → [NAME], [EMAIL], [SSN], [CREDIT_CARD], [IP_ADDRESS]
        │              Log event: session_id (anonymized) + entity_type count
        │              NEVER log actual PII values
        │
        ▼
Redacted query flows through entire pipeline
        │
        ▼
All cache keys: SHA-256(redacted_query) — PII never enters cache
All observability traces: session_id only, no user content in traces
S3 stored chunks: pre-redacted during ingestion (rag/ingestion/normalizers.py)
DynamoDB feedback: session_id + score only; comment field → PII-scan before store
```

---

## 5. Service Connections & Orchestration Map

### 5.1 Query Path (Happy Path — Cache Miss)

```
User Browser
    │  HTTPS POST /api/v1/query
    ▼
CloudFront → WAF → ALB
    │
    ▼
MS-01: FastAPI (apps/api/routers/query.py)
    ├─ [sync] MS-06 Lambda: atlas-guardrail-pii (redact)
    ├─ [sync] MS-06 Lambda: atlas-guardrail-jailbreak (block check)
    ├─ [sync] MS-06 Lambda: atlas-guardrail-injection (block check)
    │
    ▼  graph.ainvoke(state)
MS-02: LangGraph Orchestrator
    │
    ├─[Node: cache_check] → MS-07 Redis (atlas:cache:exact:*, atlas:cache:semantic:*)
    │       │ cache MISS
    │       ▼
    ├─[Node: supervisor] → MS-03 LLM (fast=True) — 7-class query classification
    │       │ query_type classified
    │       ▼
    ├─[Conditional routing]
    │   ├─ simple / policy_sensitive / graph_heavy → [Node: retriever]
    │   ├─ multi_hop / global_analytic →  [Node: planner] → [Node: retriever]
    │   ├─ graph_heavy → [Node: graph_agent] → MS-09 Neo4j → [Node: retriever]
    │   └─ tool_required → [Node: tool_agent] → [Node: synthesizer]
    │
    ├─[Node: retriever] → MS-04 Retrieval Service
    │       ├─ dense_search() → MS-08 Qdrant (atlas_docs)
    │       ├─ sparse_search() → MS-10 OpenSearch
    │       ├─ clara_memory_search() → MS-08 Qdrant (clara_memory_index) [parallel]
    │       ├─ RRF/DBSF fusion (rag/fusion/)
    │       └─ cross_encoder rerank (rag/reranking/)
    │       
    ├─[Node: compress] → MS-03 LLM (fast=True) — CLaRa: context ~75% reduction
    │
    ├─[Node: synthesizer] → MS-03 LLM (fast=False) — generate answer + citations
    │
    ├─[Node: critic] → MS-03 LLM (fast=True) — quality check
    │       │ confidence LOW → retry back to [Node: retriever] (max 3)
    │       │ confidence OK
    │       ▼
    ├─[Node: guardrails]
    │   ├─ MS-06 Lambda: atlas-guardrail-hallucination
    │   ├─ MS-06 Lambda: atlas-guardrail-toxicity
    │   └─ MS-06 Lambda: atlas-guardrail-schema
    │       │ FAIL → [Node: safe_fallback] → END
    │       │ PASS
    │       ▼
    ├─[Node: responder] — assemble final response (agents/nodes/responder.py)
    │
    ├─[Node: cache_store] → MS-07 Redis (write exact + semantic cache)
    │
    └─[Node: memory] → MS-07 Redis
            ├─ short_term.py — update atlas:conv:{session_id}
            └─ long_term.py — update atlas:ltm:facts + atlas:ltm:scores

    │  JSON response (answer + citations + confidence + query_type + retrieval_stats)
    ▼
MS-13 Observability (async, non-blocking)
    ├─ observability/langfuse_client.py → Langfuse (per-request trace)
    ├─ observability/metrics.py → Prometheus (latency, cache hit/miss, tokens)
    └─ observability/tracing.py → X-Ray (OTLP spans per node)
```

### 5.2 Cache Hit Path (45 ms P50)

```
MS-02: LangGraph
    │
    ├─[Node: cache_check] → MS-07 Redis
    │       │ SHA-256(query) → EXACT HIT (TTL < 1h)
    │       │   OR embed(query) → cosine ≥ 0.92 → SEMANTIC HIT (TTL < 4h)
    │       ▼
    ├─[Node: responder] — serve cached response
    ├─[Node: cache_store] — no-op (cache_hit=True)
    └─[Node: memory] — still updates conversation buffer
```

### 5.3 Ingestion Path (Async, Step Functions)

```
S3 Event (new document uploaded to atlas-storage-raw)
    │
    ▼
EventBridge Rule → Step Functions: atlas-ingestion-workflow
    │
    ├─ Lambda: load_documents      (rag/ingestion/loaders.py)      → read from S3
    ├─ Lambda: normalize_documents  (rag/ingestion/normalizers.py) → NFC, strip, collapse
    ├─ Lambda: chunk_documents      (rag/ingestion/chunkers.py)    → 4 strategies
    ├─ Lambda: deduplicate_chunks   (rag/ingestion/deduplication.py) → SHA-256 + MinHash LSH
    ├─ Lambda: embed_chunks         (rag/embedding/models.py)      → BGE + SPLADE vectors
    ├─ [Parallel Map State]
    │   ├─ Lambda: index_qdrant     → MS-08 Qdrant (atlas_docs)
    │   ├─ Lambda: index_opensearch → MS-10 OpenSearch
    │   ├─ Lambda: index_neo4j      → MS-09 Neo4j (entities + relations)
    │   └─ Lambda: index_chroma     → Chroma (experimentation)
    └─ Lambda: encode_clara_memory  (rag/compression/clara.py) → MS-08 Qdrant (clara_memory_index)
```

### 5.4 Service Dependency Graph

```
                    ┌──────────────────────────┐
                    │   Security Plane         │
                    │ WAF • KMS • GuardDuty    │
                    │ Macie • CloudTrail • IAM │
                    └────────────┬─────────────┘
                                 │ (wraps all services)
                                 ▼
MS-01 (API) ──────────────► MS-02 (Orchestrator)
     │                           │
     │ Input gates               ├──► MS-03 (LLM Inference)
     ▼                           │         ↑ (called at 6 nodes)
MS-06 (Guardrails) ◄────────────┤
     │ Output gates              ├──► MS-04 (Retrieval)
     └─ (feedback loop)         │         │
                                 │         ├──► MS-08 (Qdrant)
                                 │         ├──► MS-10 (OpenSearch)
                                 │         └──► MS-09 (Neo4j/Neptune)
                                 │
                                 ├──► MS-07 (Redis Cache + Memory)
                                 │
                                 └──► MS-13 (Observability)

MS-05 (Ingestion) ──────────────────────────────────┐
     │                                               │
     ├──► MS-08 (Qdrant)                            │
     ├──► MS-10 (OpenSearch)                        │
     ├──► MS-09 (Neo4j/Neptune)                     │
     └──► MS-11 (S3) ◄──────────────────────────────┘

MS-12 (DynamoDB) ◄── MS-01 (feedback) + MS-05 (job status)
MS-13 (Observability) ◄── ALL services (fire-and-forget)
```

---

## 6. Open-Source LLM Inference on AWS

The `core/llm_factory.py` file abstracts the LLM provider completely. Switching from OpenAI to any open-source model requires only three environment variables — zero code changes.

### 6.1 Lambda Container Option (7B–8B Models, Low Cost)

**Best for:** Dev/staging, portfolio, cost-sensitive deployments  
**Models:** `meta-llama/Llama-3.1-8B-Instruct`, `Qwen/Qwen2.5-7B-Instruct`, `deepseek-ai/DeepSeek-R1-Distill-Qwen-7B`

**Architecture:**
```
MS-02 Orchestrator
    │  HTTPS POST /v1/chat/completions
    ▼
Lambda Function URL (AUTH_TYPE=AWS_IAM)
    │  Container image: vLLM 0.6.x
    │  Memory: 10 GB  |  Timeout: 15 min
    │  Architecture: x86_64 (GPU via EMR Serverless in future)
    ▼
Model loaded from S3 on first invocation (cold start: ~2–4 min)
Subsequent warm invocations: ~1–3 s
```

**Lambda Dockerfile:**
```dockerfile
FROM public.ecr.aws/lambda/python:3.11
RUN pip install vllm transformers accelerate
COPY serve.py ${LAMBDA_TASK_ROOT}/
CMD ["serve.handler"]
```

**serve.py (Lambda handler):**
```python
from vllm import LLM, SamplingParams
import json, os

MODEL = os.environ["LLM_MODEL"]  # e.g. "meta-llama/Llama-3.1-8B-Instruct"
llm = LLM(model=MODEL, max_model_len=4096, quantization="awq")

def handler(event, context):
    body = json.loads(event["body"])
    messages = body["messages"]
    params = SamplingParams(temperature=body.get("temperature", 0.0), max_tokens=2048)
    # Convert to prompt string, invoke, return OpenAI-compatible response
    outputs = llm.generate([messages[-1]["content"]], params)
    return {"statusCode": 200, "body": json.dumps({
        "choices": [{"message": {"role": "assistant", "content": outputs[0].outputs[0].text}}]
    })}
```

**Environment variables for `core/llm_factory.py`:**
```bash
OPENAI_API_KEY=atlas-lambda-vllm-key   # any non-empty string
OPENAI_BASE_URL=https://<lambda-url>.lambda-url.us-east-1.on.aws/v1
LLM_MODEL=meta-llama/Llama-3.1-8B-Instruct
LLM_FAST_MODEL=Qwen/Qwen2.5-7B-Instruct
```

---

### 6.2 SageMaker Real-Time Endpoint (13B–70B Models, Production)

**Best for:** Production with sustained traffic, high-quality synthesis  
**Models:** `meta-llama/Llama-3.1-70B-Instruct`, `Qwen/Qwen2.5-72B-Instruct`, `deepseek-ai/DeepSeek-R1-Distill-Llama-70B`

**Architecture:**
```
MS-02 Orchestrator
    │  InvokeEndpoint via VPC Endpoint
    │  (com.amazonaws.region.sagemaker.runtime)
    ▼
SageMaker Real-Time Endpoint
    │  Container: HuggingFace TGI (text-generation-inference:2.x)
    │  Instance: ml.g5.12xlarge (4× NVIDIA A10G, 96 GB GPU)
    │  Auto-scaling: 1–10 instances (target: InvocationsPerInstance < 10)
    ▼
SageMaker Model: stored in S3 atlas-storage-models (KMS encrypted)
```

**SageMaker deployment (CDK/Terraform):**
```python
# sagemaker_endpoint.py (infrastructure code)
import sagemaker
from sagemaker.huggingface import HuggingFaceModel

model = HuggingFaceModel(
    model_data="s3://atlas-storage-models/llama-3.1-70b-instruct.tar.gz",
    role="arn:aws:iam::account:role/atlas-sagemaker-role",
    transformers_version="4.37",
    pytorch_version="2.1",
    py_version="py310",
    env={
        "HF_MODEL_ID": "meta-llama/Llama-3.1-70B-Instruct",
        "HF_TASK": "text-generation",
        "SM_NUM_GPUS": "4",
        "MAX_INPUT_LENGTH": "4096",
        "MAX_TOTAL_TOKENS": "8192",
    }
)

predictor = model.deploy(
    instance_type="ml.g5.12xlarge",
    initial_instance_count=1,
    endpoint_name="atlas-llm-primary",
    vpc_config={"Subnets": ["subnet-private-app-1", "subnet-private-app-2"],
                "SecurityGroupIds": ["sg-sagemaker"]},
)
```

**Environment variables for `core/llm_factory.py`:**
```bash
OPENAI_API_KEY=atlas-sm-key
OPENAI_BASE_URL=https://runtime.sagemaker.us-east-1.amazonaws.com/endpoints/atlas-llm-primary/invocations/v1
LLM_MODEL=meta-llama/Llama-3.1-70B-Instruct
LLM_FAST_MODEL=Qwen/Qwen2.5-7B-Instruct
```

**Auto-scaling policy:**
```yaml
ScalingPolicy:
  TargetValue: 10.0
  MetricName: InvocationsPerInstance
  ScaleInCooldown: 300
  ScaleOutCooldown: 60
MinCapacity: 1
MaxCapacity: 10
```

---

### 6.3 SageMaker Serverless Inference (Variable Traffic, Cost-Optimized)

**Best for:** Unpredictable traffic with zero-scale capability  
**Models:** `Qwen/Qwen2.5-14B-Instruct` (quantized to ~10 GB)

```yaml
ServerlessConfig:
  MemorySizeInMB: 6144
  MaxConcurrency: 5
  ProvisionedConcurrency: 0   # scale to zero when idle
```

**Trade-off:** Cold start 2–5 min on first request after idle; not suitable for interactive latency < 30s.

---

### 6.4 Model Selection Decision Matrix

| Requirement | Recommended Model | AWS Service |
|---|---|---|
| Portfolio / free-tier demo | Llama 3.1 8B AWQ (4-bit quantized) | Lambda Container |
| Team deployment, < $500/mo | DeepSeek-R1-Distill-Qwen-7B | Lambda Container |
| Production quality, moderate cost | Qwen2.5-14B-Instruct | SageMaker Serverless |
| Production quality, sustained traffic | Llama 3.1 70B-Instruct | SageMaker Real-Time (ml.g5.12xlarge) |
| Enterprise, best quality | Qwen2.5-72B-Instruct | SageMaker Real-Time (ml.g5.48xlarge) |
| Reasoning-heavy queries (graph/multi-hop) | DeepSeek-R1-Distill-Llama-70B | SageMaker Real-Time |
| Ultra-low latency (latency_sensitive path) | Qwen2.5-7B-Instruct via Groq API | `GROQ_API_KEY` in `llm_factory.py` |

---

## 7. Complete Data Flow Walkthrough

### 7.1 Request Lifecycle (Annotated)

```
t=0ms    Browser: POST https://app.atlas-forge.com/api/v1/query
         Body: {"query": "What caused incident INC-1002?", "session_id": "sess_abc123"}

t=5ms    CloudFront → WAF check (OWASP rules) → PASS
         ALB → ECS API task (MS-01)

t=10ms   apps/api/routers/query.py:
         - Validate Pydantic request model
         - [sync] Invoke Lambda: atlas-guardrail-pii
           → guardrails/input/pii.py: detect_pii() → 0 findings (clean query)
         - [sync] Invoke Lambda: atlas-guardrail-jailbreak
           → guardrails/input/jailbreak.py: 0 patterns matched → PASS
         - Start Langfuse TraceContext

t=12ms   graph.ainvoke(state) → MS-02 Orchestrator

t=15ms   [Node: cache_check] (agents/nodes/cache_check.py)
         - SHA-256("what caused incident inc-1002") → Redis GET → MISS
         - embed(query) → cosine scan → max sim 0.71 < 0.92 threshold → MISS
         → route_after_cache → "supervisor"

t=45ms   [Node: supervisor] (agents/supervisor.py)
         - get_llm(fast=True) → LLM_FAST_MODEL endpoint (MS-03)
         - Classifies → query_type = "graph_heavy"
         → route_by_query_type → "graph_agent"

t=200ms  [Node: graph_agent] (agents/nodes/graph_agent.py)
         - Extract entity: "INC-1002" → type Incident
         - Cypher query → MS-09 Neo4j
           MATCH (i:Incident {id: "INC-1002"})-[r]-(n) RETURN i, r, n LIMIT 20
         - Returns: Incident → REPORTED_BY → Person(Alice) → OWNS → Service(auth-service)
         → route to "retriever"

t=250ms  [Node: retriever] (agents/retriever.py)
         - Calls MS-04 Retrieval Service
         - query_type = "graph_heavy" → HybridRetriever strategy
         - asyncio.gather:
           ├─ dense_search("INC-1002 cause root analysis") → Qdrant: 20 chunks
           ├─ sparse_search("INC-1002 cause root analysis") → OpenSearch: 15 chunks
           └─ clara_memory_search(query) → Qdrant clara_memory_index: 2 chunks
         - RRF fusion (rrf.py): merge 37 candidates
         - cross_encoder.rerank(): top-10 chunks by cross-encoder score

t=800ms  [Node: compress] (agents/nodes/compressor.py)
         - ClaraCompressor.compress(context=top_10_chunks, query=query)
         - get_llm(fast=True) → LLM_FAST_MODEL (MS-03)
         - Input: 3,200 words → Output: ~840 words (3.8× reduction)

t=1200ms [Node: synthesizer] (agents/nodes/synthesizer.py)
         - get_llm(fast=False) → LLM_MODEL (MS-03)
         - Prompt: compressed context + Neo4j graph context + query
         - Output: answer + citations (chunk_ids) + confidence=0.91

t=1350ms [Node: critic] (agents/critic.py)
         - get_llm(fast=True) → quality check
         - confidence 0.91 > threshold → "continue"

t=1370ms [Node: guardrails] (agents/nodes/guardrails.py)
         - [async] Invoke Lambda: atlas-guardrail-hallucination
           → hallucination.py: LLM entailment check → PASS (0.89 score)
         - [async] Invoke Lambda: atlas-guardrail-toxicity
           → toxicity.py: Detoxify → max score 0.02 → PASS
         - [async] schema.py: answer non-empty, citations present → PASS
         → guardrail_gate → "pass"

t=1380ms [Node: responder] (agents/nodes/responder.py)
         - Assemble final response JSON with citations, confidence, query metadata

t=1385ms [Node: cache_store] (agents/nodes/cache_check.py)
         - Write SHA-256 exact cache → Redis (TTL=1h)
         - Write semantic cache entry → Redis (TTL=4h)

t=1390ms [Node: memory] (agents/memory_agent.py)
         - memory/short_term.py: append turn to atlas:conv:sess_abc123
         - memory/long_term.py: extract facts → update atlas:ltm:facts

t=1395ms Response returned to client:
         {
           "answer": "Incident INC-1002 was caused by...",
           "citations": [...],
           "confidence": 0.91,
           "query_type": "graph_heavy",
           "retrieval_stats": {"dense": 20, "sparse": 15, "clara_memory": 2, "reranked_to": 10},
           "latency_ms": 1395
         }

t=1400ms Async (non-blocking):
         - observability/langfuse_client.py: close trace, log spans + scores
         - observability/metrics.py: record_query(latency=1395ms, cache_hit=False, query_type="graph_heavy")
         - observability/tracing.py: flush OTLP spans to X-Ray
```

---

## 8. Enterprise-Scale Technical Build Guide

### 8.1 Infrastructure as Code — Terraform Module Structure

```
infrastructure/
├── terraform/
│   ├── main.tf                     Root module — provider config, backend
│   ├── variables.tf                All configurable inputs
│   ├── outputs.tf                  Service URLs, ARNs for cross-module refs
│   ├── backend.tf                  S3 backend + DynamoDB state locking
│   │
│   ├── modules/
│   │   ├── networking/             VPC, subnets, NAT, VPC endpoints, SGs
│   │   ├── ecs_cluster/            ECS cluster, capacity providers, task defs
│   │   ├── ecs_service/            Reusable ECS service module (API, Orchestrator, Retrieval)
│   │   ├── lambda_function/        Reusable Lambda module with ECR, IAM, VPC config
│   │   ├── sagemaker_endpoint/     SageMaker model + endpoint + auto-scaling
│   │   ├── elasticache_redis/      Redis cluster mode, auth, TLS, Multi-AZ
│   │   ├── opensearch/             OpenSearch domain, VPC, FGAC, encryption
│   │   ├── qdrant_ecs/             ECS stateful service + EFS mount
│   │   ├── neo4j_ecs/              ECS stateful service + EFS mount
│   │   ├── rds_postgres/           RDS PostgreSQL Multi-AZ, KMS, automated backups
│   │   ├── s3_buckets/             All 5 buckets, KMS, versioning, Object Lock, lifecycle
│   │   ├── dynamodb/               Tables, GSIs, TTL, encryption, Global Tables
│   │   ├── cloudfront_waf/         Distribution + WAF WebACL + managed rules
│   │   ├── step_functions/         Ingestion workflow state machine
│   │   ├── kms_keys/               Key hierarchy (data, compute, secrets)
│   │   ├── iam_roles/              Per-service roles, policies, permission boundaries
│   │   ├── secrets_manager/        Secret templates + rotation lambdas
│   │   ├── monitoring/             CloudWatch alarms, dashboards, log groups
│   │   └── security/               GuardDuty, Macie, Security Hub, Config, CloudTrail
│   │
│   └── environments/
│       ├── dev/                    Dev environment overrides (smaller instances)
│       ├── staging/                Staging environment
│       └── prod/                   Production (Multi-AZ, Multi-region)
```

**Bootstrap sequence:**
```bash
# 1. Create S3 backend + DynamoDB lock table (one-time)
terraform -chdir=infrastructure/terraform/environments/prod init

# 2. Deploy security foundations first
terraform apply -target=module.kms_keys
terraform apply -target=module.iam_roles
terraform apply -target=module.networking

# 3. Deploy data layer
terraform apply -target=module.s3_buckets
terraform apply -target=module.dynamodb
terraform apply -target=module.rds_postgres
terraform apply -target=module.elasticache_redis

# 4. Deploy compute layer
terraform apply -target=module.ecs_cluster
terraform apply -target=module.opensearch
terraform apply -target=module.qdrant_ecs
terraform apply -target=module.neo4j_ecs

# 5. Deploy LLM inference
terraform apply -target=module.sagemaker_endpoint

# 6. Deploy application layer
terraform apply -target=module.ecs_service  # API, Orchestrator, Retrieval
terraform apply -target=module.lambda_function  # Guardrails, Ingestion steps

# 7. Deploy edge layer
terraform apply -target=module.cloudfront_waf

# 8. Deploy observability
terraform apply -target=module.monitoring
terraform apply -target=module.security
```

---

### 8.2 CI/CD Pipeline (GitHub Actions)

```yaml
# .github/workflows/deploy.yml
name: Atlas Forge CI/CD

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
      - name: Lint
        run: ruff check . && mypy agents/ rag/ apps/
      - name: Unit tests
        run: pytest tests/unit/ -x -q --cov=.
      - name: Integration tests
        run: pytest tests/integration/ -x -q
        env:
          REDIS_URL: redis://localhost:6379
          QDRANT_URL: http://localhost:6333

  eval-gate:
    needs: lint-and-test
    runs-on: ubuntu-latest
    steps:
      - name: Run eval suite against staging
        run: |
          RESULT=$(curl -s https://staging.atlas-forge.com/api/v1/eval)
          FAITHFULNESS=$(echo $RESULT | jq '.ragas.faithfulness')
          RECALL=$(echo $RESULT | jq '.ragas.context_recall')
          if (( $(echo "$FAITHFULNESS < 0.85" | bc -l) )); then
            echo "FAIL: Faithfulness $FAITHFULNESS < 0.85" && exit 1
          fi
          if (( $(echo "$RECALL < 0.80" | bc -l) )); then
            echo "FAIL: Context recall $RECALL < 0.80" && exit 1
          fi

  build-and-push:
    needs: eval-gate
    if: github.ref == 'refs/heads/main'
    steps:
      - name: Build API image
        run: |
          docker build -t atlas-api:${{ github.sha }} -f apps/api/Dockerfile .
          aws ecr get-login-password | docker login --username AWS --password-stdin $ECR_REGISTRY
          docker push $ECR_REGISTRY/atlas-api:${{ github.sha }}

      - name: Build Orchestrator image
        run: docker build -t atlas-orchestrator:${{ github.sha }} -f agents/Dockerfile .

      - name: Build Retrieval image
        run: docker build -t atlas-retrieval:${{ github.sha }} -f rag/Dockerfile .

      - name: Build Guardrails Lambda images
        run: |
          docker build -t atlas-guardrail-pii:${{ github.sha }} -f guardrails/Dockerfile.pii .
          docker build -t atlas-guardrail-hallucination:${{ github.sha }} -f guardrails/Dockerfile.hallucination .

  deploy-staging:
    needs: build-and-push
    steps:
      - name: Deploy to staging ECS
        run: |
          aws ecs update-service --cluster atlas-staging \
            --service atlas-api --force-new-deployment
          aws ecs wait services-stable --cluster atlas-staging --services atlas-api

  deploy-prod:
    needs: deploy-staging
    environment: production   # Requires manual approval
    steps:
      - name: Blue/Green deploy via CodeDeploy
        run: |
          aws deploy create-deployment \
            --application-name atlas-api-prod \
            --deployment-group-name atlas-api-prod-dg \
            --s3-location bucket=atlas-storage-deployments,key=atlas-api-${{ github.sha }}.zip

      - name: Invalidate CloudFront (frontend)
        run: |
          aws cloudfront create-invalidation \
            --distribution-id $CF_DIST_ID --paths "/*"
```

---

### 8.3 Kubernetes / EKS Migration Path (If Needed at Scale)

For organizations already on EKS, the ECS Fargate services translate directly:

```yaml
# k8s/orchestrator-deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: atlas-orchestrator
  namespace: atlas-forge
spec:
  replicas: 3
  selector:
    matchLabels: {app: atlas-orchestrator}
  template:
    spec:
      serviceAccountName: atlas-orchestrator-sa   # IRSA (IAM Roles for Service Accounts)
      containers:
      - name: orchestrator
        image: <ecr>/atlas-orchestrator:latest
        resources:
          requests: {cpu: "2", memory: "8Gi"}
          limits:   {cpu: "4", memory: "16Gi"}
        env:
        - name: REDIS_URL
          valueFrom:
            secretKeyRef: {name: atlas-redis, key: url}
        - name: OPENAI_BASE_URL
          valueFrom:
            secretKeyRef: {name: atlas-llm, key: endpoint_url}
---
apiVersion: keda.sh/v1alpha1
kind: ScaledObject
metadata:
  name: atlas-orchestrator-scaler
spec:
  scaleTargetRef: {name: atlas-orchestrator}
  triggers:
  - type: aws-sqs-queue
    metadata:
      queueURL: https://sqs.us-east-1.amazonaws.com/account/atlas-query-queue
      targetQueueLength: "5"
      awsRegion: us-east-1
```

---

### 8.4 Auto-Scaling Strategy

| Service | Scaling Trigger | Min | Max | Scale-Out Cooldown |
|---|---|---|---|---|
| ECS API | ALB RequestCountPerTarget > 500 | 2 | 20 | 60s |
| ECS Orchestrator | ALB RequestCountPerTarget > 20 | 2 | 20 | 30s |
| ECS Retrieval | CPU > 70% | 2 | 15 | 60s |
| SageMaker LLM | InvocationsPerInstance > 10 | 1 | 10 | 60s |
| Lambda Guardrails | Concurrent executions (managed) | N/A | 1000 | N/A |
| ElastiCache | Manual (vertical scaling) | 3 shards | 6 shards | N/A |
| OpenSearch | Storage > 80% | 2 nodes | 6 nodes | Manual |

**Predictive scaling (production):** Enable AWS Auto Scaling predictive mode for ECS services with consistent daily traffic patterns (e.g., 9am–6pm peak).

---

### 8.5 Multi-Region Disaster Recovery

**RPO: 1 hour | RTO: 30 minutes** (for enterprise tier)

```
Primary Region (us-east-1)
├── All services active
├── S3 Cross-Region Replication → us-west-2 (atlas-storage-raw-dr)
├── DynamoDB Global Tables → us-west-2 (active-active)
├── RDS Read Replica → us-west-2 (promote to primary on failover)
└── CloudWatch cross-region dashboard

DR Region (us-west-2) — warm standby
├── ECS services deployed at 0 desired count (fast scale-up on failover)
├── ElastiCache cluster (pre-provisioned, restore from backup on failover)
├── OpenSearch domain (replicate index snapshots via S3)
├── Qdrant on ECS (restore from EFS backup via AWS Backup)
└── Route 53 health checks → automatic failover to DR region
```

**Runbook:** `datasets/docs/runbooks/` — add `dr_failover.md` documenting failover procedure

---

### 8.6 Cost Optimization Strategies

| Strategy | Implementation | Estimated Saving |
|---|---|---|
| Use Graviton (ARM64) instances | ECS tasks: `cpu_architecture = ARM64`; ElastiCache: `r7g.large` | 20% vs x86 |
| SageMaker Serverless for LLM (low traffic) | Switch `sagemaker_endpoint` module to serverless config | 80% vs always-on |
| Spot instances for ingestion | Step Functions Lambda → ECS Spot for embedding Lambda | 70% for batch workloads |
| S3 Intelligent Tiering | Enable on `atlas-storage-processed` bucket | 40% on infrequently accessed chunks |
| Lambda SnapStart | Enable for guardrail Lambdas (Java or Python SnapStart) | 80% cold start reduction |
| ElastiCache Reserved Nodes | 1-year reserved for production Redis | 38% vs on-demand |
| OpenSearch Reserved Instances | 1-year reserved for production | 36% vs on-demand |
| CloudFront caching | Cache `/assets/*` aggressively; bypass `/api/*` | Reduce ALB costs |
| ECS Fargate Compute Savings Plans | 1-year commitment for ECS Fargate | 37% vs on-demand |

---

### 8.7 Performance Tuning at Scale

**Qdrant HNSW tuning for large corpora (> 1M vectors):**
```python
# rag/indexing/qdrant_indexer.py — parameters to tune at enterprise scale
HnswConfigDiff(
    m=32,                    # increase from 16 for better recall at scale
    ef_construct=200,        # increase from 100 for better index quality
    full_scan_threshold=1000 # switch to HNSW sooner on large payloads
)
# Use on_disk=True for HNSW index if RAM constrained
```

**Redis cluster sizing for high cache hit rate:**
```yaml
# At 35% hit rate with 1M unique queries/day:
# cache size needed ≈ 350,000 entries × avg_answer_size(4KB) ≈ 1.4 GB
# Plus semantic store ≈ 350,000 × (1024 floats × 4B + metadata) ≈ 2.8 GB
# Recommend: cache.r7g.xlarge (26.32 GB) per shard × 3 shards
NodeType: cache.r7g.xlarge
NumShards: 3
```

**CLaRa compression tuning:**
```python
# rag/compression/clara.py — enterprise tuning
COMPRESSION_MIN_WORDS = 100  # lower from 200 for smaller chunks
# At 3.8× reduction: LLM token cost drops from ~8000 to ~2100 tokens per query
# Annual saving at 1M queries/day: ~$500K in LLM costs (gpt-4o pricing)
# With self-hosted LLM: pure GPU time saving (~74% less inference time per query)
```

**LangGraph checkpointer for distributed orchestrator:**
```python
# agents/graph.py — swap MemorySaver for Redis in production
from langgraph.checkpoint.redis import RedisSaver

redis_checkpointer = RedisSaver(
    redis_url=os.environ["REDIS_URL"],
    ttl={"default": 3600}
)
graph = build_graph(checkpointer=redis_checkpointer)
# Enables: cross-task state persistence, session resume across ECS task restarts
```

---

### 8.8 SOC 2 Type II Compliance Checklist

| Control | Atlas Forge Implementation |
|---|---|
| **CC6.1** Logical access controls | IAM roles per service, least privilege, no shared credentials |
| **CC6.2** System access provisioning | Secrets Manager + IAM Identity Center for human access |
| **CC6.3** Access removal | IAM roles tied to ECS task roles (auto-revoked when task stops) |
| **CC6.7** Data transmission encryption | TLS 1.3 everywhere; no plaintext communication |
| **CC7.2** System monitoring | CloudWatch Alarms + GuardDuty + Security Hub + X-Ray |
| **CC8.1** Change management | GitHub Actions CI/CD with mandatory eval gate + approval gates |
| **A1.2** Availability | Multi-AZ ECS + Multi-AZ Redis + Route 53 health checks |
| **PI1.2** Personal information policies | Presidio PII redaction at input; no PII in logs or cache |
| **C1.2** Confidentiality | KMS encryption at rest; VPC isolation; no public endpoints |

---

### 8.9 Production Launch Checklist

**Infrastructure:**
- [ ] All VPC endpoints deployed (S3, DynamoDB, ECR, Secrets Manager, SageMaker, KMS)
- [ ] Security Groups follow least-privilege rules from §4.1
- [ ] All S3 buckets: versioning ON, Object Lock ON (audit bucket), KMS-SSE, no public ACLs
- [ ] CloudTrail enabled in all regions with S3 log delivery
- [ ] GuardDuty + Macie + Security Hub enabled
- [ ] AWS Config conformance packs applied

**Application:**
- [ ] `OPENAI_BASE_URL` points to SageMaker/Lambda endpoint (not public OpenAI)
- [ ] CORS `allow_origins` in `apps/api/main.py` updated to production CloudFront URL only
- [ ] Redis `AUTH` token configured and rotated in Secrets Manager
- [ ] All `.env` files removed from production; secrets via `Secrets Manager`
- [ ] PII detection enabled: `PII_DETECTION_ENABLED=true` in environment
- [ ] Guardrail fail-open behavior tested (`fail_open=True` in guardrails config)

**Observability:**
- [ ] Langfuse traces flowing to CloudWatch
- [ ] Prometheus metrics scraping from ECS tasks
- [ ] Grafana dashboards deployed (latency, cache hit rate, guardrail block rate, LLM token usage)
- [ ] CloudWatch Alarms configured (§8.3 alarm list)
- [ ] X-Ray sampling rate set to 5% (reduce at scale to manage cost)

**Evaluation:**
- [ ] Golden set (`datasets/evals/golden/golden_questions.jsonl`) uploaded to S3
- [ ] Eval gate in CI/CD pipeline validated (faithfulness ≥ 0.85, recall ≥ 0.80)
- [ ] Weekly eval scheduled (EventBridge cron → Step Functions)

**DR:**
- [ ] S3 Cross-Region Replication configured and tested
- [ ] DynamoDB Global Tables replica confirmed in DR region
- [ ] RDS read replica lag < 5 minutes verified
- [ ] DR runbook documented in `datasets/docs/runbooks/dr_failover.md`
- [ ] Failover drill completed

---

### 8.10 Quick Reference: Environment Variables by Service

| Variable | Used In | Source (Production) |
|---|---|---|
| `REDIS_URL` | `cache/service.py`, `memory/*.py` | Secrets Manager: `atlas/redis/url` |
| `OPENAI_API_KEY` | `core/llm_factory.py` | Secrets Manager: `atlas/llm/api_key` |
| `OPENAI_BASE_URL` | `core/llm_factory.py` | Secrets Manager: `atlas/llm/endpoint_url` |
| `LLM_MODEL` | `core/llm_factory.py` | Environment variable in ECS task definition |
| `LLM_FAST_MODEL` | `core/llm_factory.py` | Environment variable in ECS task definition |
| `QDRANT_URL` | `rag/retrieval/dense.py`, `rag/indexing/qdrant_indexer.py` | Secrets Manager: `atlas/qdrant/url` |
| `OPENSEARCH_URL` | `rag/retrieval/sparse.py`, `rag/indexing/opensearch_indexer.py` | Secrets Manager: `atlas/opensearch/url` |
| `NEO4J_URI` | `rag/retrieval/graph.py`, `rag/indexing/neo4j_indexer.py` | Secrets Manager: `atlas/neo4j/uri` |
| `NEO4J_PASSWORD` | `rag/indexing/neo4j_indexer.py` | Secrets Manager: `atlas/neo4j/password` |
| `LANGFUSE_PUBLIC_KEY` | `observability/langfuse_client.py` | Secrets Manager: `atlas/langfuse/public_key` |
| `LANGFUSE_SECRET_KEY` | `observability/langfuse_client.py` | Secrets Manager: `atlas/langfuse/secret_key` |
| `PII_DETECTION_ENABLED` | `guardrails/input/pii.py` | `"true"` (hardcoded in prod task def) |
| `SEMANTIC_CACHE_THRESHOLD` | `cache/service.py` | `"0.92"` (default; tune down to 0.88 for higher hit rate) |
| `SPARSE_BACKEND` | `rag/retrieval/sparse.py` | `"opensearch"` (or `"qdrant"` for SPLADE) |
| `CACHE_TTL_SECONDS` | `cache/service.py` | `"3600"` (1 hour exact cache TTL) |
| `COMPRESSION_MIN_WORDS` | `rag/compression/clara.py` | `"200"` (minimum words to trigger CLaRa) |
| `AWS_DEFAULT_REGION` | `core/llm_factory.py` (Bedrock fallback) | `"us-east-1"` |

---

*This guide is version-controlled alongside the Atlas Forge codebase. Update the service mapping when adding new files; update the security checklist when AWS releases new compliance features.*

*Last updated: June 2026 — Atlas Forge v0.1.0*
