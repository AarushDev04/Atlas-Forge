# Search Service Overview

## Search Service Overview

Search Service powers document retrieval across docs, tickets, and incidents.
It uses OpenSearch for keyword search, a vector store for semantic retrieval, and Kafka for indexing pipelines.

### Common failure modes
- stale index segments
- broken analyzers after schema changes
- vector recall degradation after embedding upgrades
- hot partitions causing latency spikes

### Ownership
Owned by Search Platform.
