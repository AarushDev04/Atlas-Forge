"""Safe fallback node — returns a generic refusal when guardrails block."""

from __future__ import annotations

import structlog

from agents.state import AgentState

log = structlog.get_logger(__name__)

FALLBACK_ANSWER = (
    "I'm unable to provide a response to this query as it was flagged by our safety system. "
    "Please rephrase your question or contact your system administrator if you believe this "
    "is in error."
)


async def safe_fallback_node(state: AgentState) -> dict:
    reason = state.get("guardrail_result", {}).get("blocked_reason", "unspecified")
    log.warning("safe_fallback.triggered", reason=reason)
    return {
        "answer": FALLBACK_ANSWER,
        "citations": [],
        "confidence": 0.0,
    }
