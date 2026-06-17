"""Graph Agent node.

Handles graph-heavy queries by:
1. Extracting entities from the query
2. Running Cypher traversals in Neo4j
3. Returning structured graph context for fusion with vector results

System prompt is loaded from prompts/graph_agent_entity.md and hot-reloads on file change.
"""

from __future__ import annotations

import structlog
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import JsonOutputParser

from agents.state import AgentState
from core.llm_factory import get_llm
from core.prompt_loader import load_prompt
from rag.retrieval.graph import GraphRetriever

log = structlog.get_logger(__name__)


def _build_prompt() -> ChatPromptTemplate:
    return ChatPromptTemplate.from_messages([
        ("system", load_prompt("graph_agent_entity")),
        ("human", "{query}"),
    ])


async def graph_agent_node(state: AgentState) -> dict:
    """Extract entities and run Neo4j graph traversals."""
    query = state["query"]
    log.info("graph_agent.start", query=query[:100])

    entities = []
    try:
        llm = get_llm(temperature=0, fast=True)
        chain = _build_prompt() | llm | JsonOutputParser()
        result = await chain.ainvoke({"query": query})
        entities = result.get("entities", [])
    except Exception as exc:
        log.warning("graph_agent.entity_extraction_failed", error=str(exc))

    graph_context = []
    if entities:
        try:
            retriever = GraphRetriever()
            graph_context = await retriever.search(
                entities=entities,
                query=query,
                max_hops=2,
                top_k=50,
            )
        except Exception as exc:
            log.warning("graph_agent.traversal_failed", error=str(exc))

    log.info("graph_agent.done", entities=len(entities), context_nodes=len(graph_context))
    return {"graph_context": graph_context, "decomposed_queries": [query]}
