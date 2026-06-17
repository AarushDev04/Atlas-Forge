"""Full compiled LangGraph StateGraph for Atlas Forge.

Wires together all agent nodes with conditional edges for:
- Cache short-circuit (exact/semantic hit → responder, skip entire pipeline)
- Query-type-based routing (supervisor → planner/retriever/graph_agent/tool_agent)
- CLaRa compression (retriever → compress → context_watch → synthesizer)
- Context health gate (context_watch → synthesizer | safe_fallback)
- Retrieval retry loop (critic → retriever, max 3 iterations)
- Guardrail gate (guardrails → responder | safe_fallback)
- Cache persistence (responder → cache_store → memory → reasoning_memory → END)

Orchestration flow (happy path, no cache hit):
  START → cache_check → supervisor → filter_extractor → retriever
        → compress → context_watch → synthesizer → critic
        → guardrails → responder → cache_store → memory → reasoning_memory → END

Short-circuit path (cache hit):
  START → cache_check → responder → cache_store → memory → reasoning_memory → END

Unsafe-context path (context health gate fails):
  ... → compress → context_watch → safe_fallback → END

Output-guardrail path (output safety fails):
  ... → guardrails → safe_fallback → END

PRODUCTION CHECKPOINTER:
  The default MemorySaver is in-process only (lost on restart).
  For production, inject a persistent checkpointer via build_graph():

      from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
      checkpointer = await AsyncPostgresSaver.from_conn_string(DB_URL)
      graph = build_graph(checkpointer=checkpointer)

  Or via the LANGGRAPH_CHECKPOINTER_TYPE env var (see build_graph docstring).
"""

from __future__ import annotations

import os

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from agents.state import (
    AgentState,
    guardrail_gate,
    route_after_cache,
    route_after_context_watch,
    route_by_query_type,
    should_retry,
)
from agents.supervisor import supervisor_node
from agents.planner import planner_node
from agents.retriever import retriever_node
from agents.critic import critic_node
from agents.memory_agent import memory_node
from agents.nodes.graph_agent import graph_agent_node
from agents.nodes.tool_agent import tool_agent_node
from agents.nodes.synthesizer import synthesizer_node
from agents.nodes.guardrails import guardrails_node
from agents.nodes.responder import responder_node
from agents.nodes.safe_fallback import safe_fallback_node
from agents.nodes.cache_check import cache_check_node, cache_store_node
from agents.nodes.compressor import compress_node
from agents.nodes.filter_extractor import filter_extractor_node
from core.context_manager import context_watch_node
from memory.reasoning_memory import reasoning_memory_node

import structlog

log = structlog.get_logger(__name__)


def _build_checkpointer():
    """Build the appropriate LangGraph checkpointer from environment.

    LANGGRAPH_CHECKPOINTER_TYPE:
      memory   — in-process MemorySaver (default; not suitable for prod)
      redis    — AsyncRedisSaver (requires langgraph-checkpoint-redis)
      postgres — AsyncPostgresSaver (requires langgraph-checkpoint-postgres)
    """
    cp_type = os.getenv("LANGGRAPH_CHECKPOINTER_TYPE", "memory").lower()

    if cp_type == "redis":
        try:
            from langgraph.checkpoint.redis.aio import AsyncRedisSaver  # type: ignore
            redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
            log.info("graph.checkpointer_redis", url=redis_url)
            return AsyncRedisSaver.from_conn_string(redis_url)
        except ImportError:
            log.warning(
                "graph.checkpointer_redis_unavailable",
                hint="pip install langgraph-checkpoint-redis",
            )

    if cp_type == "postgres":
        try:
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver  # type: ignore
            pg_url = os.getenv("DATABASE_URL", "")
            if pg_url:
                log.info("graph.checkpointer_postgres")
                return AsyncPostgresSaver.from_conn_string(pg_url)
            log.warning("graph.checkpointer_postgres_no_url", hint="Set DATABASE_URL")
        except ImportError:
            log.warning(
                "graph.checkpointer_postgres_unavailable",
                hint="pip install langgraph-checkpoint-postgres",
            )

    log.warning(
        "graph.checkpointer_memory",
        note="Using in-process MemorySaver — set LANGGRAPH_CHECKPOINTER_TYPE=redis|postgres for production",
    )
    return MemorySaver()


def build_graph(checkpointer=None) -> StateGraph:
    """Construct and compile the full Atlas Forge agent graph.

    New nodes vs previous version:
      cache_check      — inserted at START; short-circuits on cache hit
      compress         — CLaRa compression between retriever and context_watch
      context_watch    — context health gate; unsafe context → safe_fallback
      cache_store      — persists answer after responder
      reasoning_memory — stores full decision trace to Redis after memory

    Args:
        checkpointer: LangGraph checkpointer for persistence.
                      None → reads LANGGRAPH_CHECKPOINTER_TYPE from env.

    Returns:
        Compiled StateGraph ready to invoke.
    """
    builder = StateGraph(AgentState)

    # ── Register all nodes ────────────────────────────────────────────────────
    # Cache layer
    builder.add_node("cache_check", cache_check_node)
    builder.add_node("cache_store", cache_store_node)

    # Orchestration
    builder.add_node("supervisor", supervisor_node)
    # filter_extractor runs after supervisor — extracts metadata filters from
    # the query text and merges them with user-supplied filters so all
    # downstream retrieval nodes can narrow searches to relevant document subsets.
    builder.add_node("filter_extractor", filter_extractor_node)
    builder.add_node("planner", planner_node)
    builder.add_node("retriever", retriever_node)
    builder.add_node("graph_agent", graph_agent_node)
    builder.add_node("tool_agent", tool_agent_node)

    # Compression + context health gate
    builder.add_node("compress", compress_node)
    builder.add_node("context_watch", context_watch_node)   # NEW

    # Generation & quality
    builder.add_node("synthesizer", synthesizer_node)
    builder.add_node("critic", critic_node)
    builder.add_node("guardrails", guardrails_node)
    builder.add_node("responder", responder_node)
    builder.add_node("safe_fallback", safe_fallback_node)

    # Memory layers
    builder.add_node("memory", memory_node)
    builder.add_node("reasoning_memory", reasoning_memory_node)   # NEW

    # ── Entry: cache check (short-circuit on hit) ─────────────────────────────
    builder.add_edge(START, "cache_check")
    builder.add_conditional_edges(
        "cache_check",
        route_after_cache,
        {
            "responder": "responder",   # cache hit — skip pipeline
            "supervisor": "supervisor", # cache miss — full pipeline
        },
    )

    # ── Supervisor → filter_extractor → routing ───────────────────────────────
    builder.add_edge("supervisor", "filter_extractor")
    builder.add_conditional_edges(
        "filter_extractor",
        route_by_query_type,
        {
            "retriever": "retriever",
            "planner": "planner",
            "graph_agent": "graph_agent",
            "tool_agent": "tool_agent",
        },
    )

    # ── Planner → retriever (after query decomposition) ───────────────────────
    builder.add_edge("planner", "retriever")

    # ── Graph agent → retriever (Neo4j context → hybrid retrieval) ────────────
    builder.add_edge("graph_agent", "retriever")

    # ── Retriever → compress → context_watch → (safe: synthesizer | unsafe: safe_fallback)
    # CLaRa compression sits between retrieval and the context health gate.
    # context_watch enforces relevance pruning, deduplication, token budget,
    # staleness annotation, and contradiction detection before synthesis.
    # tool_agent skips retrieval, compression, and context health — it feeds
    # its own structured output directly to the synthesizer.
    builder.add_edge("retriever", "compress")
    builder.add_edge("compress", "context_watch")
    builder.add_conditional_edges(
        "context_watch",
        route_after_context_watch,
        {
            "synthesizer": "synthesizer",
            "safe_fallback": "safe_fallback",
        },
    )

    # ── Tool agent → synthesizer (bypasses retriever + compress + context_watch)
    builder.add_edge("tool_agent", "synthesizer")

    # ── Synthesizer → critic ──────────────────────────────────────────────────
    builder.add_edge("synthesizer", "critic")

    # ── Critic: retry (back to retriever) or continue to guardrails ───────────
    builder.add_conditional_edges(
        "critic",
        should_retry,
        {
            "retry": "retriever",
            "continue": "guardrails",
        },
    )

    # ── Guardrail gate ────────────────────────────────────────────────────────
    builder.add_conditional_edges(
        "guardrails",
        guardrail_gate,
        {
            "pass": "responder",
            "fail": "safe_fallback",
        },
    )

    # ── Responder → cache_store → memory → reasoning_memory → END ─────────────
    # cache_store persists the answer only when cache_hit=False.
    # reasoning_memory records the full decision trace for auditability.
    builder.add_edge("responder", "cache_store")
    builder.add_edge("cache_store", "memory")
    builder.add_edge("memory", "reasoning_memory")
    builder.add_edge("reasoning_memory", END)

    # Blocked paths skip caching/memory and terminate immediately.
    builder.add_edge("safe_fallback", END)

    # ── Compile with optional checkpointer ───────────────────────────────────
    cp = checkpointer if checkpointer is not None else _build_checkpointer()
    return builder.compile(checkpointer=cp)


# ── Module-level compiled graph (import this in API handlers) ─────────────────
graph = build_graph()
