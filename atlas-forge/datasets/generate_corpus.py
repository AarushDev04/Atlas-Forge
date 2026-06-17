"""Synthetic corpus generator for Atlas Forge.

Generates 600 realistic documents across 6 categories for a fictional
company "Atlas Cloud" with 6 departments. Documents are intentionally
messy and inter-referential to expose real retrieval challenges.

Usage:
    python datasets/generate_corpus.py
    python datasets/generate_corpus.py --count 600 --seed 42
"""

from __future__ import annotations

import json
import random
import argparse
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

SEED = 42
random.seed(SEED)

# ─── Company Fixture Data ─────────────────────────────────────────────────────

COMPANY = "Atlas Cloud"
REGIONS = ["us-east-1", "us-west-2", "eu-west-1", "ap-southeast-1"]
SERVICES = [
    "AuthService", "RateLimiterService", "BillingService", "NotificationService",
    "DataPipelineService", "SearchService", "StorageService", "APIGateway",
    "IdentityService", "AuditService", "MonitoringService", "CDNService",
]
TEAMS = [
    "Platform Engineering", "Security", "Data Engineering", "Customer Success",
    "DevOps", "Backend Services", "Frontend", "ML Platform",
]
CUSTOMERS = [
    "Acme Corp", "GlobalRetail Inc", "FinTech Partners", "HealthBridge Systems",
    "EduLearn Platform", "LogiTrack Solutions", "CloudNative Startup", "GovSecure Agency",
]
PEOPLE = [
    "Sarah Chen", "Marcus Rodriguez", "Priya Patel", "Tom Williams",
    "Aisha Johnson", "Lars Eriksson", "Yuki Tanaka", "Carlos Mendes",
]
DEPARTMENTS = ["engineering", "support", "sales", "finance", "legal", "security"]

# ─── Document Templates ───────────────────────────────────────────────────────

def rand_date(days_back: int = 730) -> str:
    d = datetime.utcnow() - timedelta(days=random.randint(0, days_back))
    return d.isoformat()

def pick(*items):
    return random.choice(items)

def picks(pool: list, n: int) -> list:
    return random.sample(pool, min(n, len(pool)))


# ── Wiki ──────────────────────────────────────────────────────────────────────

WIKI_TOPICS = [
    ("Engineering Onboarding Guide", "engineering",
     """# Engineering Onboarding Guide

Welcome to {company} Engineering. This guide covers your first 30 days.

## Week 1: Setup
- Request access to GitHub org via IT ticket
- Clone the {service} repository and run the local dev setup
- Join Slack channels: #{team_lower}-general, #incidents, #deployments

## Week 2: Architecture Overview
{service} is the core service responsible for {service_purpose}.
It depends on {dep1} and {dep2}. The primary database is PostgreSQL with
Redis for caching.

## Week 3: First PR
Pick up a `good-first-issue` ticket from the {team} board in Jira.
All PRs require two reviews from the owning team ({team}).
Deployment is handled via ArgoCD — do not deploy manually.

## Contacts
Team lead: {person1}
On-call rotation: {person2}
Slack: #{team_lower}-on-call
"""),
    ("Incident Response Playbook", "engineering",
     """# Incident Response Playbook — {service}

**Owner:** {team}
**Last updated:** {date}

## Severity Levels
- SEV1: Complete outage affecting all customers
- SEV2: Partial outage or degraded performance > 10% of requests
- SEV3: Minor degradation, workaround available

## Immediate Response (First 15 minutes)
1. Declare incident in #incidents channel with: `!incident declare SEV{sev} {service} - [brief description]`
2. Page on-call engineer: {person1}
3. Create incident channel: #inc-[YYYYMMDD]-{service_lower}
4. Check {service} dashboard in Grafana for anomalies

## Common Failure Modes
### High Latency
- Check {dep1} connection pool exhaustion
- Review Redis hit rate — low hit rate = database overload
- Check {region} capacity limits

### Error Rate Spike
- Review recent deployments in ArgoCD (last 24h)
- Check {dep2} health endpoint
- Review rate limits for downstream customers

## Customer Impact Assessment
Query customer impact via: `incident-tool --service {service} --region {region}`
Current top affected customers: check #customer-impact channel

## Post-Incident
Create postmortem within 48 hours using the postmortem template.
Owner: {person2}
"""),
    ("API Rate Limiting Policy", "engineering",
     """# API Rate Limiting Policy

**Service:** {service} / {dep1}
**Owner:** {team}
**Region:** {region}

## Current Limits
| Customer Tier | Requests/min | Burst Capacity |
|---|---|---|
| Free | 60 | 120 |
| Pro | 1,000 | 2,000 |
| Enterprise | 10,000 | 20,000 |

## Regional Configuration
Each region maintains independent rate limit counters.
{region} currently has headroom of ~35% above peak.

## Customer-Specific Overrides
{customer1}: Granted 15,000 req/min (contract exception, expires {date})
{customer2}: Reduced to 500 req/min (abuse mitigation, review {date})

## Change Process
Rate limit changes require:
1. Approval from {person1} ({team} lead)
2. Impact assessment for top 10 customers
3. 48h notice period for reductions
4. Terraform PR in infra repo

## Monitoring
Alerts fire when any customer exceeds 80% of their limit.
Dashboard: grafana/d/rate-limits
"""),
]

INCIDENT_TEMPLATES = [
    ("SEV{sev} — {service} Outage in {region}", "engineering",
     """# Incident Report: SEV{sev} — {service} in {region}

**Incident ID:** INC-{inc_id}
**Date:** {date}
**Duration:** {duration} minutes
**Severity:** SEV{sev}
**Status:** Resolved

## Summary
{service} experienced {failure_type} in {region} starting at {time}. 
Approximately {pct}% of requests to {service} were affected.
Customers impacted: {customer1}, {customer2}.

## Timeline
- {time} — Alert fired: {service} error rate > 5%
- {time2} — On-call ({person1}) paged and acknowledged
- {time3} — Root cause identified: {root_cause}
- {time4} — Mitigation applied: {mitigation}
- {time5} — Service restored, monitoring continued

## Root Cause
{root_cause_detail}

## Impact
- {customer1}: {impact1}
- {customer2}: {impact2}
- Total failed requests: ~{failed_requests}

## Mitigation
{mitigation_detail}

## Action Items
- [ ] {action1} — Owner: {person2} — Due: {due_date}
- [ ] {action2} — Owner: {person1} — Due: {due_date}
- [ ] Add automated test for {failure_type} — Owner: {team}

## Contributing Factors
{contributing_factors}
"""),
]

TICKET_TEMPLATES = [
    ("Support Ticket #{ticket_id}: {issue_type} — {customer}", "support",
     """**Ticket ID:** {ticket_id}
**Customer:** {customer}
**Priority:** {priority}
**Submitted:** {date}
**Status:** {status}
**Assigned:** {person1}

## Customer Description
{customer_description}

## Technical Investigation
{person1} investigated and found:
{investigation}

## Resolution
{resolution}

## Customer Response
{customer_response}

**CSAT Score:** {csat}/5
"""),
]

RUNBOOK_TEMPLATES = [
    ("{service} — Deployment Runbook", "engineering",
     """# {service} Deployment Runbook

**Last updated:** {date}
**Owner:** {team}

## Prerequisites
- [ ] ArgoCD access
- [ ] Datadog read access
- [ ] Terraform state access (for infra changes)

## Pre-Deployment Checklist
1. Confirm feature flags are set correctly
2. Verify {dep1} is healthy: `curl http://{dep1_lower}:8080/health`
3. Check current error rate baseline in Grafana
4. Notify {customer1} if this affects their SLA (contract: {contract_ref})

## Deployment Steps
```bash
# 1. Trigger canary deployment
argocd app sync {service_lower} --strategy canary --canary-step 10

# 2. Monitor for 10 minutes
watch -n 30 'kubectl get hpa -n production | grep {service_lower}'

# 3. Promote if p99 latency < 200ms
argocd app promote {service_lower}
```

## Rollback Procedure
```bash
argocd app rollback {service_lower} --revision PREVIOUS
```
Rollback takes ~3 minutes. Notify #incidents if SEV2+ is triggered.

## Post-Deployment
- Update deployment log in Confluence
- Notify {customer2} if API contract version changed
- Close Jira deployment ticket: {jira_ticket}
"""),
]

POLICY_TEMPLATES = [
    ("Data Retention and Privacy Policy", "legal",
     """# Data Retention and Privacy Policy

**Version:** {version}
**Effective Date:** {date}
**Owner:** Legal + {team}
**Region scope:** {region}

## Scope
This policy applies to all {company} services processing customer data,
including {service} and {dep1}.

## Retention Schedules
| Data Type | Retention Period | Storage | Encryption |
|---|---|---|---|
| Customer PII | 7 years | S3 encrypted | AES-256 |
| Audit logs | 3 years | OpenSearch | At rest |
| Incident records | 5 years | PostgreSQL | TDE |
| Support tickets | 2 years | Zendesk | Vendor-managed |

## Regional Compliance
- {region} (EU): GDPR applies — 72h breach notification
- us-east-1 / us-west-2: CCPA applies for CA residents
- ap-southeast-1: PDPA (Thailand) applies

## Customer Data Requests
DSAR requests must be fulfilled within 30 days.
Contact: privacy@atlascloud.com
Review chain: {person1} → Legal team

## Violations
Violations of this policy must be reported immediately to {person2} (Security).
Repeat violations may result in disciplinary action.
"""),
    ("Acceptable Use Policy", "legal",
     """# Acceptable Use Policy — {service}

**Effective:** {date}
**Applies to:** {customer1}, {customer2} and all {company} customers

## Prohibited Uses
1. Reverse engineering or attempting to extract model weights
2. Using the API to generate spam or phishing content
3. Circumventing rate limits (current: {rate_limit} req/min for your tier)
4. Storing or processing data classified above your contracted data class

## API Usage Guidelines
Your current contract ({contract_ref}) allows:
- Up to {rate_limit} requests per minute
- Up to {storage_limit} GB of stored embeddings
- Queries up to {token_limit} tokens per request

## Consequences of Violation
First violation: Written warning from {person1}
Second violation: Temporary API suspension
Third violation: Contract termination

Contact {person2} for appeals.
"""),
]

PRODUCT_DOC_TEMPLATES = [
    ("{service} API Reference — v{version}", "engineering",
     """# {service} API Reference

**Version:** {version}
**Base URL:** https://api.atlascloud.com/{service_lower}/v{version}
**Last updated:** {date}

## Authentication
All requests must include an API key in the header:
```
Authorization: Bearer <your-api-key>
```

## Endpoints

### POST /query
Submit a search or inference query.

**Request:**
```json
{{
  "query": "string",
  "filters": {{
    "department": "{dept}",
    "date_range": {{"from": "2024-01-01", "to": "2024-12-31"}}
  }},
  "top_k": 10
}}
```

**Response:**
```json
{{
  "results": [
    {{
      "id": "uuid",
      "content": "...",
      "score": 0.92,
      "metadata": {{}}
    }}
  ],
  "latency_ms": 45
}}
```

### GET /health
Health check endpoint. Returns 200 if healthy.

## Rate Limits
See the Rate Limiting Policy document.
Current limits for your tier: see dashboard.atlascloud.com

## Changelog
- v{version}: Added hybrid search support ({date})
- v{version_prev}: Introduced metadata filtering
"""),
]


# ─── Generator ────────────────────────────────────────────────────────────────

def _fill(template: str, **kw: Any) -> str:
    """Best-effort template fill — ignores missing keys."""
    import re
    def replacer(m):
        key = m.group(1)
        return str(kw.get(key, f"{{{key}}}"))
    return re.sub(r'\{(\w+)\}', replacer, template)


def make_vars() -> dict:
    service = random.choice(SERVICES)
    dep1 = random.choice([s for s in SERVICES if s != service])
    dep2 = random.choice([s for s in SERVICES if s not in (service, dep1)])
    person1 = random.choice(PEOPLE)
    person2 = random.choice([p for p in PEOPLE if p != person1])
    customer1 = random.choice(CUSTOMERS)
    customer2 = random.choice([c for c in CUSTOMERS if c != customer1])
    team = random.choice(TEAMS)
    region = random.choice(REGIONS)

    t = datetime.utcnow() - timedelta(days=random.randint(0, 500))

    return dict(
        company=COMPANY,
        service=service,
        service_lower=service.lower().replace("service", "").strip(),
        service_purpose=f"handling {random.choice(['authentication', 'billing', 'data routing', 'search indexing', 'notification delivery'])}",
        dep1=dep1,
        dep1_lower=dep1.lower().replace("service", "").strip(),
        dep2=dep2,
        team=team,
        team_lower=team.lower().replace(" ", "-"),
        person1=person1,
        person2=person2,
        customer1=customer1,
        customer2=customer2,
        region=region,
        date=t.strftime("%Y-%m-%d"),
        time=t.strftime("%H:%M UTC"),
        time2=(t + timedelta(minutes=8)).strftime("%H:%M UTC"),
        time3=(t + timedelta(minutes=22)).strftime("%H:%M UTC"),
        time4=(t + timedelta(minutes=35)).strftime("%H:%M UTC"),
        time5=(t + timedelta(minutes=random.randint(45, 120))).strftime("%H:%M UTC"),
        duration=random.randint(15, 240),
        sev=random.choice([1, 2, 3]),
        pct=random.randint(5, 95),
        inc_id=random.randint(1000, 9999),
        ticket_id=f"TICK-{random.randint(10000, 99999)}",
        priority=random.choice(["P1", "P2", "P3", "P4"]),
        status=random.choice(["Resolved", "Closed", "Escalated"]),
        version=f"{random.randint(1, 5)}.{random.randint(0, 12)}",
        version_prev=f"{random.randint(1, 4)}.{random.randint(0, 10)}",
        rate_limit=random.choice([60, 500, 1000, 5000, 10000]),
        storage_limit=random.choice([10, 50, 100, 500]),
        token_limit=random.choice([4096, 8192, 16384]),
        contract_ref=f"CONTRACT-{random.randint(1000, 9999)}",
        jira_ticket=f"PLAT-{random.randint(100, 9999)}",
        due_date=(t + timedelta(days=random.randint(7, 30))).strftime("%Y-%m-%d"),
        dept=random.choice(DEPARTMENTS),
        csat=random.randint(2, 5),
        root_cause=random.choice([
            "Memory leak in connection pool",
            "Database index missing on hot query path",
            "Certificate expiry not caught by monitoring",
            "Race condition in cache invalidation logic",
            "Upstream dependency degraded without alerting",
        ]),
        root_cause_detail="The failure was traced to a misconfiguration introduced in a recent deployment.",
        mitigation=random.choice([
            "Rolled back to previous version",
            "Increased replica count",
            "Cleared Redis cache",
            "Applied hotfix and redeployed",
        ]),
        mitigation_detail="Engineers applied the fix and monitored for 30 minutes before declaring resolution.",
        failure_type=random.choice([
            "elevated error rate", "high latency", "complete unavailability",
            "partial data loss", "authentication failures",
        ]),
        impact1="Approximately 30% of API requests failed for 45 minutes.",
        impact2="Minor degradation; no SLA breach.",
        failed_requests=f"{random.randint(1000, 500000):,}",
        action1="Add circuit breaker to downstream call",
        action2="Improve alerting threshold sensitivity",
        contributing_factors="Contributing factors include insufficient load testing and missing alerting coverage.",
        investigation="Root cause identified as configuration drift between staging and production.",
        resolution="Configuration corrected and services restarted.",
        customer_description="We are seeing intermittent 503 errors from the API.",
        customer_response="Thank you for resolving this quickly.",
        issue_type=random.choice([
            "API errors", "Billing discrepancy", "Authentication failure",
            "Performance degradation", "Data export issue",
        ]),
    )


SOURCE_TO_TEMPLATE = {
    "wiki": WIKI_TOPICS,
    "incident": INCIDENT_TEMPLATES,
    "ticket": TICKET_TEMPLATES,
    "runbook": RUNBOOK_TEMPLATES,
    "policy": POLICY_TEMPLATES,
    "product_doc": PRODUCT_DOC_TEMPLATES,
}

COUNTS = {
    "wiki": 100,
    "incident": 100,
    "ticket": 150,
    "runbook": 75,
    "policy": 75,
    "product_doc": 100,
}


def generate_documents(total: int = 600, seed: int = 42) -> list[dict]:
    random.seed(seed)
    docs = []

    for source, templates in SOURCE_TO_TEMPLATE.items():
        n = COUNTS[source]
        for _ in range(n):
            title_tpl, dept, body_tpl = random.choice(templates)
            vars_ = make_vars()
            vars_["department"] = dept

            trust = {"wiki": 0.85, "incident": 0.9, "ticket": 0.7,
                     "runbook": 0.95, "policy": 1.0, "product_doc": 0.9}

            doc = {
                "id": str(uuid4()),
                "source": source,
                "department": dept,
                "title": _fill(title_tpl, **vars_),
                "content": _fill(body_tpl, **vars_),
                "created_at": rand_date(),
                "updated_at": rand_date(30),
                "version": random.randint(1, 5),
                "trust_score": trust.get(source, 0.8),
                "tags": picks(
                    [vars_["service"], vars_["team"], vars_["region"], source],
                    random.randint(1, 3)
                ),
                "author": vars_["person1"],
                "metadata": {
                    "service": vars_["service"],
                    "team": vars_["team"],
                    "region": vars_["region"],
                },
            }
            docs.append(doc)

    random.shuffle(docs)
    return docs[:total]


def save_corpus(docs: list[dict], out_dir: Path) -> None:
    by_source: dict[str, list] = {}
    for doc in docs:
        by_source.setdefault(doc["source"], []).append(doc)

    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {}
    for source, source_docs in by_source.items():
        folder = out_dir / source
        folder.mkdir(exist_ok=True)
        out_path = folder / "corpus.json"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(source_docs, f, indent=2, ensure_ascii=False, default=str)
        counts[source] = len(source_docs)
        print(f"  {source:15s}: {len(source_docs):4d} docs → {out_path}")

    # Also save a single flat file for convenience
    flat_path = out_dir / "all_documents.json"
    with open(flat_path, "w", encoding="utf-8") as f:
        json.dump(docs, f, indent=2, ensure_ascii=False, default=str)
    print(f"\n  Total: {len(docs)} documents → {flat_path}")


def main():
    parser = argparse.ArgumentParser(description="Generate Atlas Forge synthetic corpus")
    parser.add_argument("--count", type=int, default=600)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=str, default="datasets")
    args = parser.parse_args()

    print(f"Generating {args.count} documents (seed={args.seed})...")
    docs = generate_documents(total=args.count, seed=args.seed)

    out_dir = Path(args.out)
    save_corpus(docs, out_dir)
    print("\nCorpus generation complete.")


if __name__ == "__main__":
    main()
