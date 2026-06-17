"""Neo4j indexer — knowledge graph for GraphRAG."""

from __future__ import annotations

import os
from pathlib import Path

import structlog

from rag.schemas import Entity, Edge

log = structlog.get_logger(__name__)

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "atlas_forge_secret")

# Cypher labels cannot be parameterised — only allow known types to prevent injection.
_ALLOWED_LABELS: frozenset[str] = frozenset(
    {"Person", "Team", "System", "API", "Customer", "Incident", "Service"}
)

# Cypher constraint setup
CONSTRAINTS = [
    "CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (e:Entity) REQUIRE e.id IS UNIQUE",
    "CREATE INDEX entity_name IF NOT EXISTS FOR (e:Entity) ON (e.name)",
    "CREATE INDEX entity_type IF NOT EXISTS FOR (e:Entity) ON (e.type)",
]


def _safe_label(entity_type: str) -> str:
    """Return an allowlisted Cypher label; falls back to 'Entity'."""
    return entity_type if entity_type in _ALLOWED_LABELS else "Entity"


class Neo4jIndexer:
    """Write entities and edges to Neo4j."""

    def __init__(self):
        self._driver = None

    @property
    def driver(self):
        if self._driver is None:
            from neo4j import GraphDatabase
            self._driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
        return self._driver

    async def ensure_constraints(self) -> None:
        import asyncio

        def _sync():
            with self.driver.session() as session:
                for constraint in CONSTRAINTS:
                    try:
                        session.run(constraint)
                    except Exception:
                        pass  # Constraint already exists

        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _sync)

    async def upsert_entities(self, entities: list[Entity]) -> None:
        """Upsert entities using a safe string-interpolated label (allowlist-guarded).

        Cypher does not support parameterised labels, so we inject the label as a
        literal string after checking it against _ALLOWED_LABELS.
        """
        import asyncio

        def _sync():
            with self.driver.session() as session:
                for entity in entities:
                    label = _safe_label(entity.type)
                    # Props dict carries everything from Entity.attributes plus core fields.
                    props = {
                        "name": entity.name,
                        "type": entity.type,
                        "description": entity.description,
                        **entity.attributes,
                    }
                    session.run(
                        f"""
                        MERGE (e:Entity:{label} {{id: $id}})
                        SET e += $props
                        """,
                        id=entity.id,
                        props=props,
                    )

        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _sync)
        log.info("neo4j.entities_upserted", count=len(entities))

    async def upsert_edges(self, edges: list[Edge]) -> None:
        import asyncio

        def _sync():
            with self.driver.session() as session:
                for edge in edges:
                    session.run(
                        f"""
                        MATCH (a:Entity {{id: $src}}), (b:Entity {{id: $tgt}})
                        MERGE (a)-[r:{edge.relation}]->(b)
                        SET r.weight = $weight,
                            r.evidence_doc_ids = $evidence
                        """,
                        src=edge.source_id,
                        tgt=edge.target_id,
                        weight=edge.weight,
                        evidence=edge.evidence_doc_ids,
                    )

        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _sync)
        log.info("neo4j.edges_upserted", count=len(edges))

    def close(self):
        if self._driver:
            self._driver.close()


async def load_and_index_graph(datasets_dir: Path) -> dict[str, int]:
    """Convenience function: load graph data from disk then upsert into Neo4j.

    Returns a dict with keys ``neo4j_entities`` and ``neo4j_edges``.
    """
    from rag.ingestion.graph_loader import load_graph_data

    nodes, edges = load_graph_data(datasets_dir)
    indexer = Neo4jIndexer()
    try:
        await indexer.ensure_constraints()
        await indexer.upsert_entities(nodes)
        await indexer.upsert_edges(edges)
    finally:
        indexer.close()

    return {"neo4j_entities": len(nodes), "neo4j_edges": len(edges)}
