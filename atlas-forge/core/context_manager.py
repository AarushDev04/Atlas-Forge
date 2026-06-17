"""Context Manager — real-time watchdog against context window bloating and hallucination.

Drawn from enterprise context management research (2026):
  · DataHub: "Context Management Strategies That Actually Scale"
  · Dataiku: "Context Engineering: Building AI Systems That Scale"
  · Production real-time RAG systems handling 100k+ document updates/day

THREE FAILURE MODES GUARDED AGAINST
────────────────────────────────────
1. Context Bloat      — flooding the window with low-relevance or duplicate content.
                        Degrades accuracy via the "lost-in-the-middle" effect and
                        drives up inference cost. Guard: relevance pruning, dedup,
                        token budget enforcement.

2. Context Poisoning  — errors introduced early in a multi-step pipeline propagate
                        forward; every downstream step reasons on a flawed premise.
                        Guard: pre-synthesis health gate; unsafe contexts are
                        annotated before reaching the synthesizer.

3. Context Clash      — contradictory facts coexisting silently in the same window;
                        the model picks a side arbitrarily, producing confident but
                        wrong answers. Guard: numeric + boolean contradiction
                        detection with severity classification.

WHAT THIS MODULE DOES
──────────────────────
· Token-budget enforcement   — soft warn at CONTEXT_TOKEN_SOFT_LIMIT,
                               hard prune at CONTEXT_TOKEN_HARD_LIMIT.
                               Lowest-scoring chunks are dropped first.
· Relevance gating           — chunks below CONTEXT_RELEVANCE_THRESHOLD are removed
                               before synthesis so the model is not distracted.
· Near-duplicate removal     — Jaccard fingerprint comparison strips re-stated
                               passages that waste the attention budget.
· Staleness detection        — chunks older than CONTEXT_STALENESS_TTL_HOURS are
                               flagged; the synthesizer sees an explicit warning.
· Contradiction detection    — lightweight heuristics (numeric disagreement, boolean
                               polarity flips) surface conflicting chunk pairs.
· Provenance tracking        — each surviving chunk carries a ProvenanceRecord
                               (source, retrieval method, age, relevance score)
                               that the critic and compliance team can audit.
· ContextHealthReport        — structured audit summary emitted as a telemetry tag
                               and returned to callers for full observability.

INTEGRATION POINTS
───────────────────
Standalone::

    from core.context_manager import get_context_manager

    mgr = get_context_manager()
    safe_context, report = mgr.format_safe_context(reranked_chunks, query)
    if not report.is_safe:
        # Route to safe_fallback node
        ...

LangGraph (insert between compress_node and synthesizer_node in agents/graph.py)::

    from core.context_manager import context_watch_node

    graph.add_node("context_watch", context_watch_node)
    graph.add_edge("compress", "context_watch")
    graph.add_edge("context_watch", "synthesizer")

One-shot convenience::

    from core.context_manager import assess_context_health

    safe_chunks, report = assess_context_health(chunks, query="What is the SLA?")
    print(report.to_telemetry_tag())
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

import structlog

log = structlog.get_logger(__name__)


# ─── Environment-driven configuration ─────────────────────────────────────────
# Every limit is tunable via environment variables — no code changes needed.

# Estimated token counts at which the manager warns (soft) or force-prunes (hard).
TOKEN_SOFT_LIMIT: int = int(os.getenv("CONTEXT_TOKEN_SOFT_LIMIT", "6000"))
TOKEN_HARD_LIMIT: int = int(os.getenv("CONTEXT_TOKEN_HARD_LIMIT", "12000"))

# Chunks whose relevance score falls below this fraction are stripped before synthesis.
RELEVANCE_THRESHOLD: float = float(os.getenv("CONTEXT_RELEVANCE_THRESHOLD", "0.15"))

# Chunks whose creation/ingestion timestamp is older than this many hours are stale.
STALENESS_TTL_HOURS: float = float(os.getenv("CONTEXT_STALENESS_TTL_HOURS", "168"))

# Two chunks are near-duplicates when Jaccard keyword similarity exceeds this value.
DEDUP_THRESHOLD: float = float(os.getenv("CONTEXT_DEDUP_THRESHOLD", "0.82"))

# Hard cap on the number of chunks passed to the synthesizer (regardless of budget).
MAX_CHUNKS: int = int(os.getenv("CONTEXT_MAX_CHUNKS", "20"))

# When >= this many contradictions are found, context is marked unsafe.
CONTRADICTION_UNSAFE_AT: int = int(os.getenv("CONTEXT_CONTRADICTION_UNSAFE_AT", "3"))

# Average BPE tokenisation rate for English prose (words → tokens multiplier).
_TPW: float = 1.33

# Boolean polarity word sets used for contradiction detection.
_BOOL_POSITIVE: frozenset[str] = frozenset({
    "enabled", "active", "allowed", "up", "running", "success", "passed",
    "true", "yes", "open", "available", "connected", "healthy", "online",
    "approved", "compliant", "secure", "valid", "reachable", "deployed",
})
_BOOL_NEGATIVE: frozenset[str] = frozenset({
    "disabled", "inactive", "denied", "down", "stopped", "failure", "failed",
    "false", "no", "closed", "unavailable", "disconnected", "unhealthy", "offline",
    "rejected", "non-compliant", "insecure", "invalid", "unreachable", "undeployed",
})

# Captures '<label> is/was/= <number><unit>' patterns for numeric contradiction detection.
_NUM_RE: re.Pattern = re.compile(
    r"([\w][\w\s]{1,25}?)"            # label  (up to ~5 words)
    r"\s*(?:is|was|are|were|:|=)\s*"   # copula / assignment
    r"([\d]+(?:\.\d+)?)"              # numeric value
    r"\s*(%|ms|s|k|m|gb|mb|kb)?",    # optional unit
    re.IGNORECASE,
)

# ISO-8601 date format strings tried in order when parsing metadata timestamps.
_ISO_FMTS: tuple[str, ...] = (
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d",
)


# ─── Data Classes ─────────────────────────────────────────────────────────────

@dataclass
class ProvenanceRecord:
    """Lineage record for a single chunk that survived context pruning.

    Answers the compliance question: "Where did this context come from,
    and when was it created?"
    """

    chunk_id: str
    doc_id: str
    source: str
    retrieval_method: str
    relevance_score: float
    ingested_at: Optional[str] = None
    age_hours: Optional[float] = None
    is_stale: bool = False

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "source": self.source,
            "retrieval_method": self.retrieval_method,
            "relevance_score": round(self.relevance_score, 4),
            "ingested_at": self.ingested_at,
            "age_hours": round(self.age_hours, 1) if self.age_hours is not None else None,
            "is_stale": self.is_stale,
        }


@dataclass
class ContradictionFlag:
    """A pair of chunks that likely contain contradictory claims.

    Contradictions are the leading cause of confident-but-wrong answers
    (context clash failure mode).
    """

    chunk_a_idx: int
    chunk_b_idx: int
    reason: str
    severity: str  # "warning" | "critical"

    def to_dict(self) -> dict:
        return {
            "chunk_a_idx": self.chunk_a_idx,
            "chunk_b_idx": self.chunk_b_idx,
            "reason": self.reason,
            "severity": self.severity,
        }


@dataclass
class ContextHealthReport:
    """Full audit of the context window at a given pipeline stage.

    Emitted as a structured telemetry tag and returned to the caller so
    every pruning and safety decision is observable and auditable.
    """

    total_tokens: int
    budget_status: str       # "ok" | "warn" | "exceed"
    chunk_count_in: int      # chunks received before pruning
    chunk_count_out: int     # chunks that survived all pruning stages
    pruned_relevance: int    # removed for low relevance score
    pruned_duplicate: int    # removed as near-duplicates
    pruned_budget: int       # removed to fit inside token hard limit
    stale_count: int         # chunks that are older than STALENESS_TTL_HOURS
    contradictions: list[ContradictionFlag] = field(default_factory=list)
    provenance: list[ProvenanceRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    is_safe: bool = True     # False signals that synthesis should be blocked

    def to_telemetry_tag(self) -> str:
        """Compact one-line tag compatible with AgentState's telemetry list."""
        total_pruned = self.pruned_relevance + self.pruned_duplicate + self.pruned_budget
        return (
            f"ctx_mgr:"
            f"in={self.chunk_count_in},"
            f"out={self.chunk_count_out},"
            f"tokens={self.total_tokens},"
            f"budget={self.budget_status},"
            f"pruned={total_pruned},"
            f"stale={self.stale_count},"
            f"clashes={len(self.contradictions)},"
            f"safe={self.is_safe}"
        )

    def to_dict(self) -> dict:
        return {
            "total_tokens": self.total_tokens,
            "budget_status": self.budget_status,
            "chunk_count_in": self.chunk_count_in,
            "chunk_count_out": self.chunk_count_out,
            "pruned_relevance": self.pruned_relevance,
            "pruned_duplicate": self.pruned_duplicate,
            "pruned_budget": self.pruned_budget,
            "stale_count": self.stale_count,
            "contradictions": [c.to_dict() for c in self.contradictions],
            "warnings": self.warnings,
            "is_safe": self.is_safe,
        }

    def summary(self) -> str:
        """Human-readable one-paragraph health summary for logs and debug UIs."""
        parts = [
            f"Context health: {self.chunk_count_in} chunks in → "
            f"{self.chunk_count_out} out "
            f"({self.total_tokens:,} tokens, budget={self.budget_status}).",
        ]
        if self.pruned_relevance:
            parts.append(f"Pruned {self.pruned_relevance} low-relevance chunk(s).")
        if self.pruned_duplicate:
            parts.append(f"Removed {self.pruned_duplicate} near-duplicate(s).")
        if self.pruned_budget:
            parts.append(f"Dropped {self.pruned_budget} chunk(s) to fit token budget.")
        if self.stale_count:
            parts.append(f"⚠ {self.stale_count} stale chunk(s) detected.")
        if self.contradictions:
            parts.append(
                f"⚠ {len(self.contradictions)} contradiction(s) detected — "
                f"model may give inconsistent answers."
            )
        parts.append("SAFE." if self.is_safe else "UNSAFE — synthesis blocked.")
        return " ".join(parts)


# ─── Core Manager Class ────────────────────────────────────────────────────────

class ContextManager:
    """Watches over the RAG context window to prevent bloating and hallucination.

    Every public method is deterministic and has no LLM dependency, so it adds
    minimal latency and has no additional API cost.

    Configuration is read from environment variables at import time but can be
    overridden per-instance for testing::

        mgr = ContextManager(token_hard_limit=4000, relevance_threshold=0.3)
    """

    def __init__(
        self,
        token_soft_limit: int = TOKEN_SOFT_LIMIT,
        token_hard_limit: int = TOKEN_HARD_LIMIT,
        relevance_threshold: float = RELEVANCE_THRESHOLD,
        staleness_ttl_hours: float = STALENESS_TTL_HOURS,
        dedup_threshold: float = DEDUP_THRESHOLD,
        max_chunks: int = MAX_CHUNKS,
        contradiction_unsafe_at: int = CONTRADICTION_UNSAFE_AT,
    ) -> None:
        self.token_soft_limit = token_soft_limit
        self.token_hard_limit = token_hard_limit
        self.relevance_threshold = relevance_threshold
        self.staleness_ttl_hours = staleness_ttl_hours
        self.dedup_threshold = dedup_threshold
        self.max_chunks = max_chunks
        self.contradiction_unsafe_at = contradiction_unsafe_at

    # ── Token utilities ───────────────────────────────────────────────────────

    def estimate_tokens(self, text: str) -> int:
        """Word-count-based token estimate — fast, no tokenizer dependency.

        Accuracy is ±15% for English prose which is sufficient for budget
        decisions; exact tokenization is unnecessary here.
        """
        return max(1, math.ceil(len(text.split()) * _TPW))

    def _chunk_tokens(self, chunk: dict) -> int:
        content = _extract_content(chunk)
        return self.estimate_tokens(content)

    def _budget_status(self, tokens: int) -> str:
        if tokens <= self.token_soft_limit:
            return "ok"
        if tokens <= self.token_hard_limit:
            return "warn"
        return "exceed"

    # ── Relevance scoring ─────────────────────────────────────────────────────

    def _relevance_score(self, chunk: dict) -> float:
        """Extract the best available relevance / similarity score from a chunk.

        Falls back to 1.0 (assume relevant) when no score field is found so that
        chunks without scores are never incorrectly pruned.
        """
        for key in ("score", "relevance_score", "rerank_score", "similarity", "_score"):
            val = chunk.get(key)
            if val is not None:
                try:
                    return float(val)
                except (TypeError, ValueError):
                    pass
        meta = chunk.get("metadata", {})
        for key in ("score", "relevance_score", "similarity"):
            val = meta.get(key)
            if val is not None:
                try:
                    return float(val)
                except (TypeError, ValueError):
                    pass
        return 1.0

    # ── Fingerprinting ────────────────────────────────────────────────────────

    def _fingerprint(self, text: str) -> frozenset[str]:
        """Bag-of-significant-words for Jaccard-based near-duplicate comparison."""
        return frozenset(re.findall(r"\b[a-z]{4,}\b", text.lower()))

    def _jaccard(self, a: frozenset, b: frozenset) -> float:
        union = a | b
        return len(a & b) / len(union) if union else 0.0

    # ─────────────────────────────────────────────────────────────────────────
    # Stage 1 — Relevance Pruning
    # ─────────────────────────────────────────────────────────────────────────

    def prune_by_relevance(self, chunks: list[dict]) -> tuple[list[dict], int]:
        """Remove chunks whose relevance score is below the configured threshold.

        Low-relevance chunks are the primary driver of context distraction —
        they dilute the signal without contributing meaningful information.

        Returns:
            (kept_chunks, pruned_count)
        """
        kept = [c for c in chunks if self._relevance_score(c) >= self.relevance_threshold]
        pruned = len(chunks) - len(kept)
        if pruned:
            log.info(
                "ctx_mgr.relevance_prune",
                removed=pruned,
                threshold=self.relevance_threshold,
            )
        return kept, pruned

    # ─────────────────────────────────────────────────────────────────────────
    # Stage 2 — Near-Duplicate Removal
    # ─────────────────────────────────────────────────────────────────────────

    def deduplicate(self, chunks: list[dict]) -> tuple[list[dict], int]:
        """Remove near-duplicate chunks; the highest-scored copy survives.

        Duplicate passages inflate the apparent confidence for a single claim
        while wasting context tokens that could carry distinct information.

        Complexity is O(n²) on keyword sets — acceptable for n ≤ 30 chunks.

        Returns:
            (deduplicated_chunks, removed_count)
        """
        if len(chunks) <= 1:
            return chunks, 0

        ranked = sorted(chunks, key=lambda c: self._relevance_score(c), reverse=True)
        seen_fps: list[frozenset] = []
        kept: list[dict] = []
        removed = 0

        for chunk in ranked:
            fp = self._fingerprint(_extract_content(chunk))
            if any(self._jaccard(fp, existing) >= self.dedup_threshold for existing in seen_fps):
                removed += 1
            else:
                seen_fps.append(fp)
                kept.append(chunk)

        if removed:
            log.info("ctx_mgr.dedup", removed=removed, threshold=self.dedup_threshold)
        return kept, removed

    # ─────────────────────────────────────────────────────────────────────────
    # Stage 3 — Staleness Detection
    # ─────────────────────────────────────────────────────────────────────────

    def _parse_timestamp(self, raw: str) -> Optional[datetime]:
        """Try parsing a metadata timestamp string in any common ISO-8601 variant."""
        cleaned = raw.rstrip("Z").strip()
        for fmt in _ISO_FMTS:
            try:
                dt = datetime.strptime(cleaned, fmt.rstrip("%z"))
                return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
            except ValueError:
                continue
        return None

    def _chunk_age_hours(self, chunk: dict) -> Optional[float]:
        """Return how old a chunk is in hours, or None if no timestamp is found."""
        meta = chunk.get("metadata", {})
        now = datetime.now(timezone.utc)
        for key in ("created_at", "ingested_at", "updated_at", "timestamp", "date"):
            raw = meta.get(key) or chunk.get(key)
            if raw:
                dt = self._parse_timestamp(str(raw))
                if dt:
                    return (now - dt).total_seconds() / 3600
        return None

    def detect_staleness(self, chunks: list[dict]) -> list[bool]:
        """Return a parallel boolean list — True when the chunk exceeds the TTL.

        Stale chunks are not removed but annotated with a warning so the
        synthesizer can express lower confidence when citing them.
        """
        return [
            (age := self._chunk_age_hours(c)) is not None
            and age > self.staleness_ttl_hours
            for c in chunks
        ]

    # ─────────────────────────────────────────────────────────────────────────
    # Stage 4 — Contradiction Detection
    # ─────────────────────────────────────────────────────────────────────────

    def _extract_numerics(self, text: str) -> dict[str, tuple[float, str]]:
        """Extract {normalised_label: (value, unit)} numeric claims from text."""
        findings: dict[str, tuple[float, str]] = {}
        for m in _NUM_RE.finditer(text):
            label = re.sub(r"\s+", "_", m.group(1).strip().lower())
            try:
                val = float(m.group(2))
            except ValueError:
                continue
            unit = (m.group(3) or "").lower()
            findings[label] = (val, unit)
        return findings

    def _extract_booleans(self, text: str) -> dict[str, str]:
        """Map 'preceding_word → polarity' for boolean-signal words in text."""
        polarity: dict[str, str] = {}
        words = text.lower().split()
        for i, w in enumerate(words):
            token = re.sub(r"[^a-z]", "", w)
            if token in _BOOL_POSITIVE:
                key = words[i - 1].strip(".,;:") if i > 0 else "_standalone"
                polarity[key] = "positive"
            elif token in _BOOL_NEGATIVE:
                key = words[i - 1].strip(".,;:") if i > 0 else "_standalone"
                polarity[key] = "negative"
        return polarity

    def detect_contradictions(self, chunks: list[dict]) -> list[ContradictionFlag]:
        """Find chunk pairs with potentially contradictory numeric or boolean claims.

        Only chunks with >25% keyword overlap are compared (same-subject guard)
        to avoid false positives from unrelated passages.

        Two contradiction types detected:
        - Numeric: same label, same unit, values differ by more than 20%.
        - Boolean: same modifier word, opposite polarity (enabled vs disabled).
        """
        flags: list[ContradictionFlag] = []
        contents = [_extract_content(c) for c in chunks]
        fingerprints = [self._fingerprint(t) for t in contents]
        numerics = [self._extract_numerics(t) for t in contents]
        booleans = [self._extract_booleans(t) for t in contents]

        for i in range(len(chunks)):
            for j in range(i + 1, len(chunks)):
                if self._jaccard(fingerprints[i], fingerprints[j]) < 0.25:
                    continue  # unrelated topics — skip

                # Numeric conflicts
                for label, (val_i, unit_i) in numerics[i].items():
                    if label not in numerics[j]:
                        continue
                    val_j, unit_j = numerics[j][label]
                    if unit_i != unit_j:
                        continue
                    relative_diff = abs(val_i - val_j) / max(abs(val_i), 1e-9)
                    if relative_diff > 0.20:
                        severity = "critical" if relative_diff > 0.50 else "warning"
                        flags.append(ContradictionFlag(
                            chunk_a_idx=i,
                            chunk_b_idx=j,
                            reason=(
                                f"Numeric conflict on '{label}': "
                                f"chunk[{i}]={val_i}{unit_i} vs "
                                f"chunk[{j}]={val_j}{unit_j} "
                                f"({relative_diff:.0%} difference)"
                            ),
                            severity=severity,
                        ))

                # Boolean polarity conflicts
                for key, pol_i in booleans[i].items():
                    pol_j = booleans[j].get(key)
                    if pol_j and pol_j != pol_i:
                        flags.append(ContradictionFlag(
                            chunk_a_idx=i,
                            chunk_b_idx=j,
                            reason=(
                                f"Boolean conflict on '{key}': "
                                f"chunk[{i}] signals '{pol_i}', "
                                f"chunk[{j}] signals '{pol_j}'"
                            ),
                            severity="warning",
                        ))

        if flags:
            log.warning("ctx_mgr.contradictions_detected", count=len(flags))
        return flags

    # ─────────────────────────────────────────────────────────────────────────
    # Stage 5 — Token Budget Enforcement
    # ─────────────────────────────────────────────────────────────────────────

    def enforce_budget(self, chunks: list[dict]) -> tuple[list[dict], int]:
        """Drop lowest-scored chunks until total token estimate fits the hard limit.

        This is the last defence against context window overflow. It runs after
        relevance pruning and deduplication so only genuinely useful chunks
        compete for the remaining token budget.

        Returns:
            (kept_chunks, pruned_count)
        """
        total = sum(self._chunk_tokens(c) for c in chunks)
        if total <= self.token_hard_limit:
            return chunks, 0

        # Sort descending so weakest chunks are evicted first.
        sorted_chunks = sorted(chunks, key=lambda c: self._relevance_score(c), reverse=True)
        kept: list[dict] = []
        running = 0
        pruned = 0

        for chunk in sorted_chunks:
            ct = self._chunk_tokens(chunk)
            if running + ct <= self.token_hard_limit:
                kept.append(chunk)
                running += ct
            else:
                pruned += 1

        if pruned:
            log.warning(
                "ctx_mgr.budget_enforced",
                removed=pruned,
                hard_limit=self.token_hard_limit,
                final_tokens=running,
            )
        return kept, pruned

    # ─────────────────────────────────────────────────────────────────────────
    # Provenance Tracking
    # ─────────────────────────────────────────────────────────────────────────

    def track_provenance(
        self,
        chunks: list[dict],
        retrieval_method: str = "unknown",
    ) -> list[ProvenanceRecord]:
        """Build a ProvenanceRecord for each surviving chunk.

        Answers "where did this context come from and how fresh is it?" —
        the question compliance and audit teams ask before trusting any
        AI-generated output.
        """
        records: list[ProvenanceRecord] = []
        for chunk in chunks:
            meta = chunk.get("metadata", {})
            chunk_id = (
                chunk.get("id") or chunk.get("chunk_id") or
                meta.get("chunk_id") or "unknown"
            )
            doc_id = chunk.get("doc_id") or meta.get("doc_id") or "unknown"
            source = (
                meta.get("source") or meta.get("url") or meta.get("filename") or
                chunk.get("source") or "unknown"
            )
            method = chunk.get("retrieval_method") or retrieval_method
            age = self._chunk_age_hours(chunk)
            ingested = meta.get("ingested_at") or meta.get("created_at")

            records.append(ProvenanceRecord(
                chunk_id=str(chunk_id),
                doc_id=str(doc_id),
                source=str(source),
                retrieval_method=str(method),
                relevance_score=self._relevance_score(chunk),
                ingested_at=str(ingested) if ingested else None,
                age_hours=age,
                is_stale=age is not None and age > self.staleness_ttl_hours,
            ))
        return records

    # ─────────────────────────────────────────────────────────────────────────
    # Main Pipeline — assess_health
    # ─────────────────────────────────────────────────────────────────────────

    def assess_health(
        self,
        chunks: list[dict],
        query: str = "",
        retrieval_method: str = "unknown",
    ) -> tuple[list[dict], ContextHealthReport]:
        """Run the full context health pipeline and return (safe_chunks, report).

        Pipeline order:
            1. Relevance pruning
            2. Near-duplicate removal
            3. MAX_CHUNKS cap
            4. Token budget enforcement
            5. Staleness detection
            6. Contradiction detection
            7. Empty-context safety gate
            8. Provenance tracking

        The order matters: relevance pruning and deduplication happen first so
        the token budget is spent only on genuinely distinct, high-signal chunks.
        """
        chunk_count_in = len(chunks)
        warnings: list[str] = []
        is_safe = True

        # 1. Relevance pruning
        chunks, pruned_rel = self.prune_by_relevance(chunks)
        if pruned_rel:
            warnings.append(
                f"{pruned_rel} chunk(s) stripped — relevance below "
                f"{self.relevance_threshold} threshold"
            )

        # 2. Near-duplicate removal
        chunks, pruned_dup = self.deduplicate(chunks)
        if pruned_dup:
            warnings.append(
                f"{pruned_dup} near-duplicate chunk(s) removed "
                f"(Jaccard ≥ {self.dedup_threshold})"
            )

        # 3. MAX_CHUNKS cap — keeps highest-scored chunk when over limit
        pruned_cap = 0
        if len(chunks) > self.max_chunks:
            pruned_cap = len(chunks) - self.max_chunks
            chunks = sorted(chunks, key=lambda c: self._relevance_score(c), reverse=True)
            chunks = chunks[:self.max_chunks]
            warnings.append(
                f"{pruned_cap} chunk(s) dropped to enforce MAX_CHUNKS={self.max_chunks}"
            )

        # 4. Token budget enforcement
        chunks, pruned_budget = self.enforce_budget(chunks)
        if pruned_budget:
            warnings.append(
                f"{pruned_budget} chunk(s) removed to stay within "
                f"token hard limit ({self.token_hard_limit:,})"
            )

        # 5. Token count + budget status
        total_tokens = sum(self._chunk_tokens(c) for c in chunks)
        budget_status = self._budget_status(total_tokens)
        if budget_status == "warn":
            warnings.append(
                f"Context near soft token limit "
                f"({total_tokens:,} / {self.token_soft_limit:,})"
            )
        elif budget_status == "exceed":
            warnings.append(
                f"Context exceeds soft token limit "
                f"({total_tokens:,} — hard limit {self.token_hard_limit:,})"
            )

        # 6. Staleness detection (annotates but does not prune)
        staleness = self.detect_staleness(chunks)
        stale_count = sum(staleness)
        if stale_count:
            warnings.append(
                f"{stale_count} chunk(s) exceed staleness TTL "
                f"({self.staleness_ttl_hours:.0f} h) — treat with reduced confidence"
            )

        # 7. Contradiction detection
        contradictions = self.detect_contradictions(chunks)
        if contradictions:
            has_critical = any(f.severity == "critical" for f in contradictions)
            warnings.append(
                f"{len(contradictions)} potential contradiction(s) detected "
                f"— synthesizer may produce inconsistent answers"
            )
            if len(contradictions) >= self.contradiction_unsafe_at or has_critical:
                is_safe = False
                warnings.append(
                    "UNSAFE: contradiction count or severity exceeds threshold. "
                    "Recommend routing to safe_fallback."
                )

        # 8. Empty-context guard — context poisoning terminal case
        if not chunks:
            is_safe = False
            warnings.append(
                "UNSAFE: all chunks were pruned. Context is empty — "
                "synthesis would hallucinate without grounding."
            )

        # 9. Provenance tracking for surviving chunks
        provenance = self.track_provenance(chunks, retrieval_method)

        report = ContextHealthReport(
            total_tokens=total_tokens,
            budget_status=budget_status,
            chunk_count_in=chunk_count_in,
            chunk_count_out=len(chunks),
            pruned_relevance=pruned_rel,
            pruned_duplicate=pruned_dup,
            pruned_budget=pruned_budget,
            stale_count=stale_count,
            contradictions=contradictions,
            provenance=provenance,
            warnings=warnings,
            is_safe=is_safe,
        )

        log.info(
            "ctx_mgr.health_assessed",
            chunks_in=chunk_count_in,
            chunks_out=len(chunks),
            tokens=total_tokens,
            budget=budget_status,
            stale=stale_count,
            contradictions=len(contradictions),
            safe=is_safe,
        )

        return chunks, report

    # ─────────────────────────────────────────────────────────────────────────
    # Formatted Context String
    # ─────────────────────────────────────────────────────────────────────────

    def format_safe_context(
        self,
        chunks: list[dict],
        query: str = "",
        retrieval_method: str = "unknown",
    ) -> tuple[str, ContextHealthReport]:
        """Run assess_health then format surviving chunks into a context string.

        Each chunk header includes provenance metadata so the LLM can cite
        accurately. Stale chunks carry a ⚠ STALE marker so the model can
        hedge its confidence when referencing them.

        Returns:
            (context_str, ContextHealthReport)
        """
        safe_chunks, report = self.assess_health(chunks, query, retrieval_method)

        # Build a lookup for stale status by chunk_id
        stale_by_id = {rec.chunk_id: rec.is_stale for rec in report.provenance}

        lines: list[str] = []
        for i, chunk in enumerate(safe_chunks, 1):
            content = _extract_content(chunk)
            meta = chunk.get("metadata", {})
            chunk_id = str(
                chunk.get("id") or chunk.get("chunk_id") or
                meta.get("chunk_id") or "?"
            )
            doc_id = chunk.get("doc_id") or meta.get("doc_id") or "?"
            title = meta.get("title") or chunk.get("title") or "Untitled"
            source = meta.get("source") or meta.get("filename") or "?"
            score = self._relevance_score(chunk)
            stale_marker = " ⚠ STALE" if stale_by_id.get(chunk_id) else ""

            header = (
                f"[{i}] chunk:{chunk_id} | doc:{doc_id} | "
                f"title:{title} | source:{source} | "
                f"score:{score:.3f}{stale_marker}"
            )
            lines.append(f"{header}\n{content}")

        # Prepend a warning block when the health report has non-empty warnings
        # so the synthesizer is aware of data quality concerns.
        preamble = ""
        if report.warnings:
            warning_lines = "\n".join(f"  • {w}" for w in report.warnings)
            preamble = f"[CONTEXT MANAGER REPORT]\n{warning_lines}\n\n"

        context_str = preamble + "\n\n---\n\n".join(lines)
        return context_str, report


# ─── Singleton Factory ────────────────────────────────────────────────────────

_instance: Optional[ContextManager] = None


def get_context_manager() -> ContextManager:
    """Return the module-level singleton ContextManager.

    Configuration is read from environment variables at first call.
    Use ContextManager(...) directly to create a custom-configured instance.
    """
    global _instance
    if _instance is None:
        _instance = ContextManager()
        log.info(
            "ctx_mgr.initialized",
            token_soft=TOKEN_SOFT_LIMIT,
            token_hard=TOKEN_HARD_LIMIT,
            relevance_threshold=RELEVANCE_THRESHOLD,
            staleness_ttl_h=STALENESS_TTL_HOURS,
            dedup_threshold=DEDUP_THRESHOLD,
            max_chunks=MAX_CHUNKS,
        )
    return _instance


# ─── LangGraph Node ───────────────────────────────────────────────────────────

async def context_watch_node(state: dict) -> dict:
    """LangGraph node that monitors and validates context before synthesis.

    Insert this node between compress_node and synthesizer_node in
    agents/graph.py to activate context health monitoring::

        from core.context_manager import context_watch_node

        graph.add_node("context_watch", context_watch_node)
        graph.add_edge("compress", "context_watch")
        graph.add_edge("context_watch", "synthesizer")

    Reads from AgentState:
        compressed_context  — if present, checks token count only
        reranked_chunks     — full chunk-level health assessment
        fused_chunks        — fallback when reranked is empty
        query               — used for logging / future semantic analysis

    Writes to AgentState:
        compressed_context  — annotated with warning block if unsafe
        raw_context         — rebuilt safe context when no compressed version exists
        telemetry           — health report tag appended
    """
    query = state.get("query", "")
    chunks: list[dict] = (
        state.get("reranked_chunks") or
        state.get("fused_chunks") or
        []
    )
    mgr = get_context_manager()

    compressed: str = (state.get("compressed_context") or "").strip()

    if compressed:
        # A compressed context already exists (from compress_node / CLaRa).
        # Run the chunk-level health checks for provenance + contradictions,
        # but respect the already-compressed text for the synthesizer.
        _, report = mgr.assess_health(chunks, query)

        token_count = mgr.estimate_tokens(compressed)
        if mgr._budget_status(token_count) == "exceed":
            log.warning(
                "ctx_mgr.compressed_exceeds_hard_limit",
                tokens=token_count,
                hard_limit=mgr.token_hard_limit,
            )
            report.warnings.append(
                f"Compressed context ({token_count:,} tokens) exceeds hard limit "
                f"({mgr.token_hard_limit:,}) — consider raising CONTEXT_TOKEN_HARD_LIMIT"
            )

        update: dict = {
            "context_safe": report.is_safe,
            "telemetry": [report.to_telemetry_tag()],
        }

        if not report.is_safe:
            log.error(
                "ctx_mgr.unsafe_compressed_context",
                warnings=report.warnings,
            )
            unsafe_note = "; ".join(report.warnings[-3:])  # last 3 are most specific
            update["compressed_context"] = (
                f"[CONTEXT MANAGER — UNSAFE CONTEXT DETECTED]\n"
                f"Warnings: {unsafe_note}\n\n"
                + compressed
            )

        return update

    # No compressed context: build, prune, and format from raw chunks.
    safe_context, report = mgr.format_safe_context(chunks, query)

    log.info(
        "ctx_mgr.node_complete",
        chunks_in=report.chunk_count_in,
        chunks_out=report.chunk_count_out,
        tokens=report.total_tokens,
        budget=report.budget_status,
        safe=report.is_safe,
    )

    if not report.is_safe:
        log.error("ctx_mgr.unsafe_raw_context", warnings=report.warnings)

    return {
        "context_safe": report.is_safe,
        "raw_context": safe_context,
        "compressed_context": safe_context,
        "telemetry": [report.to_telemetry_tag()],
    }


# ─── One-Shot Convenience Function ────────────────────────────────────────────

def assess_context_health(
    chunks: list[dict],
    query: str = "",
    retrieval_method: str = "unknown",
) -> tuple[list[dict], ContextHealthReport]:
    """One-shot helper for use outside the LangGraph pipeline.

    Suitable for scripts, evaluation pipelines, and unit tests.

    Example::

        from core.context_manager import assess_context_health

        safe_chunks, report = assess_context_health(chunks, query="What is the SLA?")
        print(report.summary())
        print(report.to_telemetry_tag())
        for rec in report.provenance:
            print(rec.to_dict())
    """
    return get_context_manager().assess_health(chunks, query, retrieval_method)


# ─── Internal Helpers ─────────────────────────────────────────────────────────

def _extract_content(chunk: dict) -> str:
    """Extract text content from a chunk regardless of its nesting structure.

    Handles both flat chunks (chunk["content"]) and nested chunks
    (chunk["chunk"]["content"]) produced by different retrieval backends.
    """
    content = chunk.get("content", "")
    if not content and isinstance(chunk.get("chunk"), dict):
        content = chunk["chunk"].get("content", "")
    return content or ""
