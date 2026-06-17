# Auth Service Overview

## Auth Service Overview

Auth Service handles sign-in, token issuance, refresh, and session validation.
It depends on Redis for session caching, Postgres for user state, and KMS for signing keys.

### Common failure modes
- Redis latency spikes causing login timeouts
- KMS key rotation mismatches
- Postgres connection pool exhaustion
- stale token invalidation after deploys

### Ownership
Owned by Identity Platform.
