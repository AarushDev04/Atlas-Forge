"""Supervisor / Query Router node.

Classifies the incoming query into one of seven types so the graph can
route it to the correct specialist agent.

System prompt is loaded from prompts/supervisor_router.md and hot-reloads
on every call when the file changes.
"""

from __future__ import annotations

import time
import uuid

import structlog
from langchain_core.prompts import ChatPromptTemplate

from agents.state import AgentState
from core.llm_factory import get_llm
from core.prompt_loader import load_prompt

log = structlog.get_logger(__name__)

_VALID_TYPES = {
    "simple", "multi_hop", "graph_heavy", "policy_sensitive",
    "tool_required", "latency_sensitive", "global_analytic",
}


def _build_prompt() -> ChatPromptTemplate:
    return ChatPromptTemplate.from_messages([
        ("system", load_prompt("supervisor_router")),
        ("human", "{query}"),
    ])


async def supervisor_node(state: AgentState) -> dict:
    """Classify the query and initialise trace metadata."""
    query = state["query"]
    conversation_id = state.get("conversation_id") or str(uuid.uuid4())
    trace_id = str(uuid.uuid4())
    start = time.time()

    log.info("supervisor.routing", query=query[:100], conversation_id=conversation_id)

    try:
        llm = get_llm(temperature=0, fast=True)
        chain = _build_prompt() | llm
        result = await chain.ainvoke({"query": query})
        raw = result.content.strip().lower()
        query_type = raw if raw in _VALID_TYPES else "simple"
    except Exception as exc:
        log.warning("supervisor.routing_failed", error=str(exc))
        query_type = "simple"

    elapsed = (time.time() - start) * 1000
    log.info("supervisor.routed", query_type=query_type, latency_ms=elapsed)

    return {
        "query_type": query_type,
        "conversation_id": conversation_id,
        "trace_id": trace_id,
        "iteration_count": 0,
        "tool_calls": [],
        "decomposed_queries": [],
        "retrieved_chunks": [],
        "graph_context": [],
        "fused_chunks": [],
        "reranked_chunks": [],
        "citations": [],
        "token_usage": {},
        "telemetry": [f"classify:{query_type}"],
    }
