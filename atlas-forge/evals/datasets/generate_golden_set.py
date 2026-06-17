"""Generate the 500-question golden evaluation dataset.

Run once to create evals/datasets/golden_set.json.
Questions span 5 difficulty types and 6 departments.

Usage:
    python evals/datasets/generate_golden_set.py
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from uuid import uuid4

random.seed(42)

SERVICES = ["AuthService", "BillingService", "RateLimiterService", "NotificationService",
            "DataPipelineService", "SearchService"]
CUSTOMERS = ["Acme Corp", "GlobalRetail Inc", "FinTech Partners", "HealthBridge Systems"]
REGIONS = ["us-east-1", "eu-west-1", "ap-southeast-1"]
TEAMS = ["Platform Engineering", "Security", "Data Engineering", "DevOps"]
PEOPLE = ["Sarah Chen", "Marcus Rodriguez", "Priya Patel", "Tom Williams"]

DEPARTMENTS = ["engineering", "support", "sales", "finance", "legal", "security"]

TEMPLATES: dict[str, list[tuple[str, str]]] = {
    "simple": [
        ("What is the rate limit for {customer} on {service}?",
         "The rate limit for {customer} on {service} is defined in the Rate Limiting Policy document under customer-specific overrides."),
        ("Who owns {service}?",
         "{service} is owned by the {team} team according to the runbook and onboarding documentation."),
        ("What is the retention period for customer PII data?",
         "Customer PII is retained for 7 years per the Data Retention and Privacy Policy."),
        ("Who is the on-call contact for {service}?",
         "The on-call contact for {service} is listed in the Incident Response Playbook for that service."),
        ("What does {service} depend on?",
         "{service} depends on other services as documented in the architecture runbooks and incident reports."),
        ("What are the severity levels for incidents?",
         "Atlas Cloud uses SEV1 (complete outage), SEV2 (partial outage), and SEV3 (minor degradation) severity levels."),
        ("What GDPR obligations apply to the {region} region?",
         "GDPR applies to the EU region, requiring 72-hour breach notification per the Data Retention and Privacy Policy."),
        ("What is the rollback procedure for {service}?",
         "Rollback is performed via ArgoCD using the previous revision as documented in the deployment runbook."),
    ],
    "multi_hop": [
        ("Which customers were affected by {service} incidents in {region} and what was the root cause?",
         "Customers affected by {service} incidents in {region} are documented across multiple incident reports. Root causes typically include configuration drift and dependency failures."),
        ("What are the three most recent incidents involving {service} and what actions were taken?",
         "The three most recent incidents for {service} are documented in the incident report corpus with timelines, root causes, and action items."),
        ("If {service} rate limits change for {region}, which customers have contracts that require advance notice?",
         "Customers with rate limit contracts requiring advance notice are listed in the Rate Limiting Policy under customer-specific overrides."),
        ("What is the full dependency chain of {service} and which incidents cascaded through it?",
         "The dependency chain of {service} and related incident cascade information is found across runbooks and incident reports."),
        ("Compare the CSAT scores for {customer} support tickets in the last quarter with the incident frequency for their services.",
         "CSAT scores are found in support ticket records while incident frequency is documented in incident reports for the same period."),
        ("What security policy applies to {service} and who must approve changes?",
         "Security policy and change approval requirements for {service} are documented in the Acceptable Use Policy and runbooks."),
    ],
    "graph_heavy": [
        ("Who owns {service} and what other services does their team operate?",
         "The {team} team owns {service} along with other services as documented in the onboarding guides and runbooks."),
        ("What systems does {customer} use and which of them had incidents in the last 6 months?",
         "{customer} uses multiple Atlas Cloud services, and incident history for those services is documented in incident reports."),
        ("Which teams are involved in the dependency chain for {service}?",
         "Multiple teams are involved in the {service} dependency chain as documented in runbooks and architectural docs."),
        ("What is the relationship between {service} and the incidents that affected {customer}?",
         "The relationship between {service} and customer impact is documented across incident reports with customer impact sections."),
        ("Who escalated the most incidents in {region} last quarter and what services were involved?",
         "Escalation patterns are documented in incident reports across all regions."),
    ],
    "policy_sensitive": [
        ("What data can be shared with {customer} under their contract terms?",
         "Data sharing permissions are governed by the Acceptable Use Policy and individual customer contracts."),
        ("Can we retain support ticket data for {customer} beyond 2 years?",
         "Per the Data Retention Policy, support ticket data is retained for 2 years unless a customer contract specifies otherwise."),
        ("What are the compliance obligations for processing {customer} data in {region}?",
         "Compliance obligations vary by region — GDPR for EU, CCPA for California residents — as documented in the Data Retention and Privacy Policy."),
        ("Who must approve a reduction in rate limits for an enterprise customer?",
         "Rate limit reductions require approval from the service team lead and 48-hour advance notice per the Rate Limiting Policy."),
        ("What is our breach notification requirement under GDPR?",
         "GDPR requires breach notification within 72 hours as specified in the Data Retention and Privacy Policy for the EU region."),
    ],
    "reasoning": [
        ("Given the rate limiting policy and the current usage pattern of {customer}, are they at risk of service disruption?",
         "Assessment requires comparing {customer}'s usage against their contracted rate limits, documented in both the Rate Limiting Policy and customer-specific overrides."),
        ("Based on past incidents involving {service}, what is the highest-risk change we could make?",
         "Historical incident analysis for {service} identifies recurring failure modes that represent the highest risk for future changes."),
        ("What lessons from the {service} incident postmortems should inform the deployment runbook?",
         "Incident postmortems contain action items and root cause analyses that directly inform runbook improvements."),
        ("Is the current on-call rotation sufficient to cover all dependencies of {service}?",
         "On-call coverage analysis requires reviewing team assignments across all dependent services."),
    ],
}

COUNTS = {
    "simple": 150,
    "multi_hop": 120,
    "graph_heavy": 80,
    "policy_sensitive": 80,
    "reasoning": 70,
}


def fill(template: str) -> str:
    import re
    subs = {
        "service": random.choice(SERVICES),
        "customer": random.choice(CUSTOMERS),
        "region": random.choice(REGIONS),
        "team": random.choice(TEAMS),
        "person": random.choice(PEOPLE),
        "department": random.choice(DEPARTMENTS),
    }
    def replacer(m):
        key = m.group(1)
        return subs.get(key, f"{{{key}}}")
    return re.sub(r'\{(\w+)\}', replacer, template)


def generate_golden_set() -> list[dict]:
    questions = []
    for qtype, templates in TEMPLATES.items():
        count = COUNTS.get(qtype, 80)
        for i in range(count):
            q_tpl, a_tpl = random.choice(templates)
            question = fill(q_tpl)
            answer = fill(a_tpl)
            difficulty = "easy" if qtype == "simple" else ("hard" if qtype in ("reasoning", "graph_heavy") else "medium")
            questions.append({
                "id": str(uuid4()),
                "question": question,
                "ground_truth": answer,
                "question_type": qtype,
                "difficulty": difficulty,
                "expected_doc_ids": [],   # populated after ingestion
                "department_scope": [random.choice(DEPARTMENTS)],
            })

    random.shuffle(questions)
    return questions


def main():
    out_path = Path("evals/datasets/golden_set.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    questions = generate_golden_set()
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(questions, f, indent=2, ensure_ascii=False)

    type_counts = {}
    for q in questions:
        type_counts[q["question_type"]] = type_counts.get(q["question_type"], 0) + 1

    print(f"Generated {len(questions)} golden questions → {out_path}")
    for qtype, count in sorted(type_counts.items()):
        print(f"  {qtype:20s}: {count}")


if __name__ == "__main__":
    main()
