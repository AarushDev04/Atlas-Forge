# Auth Login Timeout

# Runbook: Auth login timeout

## Symptoms
Users report login failures or long waits during authentication.

## Likely causes
- Redis timeouts
- KMS slow responses
- Postgres pool exhaustion

## Steps
1. Check Redis p95 latency.
2. Verify KMS health.
3. Inspect auth pod restarts.
4. Roll back recent auth deployment if regressions align with release time.

## Escalation
Identity Platform on-call and SRE.
