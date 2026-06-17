"""SG-RAG (StepChain) Retriever — global analytic decomposition.

Algorithm:
  Decompose: Ask the LLM to break the query into ≤3 focused sub-questions.
  Embed & Retrieve: Run dense_search concurrently for all sub-questions.
  Merge: Deduplicate results; earlier sub-questions' results appear first.

Best used for global-analytic queries that require synthesising information
across many documents (e.g. "Summarise all incidents from Q3 2025").

System prompt is loaded from prompts/sgrag_decompose.md and hot-reloads on
file change. LLM is resolved at runtime from environment via get_llm().
"""

from __future__ import annotations

import asyncio

import structlog
from langchain_core.messages import HumanMessage, SystemMessage

from core.llm_factory import get_llm
from core.prompt_loader import load_prompt
from rag.retrieval.dense import dense_search

log = structlog.get_logger(__name__)


async def _decompose_query(query: str) -> list[str]:
    """Decompose a global-analytic query into sub-questions."""
    try:
        llm = get_llm(temperature=0.0, fast=True)
        result = await llm.ainvoke([
            SystemMessage(content=load_prompt("sgrag_decompose")),
            HumanMessage(content=query),
        ])
        sub_qs = [q.strip() for q in result.content.strip().split("\n") if q.strip()]
        sub_qs = sub_qs[:3]
        if not sub_qs:
            sub_qs = [query]
        log.debug("sgrag.decomposed", original=query[:60], sub_questions=sub_qs)
        return sub_qs
    except Exception as exc:
        log.warning("sgrag.decompose_failed", error=str(exc))
        return [query]


async def sgrag_search(
    query: str,
    top_k: int = 10,
    filters: dict | None = None,
) -> list[dict]:
    """StepChain decomposition retrieval.

    Args:
        query: The global/analytic question to answer.
        top_k: Final number of results to return.
        filters: Optional payload filters passed to all sub-queries.

    Returns:
        Deduplicated list of hit dicts with source_branch="sg_rag".
    """
    sub_qs = await _decompose_query(query)

    per_sub_k = max(top_k // len(sub_qs), 3)
    tasks = [dense_search(q, top_k=per_sub_k, filters=filters) for q in sub_qs]
    all_results: list[list[dict]] = await asyncio.gather(*tasks, return_exceptions=False)

    seen: set[str] = set()
    merged: list[dict] = []
    for hits in all_results:
        for hit in hits:
            hid = hit["id"]
            if hid not in seen:
                seen.add(hid)
                merged.append({**hit, "source_branch": "sg_rag"})

    log.debug(
        "sgrag_search.done",
        query=query[:60],
        sub_questions=len(sub_qs),
        merged=len(merged),
    )
    return merged[:top_k]
