# Search Recall Drop

# Runbook: Search recall drop

## Symptoms
Relevance drops or missing documents in top-k answers.

## Likely causes
- embedding model upgrade
- stale OpenSearch analyzer
- vector index mismatch
- broken chunking config

## Steps
1. Compare BM25 and dense results.
2. Check index freshness.
3. Run reranker diagnostics.
4. Rebuild affected indexes if schema drift is detected.

## Escalation
Search Platform and Data Platform.
