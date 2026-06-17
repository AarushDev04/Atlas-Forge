# Graph Query Api Overview

## Graph Query API Overview

Graph Query API retrieves service dependencies, ownership chains, and customer impact paths.
It uses Neo4j as the canonical knowledge graph, Redis for hot query caching, and Postgres for audit logging.

### Common failure modes
- incomplete edge extraction
- query planner timeouts
- stale relationship caches
- inconsistent entity normalization
