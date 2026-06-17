"""Responder node — finalises and sanitises the outgoing response.

Responsibility:
  - Clamp confidence to [0, 1].
  - Cap the answer length so runaway LLM output doesn't overflow the API
    response (max 8 000 chars; full text is preserved in long-term memory).
  - Propagate the query_type into state so the API layer can report it.
  - Apply critique confidence adjustment if the critic changed confidence.
  - Log the final telemetry snapshot.

This node is the last mutation point before the answer is cached and
returned to the user.  Keep it deterministic — no LLM calls here.
"""

from __future__ import annotations

import structlog

from agents.state import AgentState

log = structlog.get_logger(__name__)

_MAX_ANSWER_CHARS = 8_000


async def responder_node(state: AgentState) -> dict:
    """Finalise the answer before caching and returning to the caller."""
    answer: str = state.get("answer", "")
    citations: list = state.get("citations", [])
    confidence: float = float(state.get("confidence", 0.5))
    query_type: str = state.get("query_type", "simple")
    cache_type: str = state.get("cache_type", "miss")

    # Clamp confidence to valid range
    confidence = max(0.0, min(1.0, confidence))

    # Truncate excessively long answers (safety net — synthesizer should not
    # produce these, but network serialisation has hard limits)
    if len(answer) > _MAX_ANSWER_CHARS:
        answer = answer[:_MAX_ANSWER_CHARS].rstrip() + " …[truncated]"
        log.warning("responder.answer_truncated", original_len=len(state.get("answer", "")))

    log.info(
        "responder.finalised",
        query_type=query_type,
        cache_type=cache_type,
        confidence=round(confidence, 3),
        citations=len(citations),
        answer_chars=len(answer),
    )

    return {
        "answer": answer,
        "citations": citations,
        "confidence": confidence,
        "query_type": query_type,
    }
