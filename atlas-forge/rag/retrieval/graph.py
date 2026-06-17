"""Neo4j GraphRAG retriever — entity traversal and multi-hop reasoning."""

from __future__ import annotations

import os
from typing import Any

import structlog

log = structlog.get_logger(__name__)

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "atlas_forge_secret")


class GraphRetriever:
    """Retrieve relevant graph context from Neo4j for a given set of entities."""

    def __init__(self):
        self._driver = None

    @property
    def driver(self):
        if self._driver is None:
            from neo4j import GraphDatabase
            self._driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
        return self._driver

    async def search(
        self,
        entities: list[dict],
        query: str,
        max_hops: int = 2,
        top_k: int = 50,
    ) -> list[dict]:
        """Run multi-hop graph traversal starting from extracted entities.

        Args:
            entities: List of {"name": ..., "type": ...} dicts from entity extraction.
            query: Original question for relevance scoring.
            max_hops: Maximum traversal depth.
            top_k: Maximum number of nodes to return.

        Returns:
            List of node context dicts.
        """
        import asyncio

        def _sync_search():
            results = []
            with self.driver.session() as session:
                for entity in entities[:5]:   # cap to avoid cartesian explosion
                    name = entity.get("name", "")
                    e_type = entity.get("type", "")

                    # Fuzzy entity match + neighbourhood expansion
                    cypher = f"""
                    MATCH (start:Entity)
                    WHERE toLower(start.name) CONTAINS toLower($name)
                    {f"AND start.type = $type" if e_type else ""}
                    CALL {{
                        WITH start
                        MATCH path = (start)-[*1..{max_hops}]-(neighbor)
                        RETURN neighbor, length(path) as hops
                        ORDER BY hops ASC
                        LIMIT {top_k // max(1, len(entities))}
                    }}
                    RETURN
                        start.id as start_id,
                        start.name as start_name,
                        start.type as start_type,
                        start.description as start_desc,
                        collect(DISTINCT {{
                            id: neighbor.id,
                            name: neighbor.name,
                            type: neighbor.type,
                            description: neighbor.description
                        }}) as neighbors
                    LIMIT 1
                    """
                    params = {"name": name}
                    if e_type:
                        params["type"] = e_type

                    try:
                        records = session.run(cypher, **params).data()
                        for record in records:
                            results.append({
                                "entity": {
                                    "id": record.get("start_id"),
                                    "name": record.get("start_name"),
                                    "type": record.get("start_type"),
                                    "description": record.get("start_desc"),
                                },
                                "neighbors": record.get("neighbors", []),
                                "source_branch": "graph",
                                "score": 1.0,
                            })
                    except Exception as exc:
                        log.warning("graph_retriever.cypher_failed", error=str(exc))

            return results

        try:
            loop = asyncio.get_running_loop()
            results = await loop.run_in_executor(None, _sync_search)
            log.info("graph_retriever.results", entities=len(entities), nodes=len(results))
            return results
        except Exception as exc:
            log.warning("graph_retriever.failed", error=str(exc))
            return []

    async def text_to_cypher(self, question: str) -> list[dict]:
        """Generate and run a Cypher query from natural language.

        Uses the factory LLM to translate the question into Cypher, then
        executes it against the local Neo4j instance.
        """
        try:
            from core.llm_factory import get_llm
            from langchain_core.messages import HumanMessage, SystemMessage

            llm = get_llm(temperature=0.0, fast=True)
            result = await llm.ainvoke([
                SystemMessage(content=(
                    "You are a Neo4j Cypher expert. Convert the user's question "
                    "into a valid Cypher READ query for an enterprise knowledge graph. "
                    "Nodes have label :Entity with properties: id, name, type, description. "
                    "Relationships include: RELATES_TO, DEPENDS_ON, CAUSED_BY, OWNED_BY. "
                    "Return ONLY the Cypher query, no explanation."
                )),
                HumanMessage(content=question),
            ])
            cypher = result.content.strip()

            import asyncio

            def _run_cypher():
                with self.driver.session() as session:
                    records = session.run(cypher).data()
                    return [{"content": str(r), "source_branch": "graph", "score": 1.0}
                            for r in records]

            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(None, _run_cypher)
        except Exception as exc:
            log.warning("graph_retriever.text2cypher_failed", error=str(exc))
            return []
