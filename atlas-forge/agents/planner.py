"""Planner Agent node.

Decomposes a complex query into ordered sub-questions that the retriever
will resolve independently, then fuse into a final answer.

System prompt is loaded from prompts/planner.md and hot-reloads on file change.
"""

from __future__ import annotations

import structlog
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import JsonOutputParser

from agents.state import AgentState
from core.llm_factory import get_llm
from core.prompt_loader import load_prompt

log = structlog.get_logger(__name__)


def _build_prompt() -> ChatPromptTemplate:
    return ChatPromptTemplate.from_messages([
        ("system", load_prompt("planner")),
        ("human", "Original question: {query}"),
    ])


async def planner_node(state: AgentState) -> dict:
    """Decompose a complex query into sub-questions."""
    query = state["query"]

    log.info("planner.decomposing", query=query[:100])

    try:
        llm = get_llm(temperature=0, fast=True)
        chain = _build_prompt() | llm | JsonOutputParser()
        result = await chain.ainvoke({"query": query})
        sub_questions = result.get("sub_questions", [query])
        if not sub_questions:
            sub_questions = [query]
    except Exception as exc:
        log.warning("planner.decomposition_failed", error=str(exc))
        sub_questions = [query]

    log.info("planner.decomposed", count=len(sub_questions))

    return {"decomposed_queries": sub_questions}
