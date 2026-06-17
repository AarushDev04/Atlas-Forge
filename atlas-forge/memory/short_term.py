"""Short-term conversation memory backed by Redis.

Each conversation is stored as a Redis list of serialised message dicts.
TTL defaults to 1 hour — suitable for single-session context windows.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Literal

import structlog

log = structlog.get_logger(__name__)

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
DEFAULT_TTL = 3600   # seconds
MAX_TURNS = 50        # cap context window


MessageRole = Literal["user", "assistant", "system", "tool"]


class ConversationBuffer:
    """Redis-backed FIFO conversation buffer for a single conversation."""

    def __init__(
        self,
        conversation_id: str,
        ttl: int = DEFAULT_TTL,
        max_turns: int = MAX_TURNS,
    ):
        self.key = f"atlas:conv:{conversation_id}"
        self.ttl = ttl
        self.max_turns = max_turns
        self._client = None

    @property
    def client(self):
        if self._client is None:
            import redis.asyncio as aioredis
            self._client = aioredis.from_url(REDIS_URL, decode_responses=True)
        return self._client

    async def add_turn(self, role: MessageRole, content: str) -> None:
        """Append a message turn to the conversation buffer."""
        msg = json.dumps({
            "role": role,
            "content": content,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        await self.client.rpush(self.key, msg)
        await self.client.expire(self.key, self.ttl)

        # Trim to max_turns (each turn = 2 messages: user + assistant)
        length = await self.client.llen(self.key)
        if length > self.max_turns * 2:
            await self.client.ltrim(self.key, -self.max_turns * 2, -1)

    async def get_history(self, last_n: int = 10) -> list[dict]:
        """Return the last N turns as a list of {role, content} dicts."""
        raw = await self.client.lrange(self.key, -last_n * 2, -1)
        messages = []
        for item in raw:
            try:
                messages.append(json.loads(item))
            except json.JSONDecodeError:
                continue
        return messages

    async def clear(self) -> None:
        await self.client.delete(self.key)

    async def get_context_string(self, last_n: int = 5) -> str:
        """Format recent history as a plain-text context block."""
        history = await self.get_history(last_n)
        lines = []
        for msg in history:
            role = msg.get("role", "unknown").upper()
            content = msg.get("content", "")[:300]
            lines.append(f"{role}: {content}")
        return "\n".join(lines)


class SessionStore:
    """Stores lightweight per-session metadata (user preferences, active filters)."""

    def __init__(self, session_id: str, ttl: int = DEFAULT_TTL):
        self.key = f"atlas:session:{session_id}"
        self.ttl = ttl
        self._client = None

    @property
    def client(self):
        if self._client is None:
            import redis.asyncio as aioredis
            self._client = aioredis.from_url(REDIS_URL, decode_responses=True)
        return self._client

    async def set(self, field: str, value: str) -> None:
        await self.client.hset(self.key, field, value)
        await self.client.expire(self.key, self.ttl)

    async def get(self, field: str) -> str | None:
        return await self.client.hget(self.key, field)

    async def get_all(self) -> dict[str, str]:
        return await self.client.hgetall(self.key) or {}
