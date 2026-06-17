"""HopRAG Retriever — 2-hop dense retrieval for structured queries.

Algorithm:
  Hop 1: Retrieve top-3 chunks for the original query.
  Bridge: Ask the LLM what follow-up question would help answer the query
          given the Hop 1 context.
  Hop 2: Retrieve top-k chunks for the bridge question.
  Merge: Deduplicate Hop 1 + Hop 2 results; Hop 1 chunks appear first.

System prompt for bridge question generation is loaded from
prompts/hoprag_bridge.md and hot-reloads on file change.
LLM is resolved at runtime from environment via get_llm().
"""

from __future__ import annotations

import structlog
from langchain_core.messages import HumanMessage, SystemMessage

from core.llm_factory import get_llm
from core.prompt_loader import load_prompt
from rag.retrieval.dense import dense_search

log = structlog.get_logger(__name__)


async def _generate_bridge_question(query: str, context_snippets: list[str]) -> str:
    """Ask the LLM to generate a bridging sub-question."""
    try:
        ctx = "\n\n".join(s[:300] for s in context_snippets[:3])
        llm = get_llm(temperature=0.0, fast=True)
        result = await llm.ainvoke([
            SystemMessage(content=load_prompt("hoprag_bridge")),
            HumanMessage(content=f"Original question: {query}\n\nContext:\n{ctx}"),
        ])
        bridge = result.content.strip()
        log.debug("hoprag.bridge_question", bridge=bridge[:100])
        return bridge
    except Exception as exc:
        log.warning("hoprag.bridge_failed", error=str(exc))
        return query


async def hoprag_search(
    query: str,
    top_k: int = 10,
    filters: dict | None = None,
) -> list[dict]:
    """2-hop dense retrieval.

    Args:
        query: The user's question.
        top_k: Final number of results to return.
        filters: Optional payload filters passed to both hops.

    Returns:
        Deduplicated list of hit dicts with source_branch="hop_rag".
        Hop-1 results appear before Hop-2 results.
    """
    hop1_hits = await dense_search(query, top_k=3, filters=filters)

    context_snippets = [h["content"] for h in hop1_hits]
    bridge_question = await _generate_bridge_question(query, context_snippets)

    hop2_hits = await dense_search(bridge_question, top_k=top_k, filters=filters)

    seen: set[str] = set()
    merged: list[dict] = []
    for hit in hop1_hits + hop2_hits:
        hid = hit["id"]
        if hid not in seen:
            seen.add(hid)
            hit = {**hit, "source_branch": "hop_rag"}
            merged.append(hit)

    log.debug(
        "hoprag_search.done",
        query=query[:60],
        hop1=len(hop1_hits),
        hop2=len(hop2_hits),
        merged=len(merged),
    )
    return merged[:top_k]
