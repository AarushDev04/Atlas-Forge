# Atlas Forge Dataset

This dataset is synthetic and designed to test an agentic hybrid RAG system end to end.

## Split

- `company/` — entity master data for the fictional enterprise
- `docs/` — product docs, runbooks, internal wiki pages, policies
- `incidents/` — outage/postmortem-style records
- `tickets/` — support tickets
- `graph/` — nodes and edges for GraphRAG
- `evals/` — golden questions, answers, and retrieval targets
- `guardrails/` — red-team prompts and policy tests

## What it is good for

- chunking experiments
- BM25 + dense + graph hybrid retrieval
- reranking
- multi-hop reasoning
- agent routing
- citation-grounded answering
- guardrail tests
- offline evaluation

## Notes

- Everything here is synthetic.
- IDs are stable across files so you can link documents, entities, and eval targets.
- The corpus intentionally includes overlapping facts and ambiguous references to create realistic retrieval challenges.
