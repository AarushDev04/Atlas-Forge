# Billing Service Overview

## Billing Service Overview

Billing Service creates invoices, handles subscription lifecycle events, and emits revenue events.
It depends on Postgres, Kafka, and the object store for invoice artifacts.

### Common failure modes
- duplicate invoice generation after retries
- delayed webhook processing
- out-of-order Kafka events
- mismatched tax calculation tables

### Ownership
Owned by Billing Ops.
