"""Graph data loader — converts nodes.json and edges.json into Entity/Edge objects.

Dataset layout:
  datasets/graph/nodes.json  →  [{id, type, properties: {name, ...}}]
  datasets/graph/edges.json  →  [{source, type, target}]  (may contain null-source entries)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import structlog

from rag.schemas import Edge, Entity, EntityType, RelationType

log = structlog.get_logger(__name__)

# ── Type allowlists ────────────────────────────────────────────────────────────

_VALID_ENTITY_TYPES: set[str] = {
    "Person", "Team", "System", "API", "Customer", "Incident", "Service",
}

# Map actual dataset edge types → valid RelationType values
_EDGE_TYPE_MAP: dict[str, RelationType] = {
    "MEMBER_OF":  "RELATED_TO",   # Person → Team membership
    "DEPENDS_ON": "DEPENDS_ON",
    "OWNS":       "OWNS",
    "OWNED_BY":   "RELATED_TO",   # inverse of OWNS; preserve direction, map to RELATED_TO
    "USES":       "RELATED_TO",   # Customer → Service usage
    "AFFECTED_BY": "AFFECTED",
    "CAUSED":     "CAUSED",
    "RESOLVED":   "RESOLVED",
    "ESCALATED_TO": "ESCALATED_TO",
    "CREATED":    "CREATED",
    "AFFECTED":   "AFFECTED",
}


def _coerce_entity_type(raw_type: Any) -> EntityType:
    """Return a valid EntityType, falling back to 'System' for unknowns."""
    if isinstance(raw_type, str) and raw_type in _VALID_ENTITY_TYPES:
        return raw_type  # type: ignore[return-value]
    return "System"


def _coerce_relation_type(raw_type: Any) -> RelationType:
    """Return a valid RelationType, falling back to 'RELATED_TO' for unknowns."""
    if isinstance(raw_type, str):
        mapped = _EDGE_TYPE_MAP.get(raw_type)
        if mapped:
            return mapped
    return "RELATED_TO"


# ── Loaders ────────────────────────────────────────────────────────────────────

def load_nodes(path: Path) -> list[Entity]:
    """Load nodes.json and return a deduplicated list of Entity objects.

    Expected JSON shape per entry:
      {
        "id": "EMP-0001",
        "type": "Person",
        "properties": {"name": "Alice", "department": "Engineering", ...}
      }
    """
    with open(path, encoding="utf-8") as f:
        raw_nodes: list[Any] = json.load(f)

    seen_ids: set[str] = set()
    entities: list[Entity] = []
    skipped = 0

    for item in raw_nodes:
        if not isinstance(item, dict):
            skipped += 1
            continue

        node_id = item.get("id")
        if not node_id:
            skipped += 1
            continue

        if node_id in seen_ids:
            continue
        seen_ids.add(node_id)

        props: dict[str, Any] = item.get("properties") or {}
        name = props.get("name") or node_id
        entity_type = _coerce_entity_type(item.get("type"))

        # Build a human-readable description from available properties
        desc_parts: list[str] = []
        for key in ("department", "team", "email", "role", "status", "description"):
            if props.get(key):
                desc_parts.append(f"{key}: {props[key]}")
        description = "; ".join(desc_parts)

        # Strip nulls and keep remaining props as attributes
        attributes = {k: v for k, v in props.items() if v is not None}

        entities.append(
            Entity(
                id=str(node_id),
                type=entity_type,
                name=str(name),
                description=description,
                attributes=attributes,
            )
        )

    log.info("graph_loader.nodes_loaded", total=len(entities), skipped=skipped)
    return entities


def load_edges(path: Path) -> list[Edge]:
    """Load edges.json and return a list of Edge objects.

    Expected JSON shape per entry:
      {"source": "EMP-0001", "type": "MEMBER_OF", "target": "TEAM-PLATFORM_ENGINEERING"}

    Entries where source or target is null/missing are silently filtered out.
    """
    with open(path, encoding="utf-8") as f:
        raw_edges: list[Any] = json.load(f)

    edges: list[Edge] = []
    skipped = 0

    for item in raw_edges:
        if not isinstance(item, dict):
            skipped += 1
            continue

        source = item.get("source")
        target = item.get("target")
        rel_raw = item.get("type")

        if not source or not target:
            skipped += 1
            continue

        relation = _coerce_relation_type(rel_raw)

        edges.append(
            Edge(
                source_id=str(source),
                target_id=str(target),
                relation=relation,
                metadata={"original_type": rel_raw} if rel_raw else {},
            )
        )

    log.info("graph_loader.edges_loaded", total=len(edges), skipped=skipped)
    return edges


def load_graph_data(datasets_dir: Path) -> tuple[list[Entity], list[Edge]]:
    """Load both graph files and return (entities, edges).

    Paths:
      <datasets_dir>/graph/nodes.json
      <datasets_dir>/graph/edges.json
    """
    graph_dir = Path(datasets_dir) / "graph"
    nodes_path = graph_dir / "nodes.json"
    edges_path = graph_dir / "edges.json"

    nodes: list[Entity] = []
    edges: list[Edge] = []

    if nodes_path.exists():
        nodes = load_nodes(nodes_path)
    else:
        log.warning("graph_loader.nodes_not_found", path=str(nodes_path))

    if edges_path.exists():
        edges = load_edges(edges_path)
    else:
        log.warning("graph_loader.edges_not_found", path=str(edges_path))

    return nodes, edges
