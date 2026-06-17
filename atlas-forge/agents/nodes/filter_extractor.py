"""Metadata Filter Extractor node.

Analyses the user's query to extract structured metadata filters that constrain
the subsequent retrieval step to relevant document subsets.

Examples:
  "show me all engineering incidents"  →  {department: "engineering", source: "incident"}
  "find the auth service runbook"      →  {source: "runbook"}
  "what did Alice write about billing" →  {author: "Alice", department: "finance"}
  "how does the API work"              →  {} (no filters — broad query)

The extracted filters are stored in state["metadata_filters"] and merged with any
user-provided filters (state["filters"]) by the retriever node.

System prompt is loaded from prompts/filter_extractor.md and hot-reloads on
file change. LLM is resolved from environment via get_llm().
"""

from __future__ import annotations

import structlog
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import JsonOutputParser

from agents.state import AgentState
from core.llm_factory import get_llm
from core.prompt_loader import load_prompt

log = structlog.get_logger(__name__)

# Fields the extractor is allowed to produce (validated at merge time)
_VALID_FILTER_KEYS = {"department", "source", "author", "tags"}

_VALID_DEPARTMENTS = {
    "engineering", "support", "sales", "finance", "legal", "security",
}
_VALID_SOURCES = {
    "wiki", "incident", "ticket", "runbook", "policy", "product_doc",
}


def _build_prompt() -> ChatPromptTemplate:
    return ChatPromptTemplate.from_messages([
        ("system", load_prompt("filter_extractor")),
        ("human", "{query}"),
    ])


def _validate_filters(raw: dict) -> dict:
    """Validate and sanitise LLM-extracted filter values.

    Drops unknown keys and invalid enum values so only trusted, indexable
    filter terms reach the vector stores.
    """
    cleaned: dict = {}

    dept = raw.get("department")
    if dept and str(dept).lower() in _VALID_DEPARTMENTS:
        cleaned["department"] = str(dept).lower()

    src = raw.get("source")
    if src and str(src).lower() in _VALID_SOURCES:
        cleaned["source"] = str(src).lower()

    author = raw.get("author")
    if author and isinstance(author, str) and author.strip():
        cleaned["author"] = author.strip()

    tags = raw.get("tags")
    if tags and isinstance(tags, list):
        valid_tags = [str(t).strip() for t in tags if str(t).strip()]
        if valid_tags:
            cleaned["tags"] = valid_tags

    return cleaned


async def filter_extractor_node(state: AgentState) -> dict:
    """Extract metadata filters from the query via LLM and store in state.

    Merges the extracted filters with any user-supplied filters that arrived
    via the API request.  User-supplied filters take priority (they are not
    overwritten by LLM inference).

    Returns a partial state update with:
        metadata_filters — LLM-extracted filters (may be empty dict)
        active_filters   — merged: user filters + LLM filters (user wins on conflict)
    """
    query = state["query"]
    user_filters: dict = state.get("filters") or {}

    log.info("filter_extractor.start", query=query[:100])

    llm_filters: dict = {}
    try:
        llm = get_llm(temperature=0, fast=True)
        chain = _build_prompt() | llm | JsonOutputParser()
        raw = await chain.ainvoke({"query": query})

        has_filters = bool(raw.get("has_filters", False))
        if has_filters:
            llm_filters = _validate_filters(raw)
    except Exception as exc:
        log.warning("filter_extractor.failed", error=str(exc))

    # Merge: LLM filters as base, user-supplied filters override
    active_filters: dict = {**llm_filters, **user_filters}

    log.info(
        "filter_extractor.done",
        llm_filters=llm_filters,
        user_filters=user_filters,
        active_filters=active_filters,
    )

    return {
        "metadata_filters": llm_filters,
        "active_filters": active_filters,
        "telemetry": [f"filters:{len(active_filters)}"] if active_filters else ["filters:none"],
    }
