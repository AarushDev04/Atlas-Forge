"""LangGraph shared state schema for the Atlas Forge agent graph.

All agent nodes read from and write to this TypedDict.
LangGraph uses it to route messages and persist state between steps.
"""

from __future__ import annotations

from operator import add
from typing import Annotated, Any, Optional
from typing_extensions import TypedDict

from langgraph.graph.message import add_messages


# ─── Supporting Types ─────────────────────────────────────────────────────────

class CritiqueResult(TypedDict):
    passed: bool
    issues: list[str]
    retry_needed: bool
    confidence_adjustment: float


class GuardrailResult(TypedDict):
    passed: bool
    blocked_reason: str | None          # None when passed
    sanitized_query: str | None         # PII-scrubbed version if applicable


class ToolCall(TypedDict):
    tool_name: str
    tool_input: dict[str, Any]
    tool_output: Any
    success: bool


# ─── Primary Agent State ──────────────────────────────────────────────────────

class AgentState(TypedDict):
    """Shared state that flows through every node in the LangGraph graph.

    LangGraph serialises this between checkpoints so long-running sessions
    can be resumed.  The ``messages`` field uses the built-in ``add_messages``
    reducer so that conversation turns accumulate instead of overwriting.
    """

    # ── Input ────────────────────────────────────────────────────────────────
    query: str
    conversation_id: str
    messages: Annotated[list[dict], add_messages]

    # ── User-supplied metadata filters (from API request) ────────────────────
    # e.g. {"department": "engineering", "source": "incident"}
    # These arrive from the client and are merged with LLM-extracted filters.
    filters: Optional[dict]

    # ── Cache (ported from RAG-System-Max) ───────────────────────────────────
    cache_hit: bool                     # True when exact/semantic cache hit
    cache_type: str                     # "exact" | "semantic" | "miss"

    # ── Routing ──────────────────────────────────────────────────────────────
    query_type: str                     # "simple" | "multi_hop" | "graph_heavy"
                                        # | "policy_sensitive" | "tool_required"
                                        # | "latency_sensitive" | "global_analytic"
    decomposed_queries: list[str]       # planner output — sub-questions

    # ── Metadata Filtering ───────────────────────────────────────────────────
    # metadata_filters: filters extracted by the LLM from the query text
    #   e.g. "show engineering incidents" → {"department":"engineering","source":"incident"}
    # active_filters: merged dict (user filters override LLM-extracted filters)
    #   passed to all retrieval functions
    metadata_filters: Optional[dict]
    active_filters: Optional[dict]

    # ── Retrieval ────────────────────────────────────────────────────────────
    retrieved_chunks: list[dict]        # raw union from all retrieval branches
    graph_context: list[dict]           # Neo4j traversal results
    fused_chunks: list[dict]            # after RRF/DBSF fusion
    reranked_chunks: list[dict]         # final top-k after cross-encoder

    # ── Compression (CLaRa — ported from RAG-System-Max) ────────────────────
    raw_context: Optional[str]          # formatted context before compression
    compressed_context: Optional[str]   # CLaRa-compressed context (≈25% size)

    # ── Tool Use ─────────────────────────────────────────────────────────────
    tool_calls: list[ToolCall]          # history of tool invocations this turn

    # ── Generation ───────────────────────────────────────────────────────────
    answer: str
    citations: list[dict]               # list[Citation] serialised as dicts
    confidence: float                   # 0.0–1.0 synthesiser self-score

    # ── Quality Control ──────────────────────────────────────────────────────
    critique: CritiqueResult
    guardrail_result: GuardrailResult

    # ── Loop Control ─────────────────────────────────────────────────────────
    iteration_count: int                # incremented on each retrieval retry

    # ── Context Health (written by context_watch_node) ────────────────────────
    # Set to False when the context manager detects an unsafe context window
    # (empty context, excessive contradictions, critical budget breach).
    # The conditional edge after context_watch routes unsafe contexts directly
    # to safe_fallback, bypassing synthesis entirely.
    context_safe: bool

    # ── Observability ────────────────────────────────────────────────────────
    trace_id: str | None                # Langfuse trace id
    latency_ms: float                   # total elapsed time
    token_usage: dict[str, int]         # {"prompt": n, "completion": n}

    # ── Pipeline telemetry (ported from RAG-System-Max) ──────────────────────
    # Annotated[list, add] makes LangGraph merge by concatenation so every
    # node appends its own tags without overwriting other nodes' entries.
    # e.g. ["cache:miss", "retrieved:12", "compression:ratio=0.24", ...]
    telemetry: Annotated[list[str], add]


# ─── Routing Helpers ─────────────────────────────────────────────────────────

def route_after_cache(state: AgentState) -> str:
    """Conditional edge after cache_check: short-circuit on hit."""
    return "responder" if state.get("cache_hit", False) else "supervisor"


def should_retry(state: AgentState) -> str:
    """Conditional edge: decide whether the critic triggers a retry or finishes."""
    critique = state.get("critique", {})
    iteration = state.get("iteration_count", 0)

    if critique.get("retry_needed") and iteration < 3:
        return "retry"
    return "continue"


def route_by_query_type(state: AgentState) -> str:
    """Conditional edge after the query router node."""
    qtype = state.get("query_type", "simple")
    routing = {
        "simple": "retriever",
        "multi_hop": "planner",
        "graph_heavy": "graph_agent",
        "policy_sensitive": "planner",
        "tool_required": "tool_agent",
        "latency_sensitive": "retriever",  # SelfQuery path — direct to retriever
        "global_analytic": "retriever",    # SG-RAG path — direct to retriever
    }
    return routing.get(qtype, "retriever")


def guardrail_gate(state: AgentState) -> str:
    """Conditional edge after the guardrail node."""
    if state.get("guardrail_result", {}).get("passed", True):
        return "pass"
    return "fail"


def route_after_context_watch(state: AgentState) -> str:
    """Conditional edge after context_watch_node.

    Routes to safe_fallback when the context manager declares the context
    window unsafe (empty context, excessive contradictions, hard budget
    breach).  All other cases continue to synthesis.
    """
    return "synthesizer" if state.get("context_safe", True) else "safe_fallback"
