"""Reasoning Memory — the third memory layer: decision trace storage and retrieval.

Based on Neo4j's "Best Tools for Context Engineering in Agentic AI Systems" (2026):

  "Context graphs capture an agent's decision traces and how it reached a
   conclusion: the steps it planned, the tools it called, the evidence it
   used, and whether the result succeeded."

WHY THIS LAYER EXISTS
──────────────────────
Atlas Forge already has two memory layers:

  · Short-term  (memory/short_term.py)   — Redis conversation buffer.
                                            Keeps the active session coherent.
  · Long-term   (memory/long_term.py)    — Redis fact store with decay scoring.
                                            Persists domain knowledge across sessions.

What was missing is the THIRD layer described in modern context engineering:

  · Reasoning   (this file)              — A structured trace of every agent
                                           decision: what was planned, what was
                                           retrieved, what tools were called, what
                                           evidence was used, and what conclusion was
                                           reached.

Without this layer, agents are black boxes. You can see input and output but not
the path between them. That blocks:
  - Compliance audits ("explain this recommendation")
  - Debugging regressions ("why did confidence drop?")
  - Experience reuse ("a similar exception was approved last week")
  - Trust building ("here is every data source that informed this answer")

WHAT A REASONING TRACE CAPTURES
─────────────────────────────────
Each trace is a linked graph of nodes:

  [Request] ──► [Supervision] ──► [Planning]
                                      │
                                      ▼
                              [Retrieval Steps]  ──►  [Context Health]
                                      │
                                      ▼
                              [Tool Calls]
                                      │
                                      ▼
                              [Synthesis]  ──►  [Critique]  ──►  [Guardrails]
                                      │
                                      ▼
                              [Conclusion]

Every node records what happened, when it happened, what data was used,
and what was decided. The graph is serialised to JSON and persisted in Redis
so it can be queried by trace_id, conversation_id, query similarity, outcome,
and confidence band.

INTEGRATION
────────────
Add reasoning_memory_node to the LangGraph graph after memory_node::

    from memory.reasoning_memory import reasoning_memory_node

    graph.add_node("reasoning_memory", reasoning_memory_node)
    graph.add_edge("memory", "reasoning_memory")
    graph.add_edge("reasoning_memory", END)

One-shot querying::

    from memory.reasoning_memory import ReasoningMemoryStore

    store = ReasoningMemoryStore()
    traces = await store.search(query="SLA breach", top_k=5)
    trace  = await store.get_trace(trace_id)
    report = await store.audit_report(trace_id)
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import uuid4

import structlog

log = structlog.get_logger(__name__)

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
TRACE_TTL_DAYS: int = int(os.getenv("REASONING_TRACE_TTL_DAYS", "90"))
MAX_TRACES: int = int(os.getenv("REASONING_MAX_TRACES", "5000"))
TRACE_HASH_KEY = "atlas:reasoning:traces"
TRACE_INDEX_KEY = "atlas:reasoning:index"   # sorted set: score = recency


# ─── Trace Node Data Classes ──────────────────────────────────────────────────

@dataclass
class RequestNode:
    """The original user request that started this reasoning chain."""
    query: str
    conversation_id: str
    filters: dict = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: _now_iso())


@dataclass
class SupervisionNode:
    """Query classification output from the supervisor node."""
    query_type: str                    # simple | multi_hop | graph_heavy | …
    timestamp: str = field(default_factory=lambda: _now_iso())


@dataclass
class PlanningNode:
    """Sub-question decomposition produced by the planner node."""
    decomposed_queries: list[str] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: _now_iso())


@dataclass
class RetrievalStepNode:
    """A single retrieval pass: what was fetched and from where."""
    sub_query: str
    retrieval_method: str              # dense | sparse | graph | hoprag | sgrag
    chunks_returned: int
    top_chunk_ids: list[str] = field(default_factory=list)   # first 5 chunk IDs
    top_sources: list[str] = field(default_factory=list)     # first 5 source paths
    timestamp: str = field(default_factory=lambda: _now_iso())


@dataclass
class ContextHealthNode:
    """Context Manager health report summary for this trace."""
    chunks_in: int
    chunks_out: int
    total_tokens: int
    budget_status: str                 # ok | warn | exceed
    pruned_total: int
    stale_count: int
    contradiction_count: int
    is_safe: bool
    warnings: list[str] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: _now_iso())


@dataclass
class ToolCallNode:
    """A single tool invocation during the tool_agent step."""
    tool_name: str
    tool_input: dict = field(default_factory=dict)
    tool_output_summary: str = ""      # truncated for storage
    success: bool = True
    timestamp: str = field(default_factory=lambda: _now_iso())


@dataclass
class SynthesisNode:
    """The generated answer and its self-assessed confidence."""
    answer_preview: str                # first 300 chars
    confidence: float
    citation_count: int
    cited_doc_ids: list[str] = field(default_factory=list)
    used_compressed_context: bool = False
    timestamp: str = field(default_factory=lambda: _now_iso())


@dataclass
class CritiqueNode:
    """Critic evaluation of the generated answer."""
    passed: bool
    issues: list[str] = field(default_factory=list)
    retry_needed: bool = False
    confidence_adjustment: float = 0.0
    iterations_taken: int = 1
    timestamp: str = field(default_factory=lambda: _now_iso())


@dataclass
class GuardrailNode:
    """Output guardrail result."""
    passed: bool
    blocked_reason: Optional[str] = None
    timestamp: str = field(default_factory=lambda: _now_iso())


@dataclass
class ConclusionNode:
    """Terminal node: final outcome and high-level metrics."""
    final_answer_preview: str          # first 300 chars
    final_confidence: float
    cache_type: str                    # exact | semantic | miss
    latency_ms: float
    token_usage: dict = field(default_factory=dict)
    telemetry_tags: list[str] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: _now_iso())


# ─── Full Reasoning Trace ─────────────────────────────────────────────────────

@dataclass
class ReasoningTrace:
    """Complete decision trace for a single agent invocation.

    Links every step of the pipeline into a structured, auditable record.
    Can be serialised to JSON, stored in Redis, and queried by multiple keys.
    """

    trace_id: str = field(default_factory=lambda: str(uuid4()))
    created_at: str = field(default_factory=lambda: _now_iso())

    # Pipeline nodes (populated progressively as the graph runs)
    request: Optional[RequestNode] = None
    supervision: Optional[SupervisionNode] = None
    planning: Optional[PlanningNode] = None
    retrieval_steps: list[RetrievalStepNode] = field(default_factory=list)
    context_health: Optional[ContextHealthNode] = None
    tool_calls: list[ToolCallNode] = field(default_factory=list)
    synthesis: Optional[SynthesisNode] = None
    critique: Optional[CritiqueNode] = None
    guardrails: Optional[GuardrailNode] = None
    conclusion: Optional[ConclusionNode] = None

    def to_dict(self) -> dict:
        """Serialise to a plain dict safe for JSON encoding."""
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: dict) -> "ReasoningTrace":
        """Reconstruct a ReasoningTrace from a stored dict."""
        t = cls(
            trace_id=data.get("trace_id", str(uuid4())),
            created_at=data.get("created_at", _now_iso()),
        )
        if r := data.get("request"):
            t.request = RequestNode(**r)
        if s := data.get("supervision"):
            t.supervision = SupervisionNode(**s)
        if p := data.get("planning"):
            t.planning = PlanningNode(**p)
        t.retrieval_steps = [RetrievalStepNode(**s) for s in (data.get("retrieval_steps") or [])]
        if ch := data.get("context_health"):
            t.context_health = ContextHealthNode(**ch)
        t.tool_calls = [ToolCallNode(**tc) for tc in (data.get("tool_calls") or [])]
        if sy := data.get("synthesis"):
            t.synthesis = SynthesisNode(**sy)
        if cr := data.get("critique"):
            t.critique = CritiqueNode(**cr)
        if g := data.get("guardrails"):
            t.guardrails = GuardrailNode(**g)
        if co := data.get("conclusion"):
            t.conclusion = ConclusionNode(**co)
        return t

    def audit_summary(self) -> str:
        """Human-readable audit summary: what happened and why."""
        lines: list[str] = ["─── REASONING TRACE AUDIT ───"]
        if self.request:
            lines.append(f"Query    : {self.request.query[:120]}")
            lines.append(f"Session  : {self.request.conversation_id}")
            lines.append(f"Started  : {self.request.timestamp}")
        if self.supervision:
            lines.append(f"Routing  : {self.supervision.query_type}")
        if self.planning and self.planning.decomposed_queries:
            qs = ", ".join(f'"{q[:40]}"' for q in self.planning.decomposed_queries[:3])
            lines.append(f"Sub-Qs   : {qs}")
        if self.retrieval_steps:
            methods = ", ".join({s.retrieval_method for s in self.retrieval_steps})
            total_chunks = sum(s.chunks_returned for s in self.retrieval_steps)
            lines.append(f"Retrieval: {len(self.retrieval_steps)} step(s) via [{methods}], {total_chunks} chunks")
        if self.context_health:
            ch = self.context_health
            lines.append(
                f"Context  : {ch.chunks_in}→{ch.chunks_out} chunks, "
                f"{ch.total_tokens} tokens, budget={ch.budget_status}, "
                f"safe={ch.is_safe}"
            )
        if self.tool_calls:
            tools = [tc.tool_name for tc in self.tool_calls]
            lines.append(f"Tools    : {tools}")
        if self.synthesis:
            lines.append(
                f"Synthesis: confidence={self.synthesis.confidence:.2f}, "
                f"citations={self.synthesis.citation_count}"
            )
        if self.critique:
            status = "PASS" if self.critique.passed else "FAIL"
            lines.append(
                f"Critique : {status}, issues={len(self.critique.issues)}, "
                f"retries={self.critique.iterations_taken}"
            )
        if self.guardrails:
            g_status = "PASS" if self.guardrails.passed else f"BLOCKED ({self.guardrails.blocked_reason})"
            lines.append(f"Guardrail: {g_status}")
        if self.conclusion:
            co = self.conclusion
            lines.append(
                f"Outcome  : confidence={co.final_confidence:.2f}, "
                f"latency={co.latency_ms:.0f}ms, cache={co.cache_type}"
            )
        lines.append("─────────────────────────────")
        return "\n".join(lines)

    def similar_to(self, query: str) -> float:
        """Simple keyword-overlap similarity to query (used for trace search)."""
        if not self.request:
            return 0.0
        stored_words = set(self.request.query.lower().split())
        query_words = set(query.lower().split())
        if not query_words:
            return 0.0
        return len(stored_words & query_words) / len(query_words)


# ─── Trace Builder (helper for LangGraph node) ───────────────────────────────

class TraceBuilder:
    """Incrementally constructs a ReasoningTrace from AgentState fields.

    Used inside reasoning_memory_node so the conversion logic is testable
    independently of the LangGraph runtime.
    """

    @staticmethod
    def from_agent_state(state: dict) -> ReasoningTrace:
        """Build a complete ReasoningTrace from the final AgentState snapshot."""
        trace = ReasoningTrace()

        # ── Request ──────────────────────────────────────────────────────────
        trace.request = RequestNode(
            query=state.get("query", ""),
            conversation_id=state.get("conversation_id", "unknown"),
            filters=state.get("active_filters") or state.get("filters") or {},
        )

        # ── Supervision ───────────────────────────────────────────────────────
        query_type = state.get("query_type")
        if query_type:
            trace.supervision = SupervisionNode(query_type=query_type)

        # ── Planning ──────────────────────────────────────────────────────────
        decomposed = state.get("decomposed_queries")
        if decomposed:
            trace.planning = PlanningNode(decomposed_queries=list(decomposed))

        # ── Retrieval steps ───────────────────────────────────────────────────
        # Reconstruct one step per source chunk group; we approximate using
        # the retrieval method tags embedded in telemetry when available.
        retrieved = state.get("retrieved_chunks") or []
        if retrieved:
            # Group by retrieval_method field when present; fall back to single step
            groups: dict[str, list[dict]] = {}
            for chunk in retrieved:
                method = chunk.get("retrieval_method", query_type or "unknown")
                groups.setdefault(method, []).append(chunk)

            for method, group_chunks in groups.items():
                trace.retrieval_steps.append(RetrievalStepNode(
                    sub_query=state.get("query", ""),
                    retrieval_method=method,
                    chunks_returned=len(group_chunks),
                    top_chunk_ids=[
                        str(c.get("id") or c.get("chunk_id", "?"))
                        for c in group_chunks[:5]
                    ],
                    top_sources=[
                        str(c.get("metadata", {}).get("source", "?"))
                        for c in group_chunks[:5]
                    ],
                ))

        # ── Context health (from context_manager telemetry tag) ───────────────
        telemetry: list[str] = state.get("telemetry") or []
        ctx_tag = next((t for t in telemetry if t.startswith("ctx_mgr:")), None)
        if ctx_tag:
            trace.context_health = _parse_context_health_tag(ctx_tag)

        # ── Tool calls ────────────────────────────────────────────────────────
        for tc in (state.get("tool_calls") or []):
            trace.tool_calls.append(ToolCallNode(
                tool_name=tc.get("tool_name", "unknown"),
                tool_input=tc.get("tool_input", {}),
                tool_output_summary=str(tc.get("tool_output", ""))[:200],
                success=bool(tc.get("success", True)),
            ))

        # ── Synthesis ─────────────────────────────────────────────────────────
        answer = state.get("answer", "")
        citations = state.get("citations") or []
        confidence = float(state.get("confidence", 0.0))
        if answer:
            trace.synthesis = SynthesisNode(
                answer_preview=answer[:300],
                confidence=confidence,
                citation_count=len(citations),
                cited_doc_ids=[str(c.get("doc_id", "?")) for c in citations[:10]],
                used_compressed_context=bool(state.get("compressed_context")),
            )

        # ── Critique ──────────────────────────────────────────────────────────
        critique = state.get("critique") or {}
        if critique:
            trace.critique = CritiqueNode(
                passed=bool(critique.get("passed", True)),
                issues=list(critique.get("issues") or []),
                retry_needed=bool(critique.get("retry_needed", False)),
                confidence_adjustment=float(critique.get("confidence_adjustment", 0.0)),
                iterations_taken=int(state.get("iteration_count", 1)),
            )

        # ── Guardrails ────────────────────────────────────────────────────────
        guardrail = state.get("guardrail_result") or {}
        if guardrail:
            trace.guardrails = GuardrailNode(
                passed=bool(guardrail.get("passed", True)),
                blocked_reason=guardrail.get("blocked_reason"),
            )

        # ── Conclusion ────────────────────────────────────────────────────────
        token_usage = state.get("token_usage") or {}
        trace.conclusion = ConclusionNode(
            final_answer_preview=answer[:300],
            final_confidence=confidence,
            cache_type=state.get("cache_type", "miss"),
            latency_ms=float(state.get("latency_ms", 0.0)),
            token_usage=token_usage,
            telemetry_tags=telemetry,
        )

        return trace


# ─── Reasoning Memory Store ───────────────────────────────────────────────────

class ReasoningMemoryStore:
    """Persists and queries ReasoningTrace objects in Redis.

    Index structure:
      TRACE_HASH_KEY  — Redis hash: trace_id → JSON blob
      TRACE_INDEX_KEY — Redis sorted set: trace_id → unix timestamp (for recency order)

    All reads and writes are async via redis.asyncio.
    Falls back gracefully (no-op with a warning) when Redis is unavailable.
    """

    def __init__(self) -> None:
        self._client = None

    @property
    def client(self):
        if self._client is None:
            import redis.asyncio as aioredis
            self._client = aioredis.from_url(REDIS_URL, decode_responses=True)
        return self._client

    # ── Write ─────────────────────────────────────────────────────────────────

    async def store(self, trace: ReasoningTrace) -> str:
        """Persist a trace and return its trace_id.

        Oldest traces are evicted when MAX_TRACES is exceeded.
        """
        try:
            payload = trace.to_json()
            score = _unix_now()

            await self.client.hset(TRACE_HASH_KEY, trace.trace_id, payload)
            await self.client.zadd(TRACE_INDEX_KEY, {trace.trace_id: score})

            # Evict oldest traces when over the hard limit
            count = await self.client.hlen(TRACE_HASH_KEY)
            if count > MAX_TRACES:
                oldest_ids = await self.client.zrange(
                    TRACE_INDEX_KEY, 0, count - MAX_TRACES - 1
                )
                if oldest_ids:
                    await self.client.hdel(TRACE_HASH_KEY, *oldest_ids)
                    await self.client.zrem(TRACE_INDEX_KEY, *oldest_ids)

            log.info(
                "reasoning_memory.stored",
                trace_id=trace.trace_id,
                query_preview=(trace.request.query[:60] if trace.request else ""),
            )
            return trace.trace_id

        except Exception as exc:
            log.warning("reasoning_memory.store_failed", error=str(exc))
            return trace.trace_id

    # ── Read ──────────────────────────────────────────────────────────────────

    async def get_trace(self, trace_id: str) -> Optional[ReasoningTrace]:
        """Retrieve a single trace by its ID."""
        try:
            raw = await self.client.hget(TRACE_HASH_KEY, trace_id)
            if not raw:
                return None
            return ReasoningTrace.from_dict(json.loads(raw))
        except Exception as exc:
            log.warning("reasoning_memory.get_failed", trace_id=trace_id, error=str(exc))
            return None

    async def get_recent(self, top_k: int = 20) -> list[ReasoningTrace]:
        """Return the most recently created traces."""
        try:
            ids = await self.client.zrevrange(TRACE_INDEX_KEY, 0, top_k - 1)
            if not ids:
                return []
            raws = await self.client.hmget(TRACE_HASH_KEY, *ids)
            traces = []
            for raw in raws:
                if raw:
                    try:
                        traces.append(ReasoningTrace.from_dict(json.loads(raw)))
                    except (json.JSONDecodeError, TypeError):
                        continue
            return traces
        except Exception as exc:
            log.warning("reasoning_memory.get_recent_failed", error=str(exc))
            return []

    async def search(
        self,
        query: str,
        top_k: int = 5,
        min_similarity: float = 0.2,
        min_confidence: float = 0.0,
    ) -> list[ReasoningTrace]:
        """Find traces whose stored query is similar to the search query.

        Uses keyword overlap similarity (no embedding needed). Results are
        ranked by similarity × confidence so high-quality, relevant traces
        surface first.

        Args:
            query:          The search string.
            top_k:          Maximum traces to return.
            min_similarity: Minimum keyword overlap score (0–1).
            min_confidence: Only return traces whose final confidence >= this.
        """
        try:
            # Fetch a recent window to search over (scanning all is expensive)
            pool = await self.get_recent(top_k=min(MAX_TRACES, 500))
            scored: list[tuple[float, ReasoningTrace]] = []
            for trace in pool:
                sim = trace.similar_to(query)
                if sim < min_similarity:
                    continue
                conf = trace.conclusion.final_confidence if trace.conclusion else 0.0
                if conf < min_confidence:
                    continue
                scored.append((sim * (0.5 + 0.5 * conf), trace))
            scored.sort(key=lambda x: x[0], reverse=True)
            return [t for _, t in scored[:top_k]]
        except Exception as exc:
            log.warning("reasoning_memory.search_failed", error=str(exc))
            return []

    async def search_by_outcome(
        self,
        passed_only: bool = True,
        cache_type: Optional[str] = None,
        top_k: int = 20,
    ) -> list[ReasoningTrace]:
        """Filter traces by outcome characteristics.

        Args:
            passed_only: When True, only return traces that passed both
                         critique and guardrails.
            cache_type:  Filter by cache_type ("exact", "semantic", "miss").
            top_k:       Maximum results.
        """
        pool = await self.get_recent(top_k=min(MAX_TRACES, 500))
        results = []
        for trace in pool:
            if passed_only:
                critique_ok = trace.critique is None or trace.critique.passed
                guardrail_ok = trace.guardrails is None or trace.guardrails.passed
                if not (critique_ok and guardrail_ok):
                    continue
            if cache_type and trace.conclusion:
                if trace.conclusion.cache_type != cache_type:
                    continue
            results.append(trace)
            if len(results) >= top_k:
                break
        return results

    # ── Audit / Reporting ─────────────────────────────────────────────────────

    async def audit_report(self, trace_id: str) -> str:
        """Return a plain-text audit report for a single trace.

        Suitable for compliance reviews, debugging sessions, and
        explaining an AI decision to a stakeholder.
        """
        trace = await self.get_trace(trace_id)
        if not trace:
            return f"No trace found for trace_id={trace_id}"
        return trace.audit_summary()

    async def stats(self) -> dict[str, Any]:
        """High-level statistics across all stored traces."""
        try:
            total = await self.client.hlen(TRACE_HASH_KEY)
            recent = await self.get_recent(top_k=100)

            confidences = [
                t.conclusion.final_confidence
                for t in recent
                if t.conclusion
            ]
            critique_pass_rate = (
                sum(1 for t in recent if t.critique and t.critique.passed) /
                max(len([t for t in recent if t.critique]), 1)
            )
            guardrail_pass_rate = (
                sum(1 for t in recent if t.guardrails and t.guardrails.passed) /
                max(len([t for t in recent if t.guardrails]), 1)
            )
            avg_confidence = sum(confidences) / max(len(confidences), 1)
            cache_hits = sum(
                1 for t in recent
                if t.conclusion and t.conclusion.cache_type != "miss"
            )

            return {
                "total_traces": total,
                "sample_size": len(recent),
                "avg_confidence": round(avg_confidence, 3),
                "critique_pass_rate": round(critique_pass_rate, 3),
                "guardrail_pass_rate": round(guardrail_pass_rate, 3),
                "cache_hit_rate": round(cache_hits / max(len(recent), 1), 3),
            }
        except Exception as exc:
            log.warning("reasoning_memory.stats_failed", error=str(exc))
            return {}

    async def find_similar_decisions(
        self,
        query: str,
        top_k: int = 3,
        passed_only: bool = True,
    ) -> list[dict]:
        """Find past decisions similar to the current query.

        Returns lightweight summaries (not full traces) for injection
        into the synthesizer context as "prior art" examples — closing the
        loop between long-term learning and short-term context.

        This is the mechanism Neo4j's article describes:
        "An agent may surface a prior case where a similar exception was
        approved, making it reusable for similar cases."
        """
        traces = await self.search(query, top_k=top_k * 2, min_similarity=0.3)
        summaries = []
        for trace in traces:
            if passed_only:
                critique_ok = trace.critique is None or trace.critique.passed
                guardrail_ok = trace.guardrails is None or trace.guardrails.passed
                if not (critique_ok and guardrail_ok):
                    continue
            if not trace.request or not trace.conclusion:
                continue
            summaries.append({
                "trace_id": trace.trace_id,
                "prior_query": trace.request.query[:120],
                "prior_answer": trace.conclusion.final_answer_preview[:200],
                "confidence": trace.conclusion.final_confidence,
                "retrieval_methods": [s.retrieval_method for s in trace.retrieval_steps],
                "cache_type": trace.conclusion.cache_type,
                "created_at": trace.created_at,
            })
            if len(summaries) >= top_k:
                break
        return summaries


# ─── LangGraph Node ───────────────────────────────────────────────────────────

async def reasoning_memory_node(state: dict) -> dict:
    """LangGraph node — builds and persists a full reasoning trace.

    Add this node AFTER memory_node (which handles short- and long-term memory)
    so it captures the complete final AgentState including memory updates::

        from memory.reasoning_memory import reasoning_memory_node

        graph.add_node("reasoning_memory", reasoning_memory_node)
        graph.add_edge("memory", "reasoning_memory")
        graph.add_edge("reasoning_memory", END)

    Reads:  full AgentState snapshot (all fields)
    Writes: telemetry tag with trace_id appended
    """
    try:
        trace = TraceBuilder.from_agent_state(state)
        store = ReasoningMemoryStore()
        trace_id = await store.store(trace)
        log.info(
            "reasoning_memory.node_complete",
            trace_id=trace_id,
            conversation_id=state.get("conversation_id"),
        )
        return {"telemetry": [f"reasoning_trace:{trace_id}"]}
    except Exception as exc:
        log.warning("reasoning_memory.node_failed", error=str(exc))
        return {}


# ─── Convenience Functions ────────────────────────────────────────────────────

async def get_prior_decisions(query: str, top_k: int = 3) -> list[dict]:
    """Retrieve past similar decisions for injection into synthesizer context.

    Surfaces the "experience reuse" benefit described in the Neo4j article:
    agents can reference prior approved exceptions, prior successful plans,
    or prior high-confidence answers when handling similar new queries.

    Example use in synthesizer_node::

        from memory.reasoning_memory import get_prior_decisions

        prior = await get_prior_decisions(query, top_k=2)
        if prior:
            prior_block = "\\n".join(
                f"Prior case: {p['prior_query']} → {p['prior_answer']}"
                for p in prior
            )
            context_str = prior_block + "\\n\\n---\\n\\n" + context_str
    """
    store = ReasoningMemoryStore()
    return await store.find_similar_decisions(query, top_k=top_k)


async def audit_decision(trace_id: str) -> str:
    """One-shot compliance audit for a single past decision."""
    store = ReasoningMemoryStore()
    return await store.audit_report(trace_id)


# ─── Internal Helpers ─────────────────────────────────────────────────────────

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _unix_now() -> float:
    return datetime.now(timezone.utc).timestamp()


def _parse_context_health_tag(tag: str) -> Optional[ContextHealthNode]:
    """Parse the compact telemetry tag emitted by core/context_manager.py.

    Tag format:
        ctx_mgr:in=N,out=M,tokens=T,budget=STATUS,pruned=P,stale=S,clashes=C,safe=BOOL
    """
    try:
        # Strip the 'ctx_mgr:' prefix and parse key=value pairs
        body = tag.split(":", 1)[1]
        parts = dict(kv.split("=") for kv in body.split(",") if "=" in kv)
        return ContextHealthNode(
            chunks_in=int(parts.get("in", 0)),
            chunks_out=int(parts.get("out", 0)),
            total_tokens=int(parts.get("tokens", 0)),
            budget_status=parts.get("budget", "unknown"),
            pruned_total=int(parts.get("pruned", 0)),
            stale_count=int(parts.get("stale", 0)),
            contradiction_count=int(parts.get("clashes", 0)),
            is_safe=parts.get("safe", "True").lower() == "true",
        )
    except Exception:
        return None
