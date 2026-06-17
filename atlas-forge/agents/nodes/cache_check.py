"""Cache check and cache store nodes for the LangGraph pipeline.

Two nodes:
  cache_check_node — runs before supervisor; short-circuits on exact/semantic hit.
  cache_store_node — runs after responder; persists the final answer to cache.

Both nodes append to the ``telemetry`` list in AgentState using the
Annotated[list[str], add] reducer so entries from all nodes accumulate.
"""

from __future__ import annotations

import structlog

from agents.state import AgentState
from cache.service import get_cache_service

log = structlog.get_logger(__name__)


async def cache_check_node(state: AgentState) -> dict:
    """Check exact and semantic caches before running the full pipeline.

    On a hit, writes the cached answer into state and sets cache_hit=True
    so the conditional edge ``route_after_cache`` can short-circuit to the
    responder node, skipping supervisor → retriever → synthesizer entirely.

    On a miss, returns only cache_hit=False and a telemetry tag so the
    pipeline continues normally to supervisor.
    """
    query = state["query"]
    cache = get_cache_service()

    answer, cache_type = await cache.check(query)

    if answer:
        log.info("cache_check.hit", cache_type=cache_type, query=query[:80])
        return {
            "cache_hit": True,
            "cache_type": cache_type,
            "answer": answer,
            "citations": [],
            "confidence": 1.0,
            "telemetry": [f"cache:{cache_type}"],
        }

    log.debug("cache_check.miss", query=query[:80])
    return {
        "cache_hit": False,
        "cache_type": "miss",
        "telemetry": ["cache:miss"],
    }


async def cache_store_node(state: AgentState) -> dict:
    """Persist the final answer to both cache layers.

    Only stores when:
    - The answer is non-empty.
    - This was NOT a cache hit (no point caching what we just read).

    Appends a telemetry tag indicating whether storage occurred.
    """
    answer = state.get("answer", "")
    cache_hit = state.get("cache_hit", False)

    if answer and answer.strip() and not cache_hit:
        cache = get_cache_service()
        await cache.store(state["query"], answer)
        log.debug("cache_store.stored", query=state["query"][:80])
        return {"telemetry": ["cache:stored"]}

    return {"telemetry": ["cache:store_skipped"]}
