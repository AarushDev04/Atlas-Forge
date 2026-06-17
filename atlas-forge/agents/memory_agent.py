"""Memory Agent node.

After a successful response, updates both short-term (Redis) and
long-term memory stores with the conversation turn.
"""

from __future__ import annotations

import structlog

from agents.state import AgentState
from memory.short_term import ConversationBuffer
from memory.long_term import LongTermMemory

log = structlog.get_logger(__name__)


async def memory_node(state: AgentState) -> dict:
    """Persist the current turn to short- and long-term memory."""
    conversation_id = state.get("conversation_id", "unknown")
    query = state["query"]
    answer = state.get("answer", "")

    try:
        buffer = ConversationBuffer(conversation_id)
        await buffer.add_turn(role="user", content=query)
        await buffer.add_turn(role="assistant", content=answer)
    except Exception as exc:
        log.warning("memory.short_term_failed", error=str(exc))

    try:
        ltm = LongTermMemory()
        await ltm.maybe_store_fact(conversation_id, query, answer)
    except Exception as exc:
        log.warning("memory.long_term_failed", error=str(exc))

    log.info("memory.updated", conversation_id=conversation_id)
    return {}
