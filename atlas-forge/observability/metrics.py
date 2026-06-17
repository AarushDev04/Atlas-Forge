"""Prometheus metrics for Atlas Forge.

Exposes a /metrics endpoint at PROMETHEUS_PORT (default 8002).
Tracks:
- query_total: total queries processed
- query_latency_seconds: histogram of end-to-end latency
- retrieval_hits_total: per-branch retrieval hit counts
- guardrail_blocks_total: blocked queries by reason
- token_usage_total: cumulative token counts
- eval_score: gauge for latest eval run scores
"""

from __future__ import annotations

import os

from prometheus_client import (
    Counter,
    Gauge,
    Histogram,
    start_http_server,
    REGISTRY,
)

PROMETHEUS_PORT = int(os.getenv("PROMETHEUS_PORT", "8002"))

# ── Counters ─────────────────────────────────────────────────────────────────
query_total = Counter(
    "atlas_query_total",
    "Total number of queries processed",
    ["query_type", "status"],
)

retrieval_hits_total = Counter(
    "atlas_retrieval_hits_total",
    "Total retrieval hits by branch",
    ["branch"],   # dense | sparse | graph
)

guardrail_blocks_total = Counter(
    "atlas_guardrail_blocks_total",
    "Queries blocked by guardrails",
    ["reason"],   # pii | jailbreak | toxicity | hallucination | schema
)

token_usage_total = Counter(
    "atlas_token_usage_total",
    "Total tokens consumed",
    ["type"],   # prompt | completion
)

feedback_total = Counter(
    "atlas_feedback_total",
    "Human feedback events",
    ["rating"],   # up | down
)

# ── Histograms ────────────────────────────────────────────────────────────────
query_latency_seconds = Histogram(
    "atlas_query_latency_seconds",
    "End-to-end query latency",
    ["query_type"],
    buckets=[0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0],
)

retrieval_latency_seconds = Histogram(
    "atlas_retrieval_latency_seconds",
    "Retrieval step latency",
    ["branch"],
    buckets=[0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0],
)

# ── Gauges ────────────────────────────────────────────────────────────────────
eval_score_gauge = Gauge(
    "atlas_eval_score",
    "Latest evaluation run scores",
    ["metric"],   # faithfulness | recall_at_10 | mrr | etc.
)

active_queries_gauge = Gauge(
    "atlas_active_queries",
    "Number of queries currently being processed",
)


def start_metrics_server() -> None:
    """Start the Prometheus HTTP metrics server."""
    try:
        start_http_server(PROMETHEUS_PORT)
        import structlog
        structlog.get_logger(__name__).info(
            "prometheus.server_started", port=PROMETHEUS_PORT
        )
    except Exception as exc:
        import structlog
        structlog.get_logger(__name__).warning(
            "prometheus.server_failed", error=str(exc)
        )


def record_query(query_type: str, status: str, latency_s: float) -> None:
    query_total.labels(query_type=query_type, status=status).inc()
    query_latency_seconds.labels(query_type=query_type).observe(latency_s)


def record_retrieval(branch: str, count: int, latency_s: float) -> None:
    retrieval_hits_total.labels(branch=branch).inc(count)
    retrieval_latency_seconds.labels(branch=branch).observe(latency_s)


def record_guardrail_block(reason: str) -> None:
    guardrail_blocks_total.labels(reason=reason).inc()


def record_tokens(prompt_tokens: int, completion_tokens: int) -> None:
    token_usage_total.labels(type="prompt").inc(prompt_tokens)
    token_usage_total.labels(type="completion").inc(completion_tokens)


def update_eval_scores(scores: dict[str, float]) -> None:
    for metric, value in scores.items():
        eval_score_gauge.labels(metric=metric).set(value)
