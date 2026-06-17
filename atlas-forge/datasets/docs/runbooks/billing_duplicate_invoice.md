# Billing Duplicate Invoice

# Runbook: Duplicate invoice generation

## Symptoms
Multiple invoice rows for one subscription period.

## Likely causes
- webhook retries
- idempotency key mismatch
- Kafka replays

## Steps
1. Verify event idempotency keys.
2. Inspect consumer offsets.
3. Reconcile invoice ledger.
4. Freeze downstream revenue export until corrected.

## Escalation
Billing Ops and Finance.
