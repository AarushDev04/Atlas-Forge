"""Canonical data models for Atlas Forge.

Every subsystem (ingestion, retrieval, agents, evals) imports from here.
Pydantic v2 is used throughout.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


# ─── Enumerations ────────────────────────────────────────────────────────────

SourceType = Literal[
    "wiki",
    "incident",
    "ticket",
    "runbook",
    "policy",
    "product_doc",
]

DepartmentType = Literal[
    "engineering",
    "support",
    "sales",
    "finance",
    "legal",
    "security",
]

EntityType = Literal[
    "Person",
    "Team",
    "System",
    "API",
    "Customer",
    "Incident",
    "Service",
]

RelationType = Literal[
    "OWNS",
    "CAUSED",
    "AFFECTED",
    "DEPENDS_ON",
    "RELATED_TO",
    "CREATED",
    "RESOLVED",
    "ESCALATED_TO",
]

QueryType = Literal[
    "simple",
    "multi_hop",
    "graph_heavy",
    "policy_sensitive",
    "tool_required",
    "latency_sensitive",
    "global_analytic",
]

ChunkStrategy = Literal[
    "fixed",
    "recursive",
    "semantic",
    "agentic",
]


# ─── Document Layer ───────────────────────────────────────────────────────────

class Document(BaseModel):
    """A raw source document before chunking."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    source: SourceType
    department: DepartmentType
    title: str
    content: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    version: int = 1
    trust_score: float = Field(
        default=0.8,
        ge=0.0,
        le=1.0,
        description="Source reliability score; drives metadata filter priority",
    )
    tags: list[str] = Field(default_factory=list)
    author: str | None = None
    url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Chunk(BaseModel):
    """A document chunk ready for indexing.

    Holds both the dense embedding and the sparse SPLADE vector
    so a single object can be written to Qdrant's hybrid index.
    """

    id: str = Field(default_factory=lambda: str(uuid4()))
    doc_id: str
    content: str
    chunk_index: int
    chunk_strategy: ChunkStrategy = "recursive"
    embedding: list[float] = Field(default_factory=list, description="Dense vector (bge-large-en)")
    sparse_vector: dict[int, float] = Field(
        default_factory=dict,
        description="SPLADE token-id → weight mapping for Qdrant sparse index",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Passthrough payload: department, date, version, source_type, trust_score",
    )

    @property
    def token_count(self) -> int:
        return len(self.content.split())


# ─── Knowledge Graph Layer ────────────────────────────────────────────────────

class Entity(BaseModel):
    """A node in the Neo4j knowledge graph."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    type: EntityType
    name: str
    description: str = ""
    attributes: dict[str, Any] = Field(default_factory=dict)
    source_doc_ids: list[str] = Field(default_factory=list)
    embedding: list[float] = Field(default_factory=list)


class Edge(BaseModel):
    """A directed edge in the Neo4j knowledge graph."""

    source_id: str
    target_id: str
    relation: RelationType
    weight: float = Field(default=1.0, ge=0.0, le=1.0)
    evidence_doc_ids: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


# ─── Retrieval Layer ──────────────────────────────────────────────────────────

class RetrievedChunk(BaseModel):
    """A chunk returned from any retrieval branch, with provenance."""

    chunk: Chunk
    score: float
    source_branch: Literal["dense", "sparse", "graph", "metadata"]
    rank: int = 0


class Citation(BaseModel):
    """A single cited source in the agent's answer."""

    doc_id: str
    chunk_id: str
    title: str
    source: SourceType
    department: str
    excerpt: str
    score: float
    url: str | None = None


# ─── Eval Layer ───────────────────────────────────────────────────────────────

class GoldenQuestion(BaseModel):
    """One entry in the golden evaluation dataset."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    question: str
    ground_truth: str
    expected_doc_ids: list[str] = Field(default_factory=list)
    question_type: QueryType = "simple"
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    department_scope: list[DepartmentType] = Field(default_factory=list)


class EvalResult(BaseModel):
    """Scores for a single evaluated query."""

    question_id: str
    question: str
    generated_answer: str
    ground_truth: str
    faithfulness: float = 0.0
    answer_relevancy: float = 0.0
    context_precision: float = 0.0
    context_recall: float = 0.0
    hallucination_score: float = 0.0
    recall_at_k: float = 0.0
    mrr: float = 0.0
    latency_ms: float = 0.0
    token_cost: float = 0.0
    run_id: str = Field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# ─── Feedback Layer ───────────────────────────────────────────────────────────

class UserFeedback(BaseModel):
    """Human thumbs up/down signal from the chat UI."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    conversation_id: str
    question: str
    answer: str
    rating: Literal["up", "down"]
    comment: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
