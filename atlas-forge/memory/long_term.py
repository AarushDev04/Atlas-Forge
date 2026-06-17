"""Long-term memory with scoring and exponential decay.

Stores facts the agent has learned across sessions.  Each fact has a
relevance score that decays over time — rarely accessed facts are
naturally deprioritised without being deleted.

Storage: Redis hash + sorted set for TTL-style ranking.
"""

from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import structlog

log = structlog.get_logger(__name__)

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
MEMORY_TTL_DAYS = 30
DECAY_HALF_LIFE_DAYS = 7   # score halves every 7 days
MAX_STORED_FACTS = 1000


class LongTermMemory:
    """Persistent memory store with score decay and semantic retrieval.

    Facts are stored as JSON blobs in a Redis hash.
    A sorted set ranks them by relevance score for efficient top-k queries.
    """

    HASH_KEY = "atlas:ltm:facts"
    SCORE_KEY = "atlas:ltm:scores"

    def __init__(self):
        self._client = None

    @property
    def client(self):
        if self._client is None:
            import redis.asyncio as aioredis
            self._client = aioredis.from_url(REDIS_URL, decode_responses=True)
        return self._client

    def _decay_score(self, initial_score: float, stored_at: str) -> float:
        """Apply exponential decay: score = initial * 0.5^(days / half_life)."""
        try:
            stored = datetime.fromisoformat(stored_at)
            days_elapsed = (datetime.now(timezone.utc).replace(tzinfo=None) - stored).total_seconds() / 86400
            return initial_score * math.pow(0.5, days_elapsed / DECAY_HALF_LIFE_DAYS)
        except Exception:
            return initial_score

    async def store_fact(
        self,
        fact_text: str,
        source_query: str = "",
        initial_score: float = 1.0,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """Store a new fact and return its ID."""
        fact_id = str(uuid4())
        fact = {
            "id": fact_id,
            "text": fact_text,
            "source_query": source_query,
            "score": initial_score,
            "stored_at": datetime.now(timezone.utc).isoformat(),
            "access_count": 0,
            "metadata": metadata or {},
        }

        await self.client.hset(self.HASH_KEY, fact_id, json.dumps(fact))
        await self.client.zadd(self.SCORE_KEY, {fact_id: initial_score})

        # Prune if we exceed max facts (remove lowest-scored)
        count = await self.client.hlen(self.HASH_KEY)
        if count > MAX_STORED_FACTS:
            oldest = await self.client.zrange(self.SCORE_KEY, 0, count - MAX_STORED_FACTS)
            if oldest:
                await self.client.hdel(self.HASH_KEY, *oldest)
                await self.client.zrem(self.SCORE_KEY, *oldest)

        log.debug("ltm.stored", fact_id=fact_id, text=fact_text[:60])
        return fact_id

    async def get_top_facts(self, top_k: int = 10) -> list[dict]:
        """Return the highest-scored (after decay) facts."""
        fact_ids = await self.client.zrevrange(self.SCORE_KEY, 0, top_k * 2 - 1)
        if not fact_ids:
            return []

        raw_facts = await self.client.hmget(self.HASH_KEY, *fact_ids)
        facts = []
        for raw in raw_facts:
            if raw:
                try:
                    fact = json.loads(raw)
                    fact["current_score"] = self._decay_score(
                        fact["score"], fact["stored_at"]
                    )
                    facts.append(fact)
                except json.JSONDecodeError:
                    continue

        facts.sort(key=lambda f: f["current_score"], reverse=True)
        return facts[:top_k]

    async def search_facts(self, query: str, top_k: int = 5) -> list[dict]:
        """Simple keyword search over stored facts (no embedding needed)."""
        all_facts = await self.get_top_facts(top_k=200)
        query_lower = query.lower()
        matching = [
            f for f in all_facts
            if any(token in f["text"].lower() for token in query_lower.split())
        ]
        return matching[:top_k]

    async def reinforce(self, fact_id: str, boost: float = 0.1) -> None:
        """Boost a fact's score on access (reinforcement learning-style)."""
        raw = await self.client.hget(self.HASH_KEY, fact_id)
        if not raw:
            return
        fact = json.loads(raw)
        fact["score"] = min(1.0, fact["score"] + boost)
        fact["access_count"] += 1
        await self.client.hset(self.HASH_KEY, fact_id, json.dumps(fact))
        await self.client.zadd(self.SCORE_KEY, {fact_id: fact["score"]})

    async def maybe_store_fact(
        self,
        conversation_id: str,
        query: str,
        answer: str,
    ) -> None:
        """Heuristically decide whether to store a Q&A pair as a long-term fact."""
        # Store high-confidence, substantive answers
        if len(answer) > 100 and len(query) > 20:
            fact_text = f"Q: {query[:200]} → A: {answer[:400]}"
            await self.store_fact(
                fact_text=fact_text,
                source_query=query,
                initial_score=0.7,
                metadata={"conversation_id": conversation_id},
            )
