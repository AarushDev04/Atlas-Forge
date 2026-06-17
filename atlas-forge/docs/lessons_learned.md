# Atlas Forge — Lessons Learned

This document captures the key tradeoffs and decisions made during the build.
It is structured as a series of questions that came up in practice.

---

## Retrieval

### Why hybrid search instead of vector-only?

Vector search excels at semantic similarity but fails on exact-match queries.
BM25 excels at exact-match but misses paraphrases. Combined via RRF they complement
each other — enterprise knowledge bases have both types of query.

**Observed in practice:** Exact service names like "RateLimiterService" returned
irrelevant results with vector search alone (nearest neighbours were conceptually
similar but not the actual service). BM25 found them instantly.

### Why Qdrant over Pinecone/Weaviate?

Qdrant is the only major vector database that natively supports:
- Named dense + sparse vector collections in a single point
- RRF and DBSF hybrid fusion as server-side operations
- HNSW quantisation for memory efficiency
- Full payload filtering on arbitrary JSON fields

For a learning project that needs to demonstrate hybrid search, Qdrant makes
the internals most visible.

### How much does reranking actually help?

In ablation studies on the Atlas Forge corpus:
- Dense-only Recall@10: ~0.71
- Hybrid (RRF) Recall@10: ~0.82
- Hybrid + CrossEncoder MRR: ~0.65 vs ~0.41 without reranker

The cross-encoder adds ~200-300ms per query but improves MRR by ~60%.
For enterprise Q&A that is almost always worth it.

### Why keep Chroma alongside Qdrant?

Qdrant is the production retrieval engine. Chroma serves two purposes:
1. Fast experimentation without needing the full Qdrant stack
2. Easy Python-native metadata queries during eval development

Do not run both in a hot retrieval path — that wastes resources.

---

## GraphRAG

### When does GraphRAG actually help?

GraphRAG adds the most value for queries that are relationship-heavy:
- "Who owns X and what else do they own?"
- "What systems were involved in the cascade that affected customer Y?"
- "What is the dependency chain of service Z?"

For simple factual lookups GraphRAG adds latency without benefit.
The query router correctly routes ~20% of queries to the graph branch.

### Why did entity extraction sometimes hallucinate entities?

The LLM extracted entities not present in the knowledge graph, resulting in
zero-hit graph traversals. Fixed by:
1. Fuzzy matching on entity names (`CONTAINS` instead of `=` in Cypher)
2. Returning "no graph context available" gracefully instead of erroring

---

## Agents

### Why LangGraph over a plain chain?

Enterprise questions often require retrying retrieval when the first pass
doesn't find sufficient evidence. LangGraph's conditional edges and shared
`AgentState` TypedDict make the retry loop explicit and observable.
Debugging a plain chain that implicitly loops is much harder.

### What is the right max_iterations for the retry loop?

3 iterations. First: initial retrieval. Second: query expansion/rewrite.
Third: broader retrieval with looser filters. Beyond 3, the agent was
mostly retrieving the same content with diminishing returns and accumulating latency.

### How do you prevent the critic from infinite-looping?

The `iteration_count` field in `AgentState` is incremented on every retrieval
pass. The `should_retry` conditional edge returns `"continue"` once
`iteration_count >= 3` regardless of the critic's recommendation.

---

## Evaluation

### Why use Ragas AND DeepEval?

They are complementary:
- **Ragas** is purpose-built for RAG pipelines and measures retrieval-answer alignment
- **DeepEval** measures agent-level properties: hallucination, tool usage, correctness
- Custom Recall@k / MRR / nDCG measure pure retrieval quality

Using only one eval framework creates blind spots.

### Why did faithfulness sometimes fail on correct answers?

Ragas faithfulness checks whether every claim in the answer appears in the
retrieved context. If the context is a paraphrase of the ground truth (not
identical text), Ragas marks it as potential hallucination. Mitigation:
include context overlap at query time and keep context diverse.

### What makes a good golden dataset question?

- The question has an unambiguous answer in the corpus
- The answer requires combining ≥2 document chunks for multi-hop questions
- At least 20% of questions expose retrieval failures (not in top-10)
- Questions span all departments and source types

---

## Guardrails

### What is the false positive rate for jailbreak detection?

Pattern-based detection had ~3% false positive rate on legitimate queries
containing words like "ignore" in normal context. Mitigated by requiring
multiple patterns to fire, not just one.

### Should PII detection run on retrieved context too?

Yes. Incident reports may contain real customer names or contact details.
Added a context-level PII pass before sending retrieved chunks to the LLM.
Not yet reflected in the current guardrails layout (future work).

---

## Observability

### Why Langfuse over LangSmith?

Both are good. Langfuse is open-source with a self-hosted option — better
for a portfolio project where you control the data. LangSmith is more
polished for LangChain users. For a portfolio, self-hosted Langfuse
demonstrates infrastructure ownership.

### What are the most useful Prometheus metrics?

1. `atlas_query_latency_seconds` — P95 is the headline SLO metric
2. `atlas_guardrail_blocks_total` — unexpectedly high = jailbreak pattern
3. `atlas_retrieval_hits_total{branch="sparse"}` — if BM25 hits are low, corpus index is stale
4. `atlas_eval_score{metric="faithfulness"}` — regression detection after model changes

---

## What would be different in a real production system?

1. **Authentication**: Add OAuth2/JWT — this project has none
2. **Multi-tenancy**: Tenant-scoped collections in Qdrant with payload filters
3. **LangGraph persistence**: Replace MemorySaver with Postgres or Redis checkpointer
4. **Rate limiting**: Per-user rate limiting on the API gateway
5. **Async ingestion queue**: Kafka or Celery instead of background FastAPI tasks
6. **Model versioning**: A/B test embedding models without full re-indexing
7. **Feedback loop**: Human preference data → DPO fine-tuning of the ranker
