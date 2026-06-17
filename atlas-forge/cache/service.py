"""CacheService — exact + semantic + session cache backed by Redis.

Design mirrors the cache layer from RAG-System-Max, adapted to Atlas Forge's
existing Redis infrastructure and embedding stack.

Three layers:
  Exact cache   — SHA-256(normalised_query) → answer, O(1), TTL=1 h
  Semantic cache — embed(query) → cosine similarity scan over in-memory store
                   populated from Redis on startup so it survives restarts
  Session store  — thin wrapper for conversation history (complement to
                   memory/short_term.py ConversationBuffer, keyed differently)

Singleton pattern: call ``await init_cache_service()`` once at app startup
(e.g. in FastAPI lifespan), then ``get_cache_service()`` everywhere else.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import unicodedata
from typing import Optional

import numpy as np
import structlog

log = structlog.get_logger(__name__)

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
EXACT_TTL = int(os.getenv("CACHE_TTL_SECONDS", "3600"))
SEMANTIC_TTL = EXACT_TTL * 4       # semantic entries live 4× longer
SEMANTIC_THRESHOLD = float(os.getenv("SEMANTIC_CACHE_THRESHOLD", "0.92"))
SESSION_TTL = 3600 * 4             # 4 hours

_NS_EXACT = "atlas:cache:exact:"
_NS_SEMANTIC = "atlas:cache:semantic:"
_NS_SESSION = "atlas:cache:session:"

# Module-level singleton
_instance: Optional["CacheService"] = None


def get_cache_service() -> "CacheService":
    """Return the module-level singleton, creating it if needed.

    The instance is not connected until ``await init_cache_service()``
    or the first time ``check()``/``store()`` is called.
    """
    global _instance
    if _instance is None:
        _instance = CacheService()
    return _instance


async def init_cache_service() -> "CacheService":
    """Create and connect the singleton. Call once at app startup."""
    svc = get_cache_service()
    if not svc.connected:
        await svc.connect()
    return svc


def _normalise(query: str) -> str:
    """Lower-case, strip extra whitespace, NFC-normalise for stable hashing."""
    q = unicodedata.normalize("NFC", query).lower()
    return " ".join(q.split())


class CacheService:
    """Asyncio-safe cache service.

    Attributes:
        connected: True after ``connect()`` has been awaited successfully.
    """

    def __init__(self) -> None:
        self._redis = None
        self.connected = False
        # In-memory semantic store: list of {query, vec, answer}
        # Populated from Redis on connect() so cache survives restarts.
        self._semantic_store: list[dict] = []
        self._embedder = None
        self._connect_lock = asyncio.Lock()

    # ------------------------------------------------------------------ #
    # Lifecycle                                                            #
    # ------------------------------------------------------------------ #

    async def connect(self) -> None:
        async with self._connect_lock:
            if self.connected:
                return
            import redis.asyncio as aioredis
            self._redis = await aioredis.from_url(REDIS_URL, decode_responses=True)
            await self._reload_semantic_store()
            self.connected = True
            log.info("cache.connected", semantic_entries=len(self._semantic_store))

    async def close(self) -> None:
        if self._redis:
            await self._redis.aclose()
        self.connected = False

    async def _ensure_connected(self) -> None:
        if not self.connected:
            await self.connect()

    async def _reload_semantic_store(self) -> None:
        """Restore in-memory semantic store from Redis on startup."""
        if not self._redis:
            return
        keys = await self._redis.keys(f"{_NS_SEMANTIC}*")
        loaded = 0
        for key in keys:
            raw = await self._redis.get(key)
            if raw:
                try:
                    self._semantic_store.append(json.loads(raw))
                    loaded += 1
                except json.JSONDecodeError:
                    pass
        log.debug("cache.semantic_store_reloaded", entries=loaded)

    # ------------------------------------------------------------------ #
    # Embedding helper                                                     #
    # ------------------------------------------------------------------ #

    def _get_embedder(self):
        if self._embedder is None:
            from rag.embedding.models import EmbeddingModel
            model = os.getenv("EMBEDDING_MODEL", "BAAI/bge-large-en-v1.5")
            self._embedder = EmbeddingModel(model_name=model)
        return self._embedder

    async def _embed(self, text: str) -> list[float]:
        embedder = self._get_embedder()
        return await embedder.embed_query(text)

    # ------------------------------------------------------------------ #
    # Exact cache — O(1)                                                   #
    # ------------------------------------------------------------------ #

    async def get_exact(self, query: str) -> Optional[str]:
        await self._ensure_connected()
        key = _NS_EXACT + hashlib.sha256(_normalise(query).encode()).hexdigest()
        return await self._redis.get(key)

    async def set_exact(self, query: str, answer: str) -> None:
        await self._ensure_connected()
        key = _NS_EXACT + hashlib.sha256(_normalise(query).encode()).hexdigest()
        await self._redis.setex(key, EXACT_TTL, answer)

    # ------------------------------------------------------------------ #
    # Semantic cache — cosine similarity scan over in-memory store        #
    # ------------------------------------------------------------------ #

    async def get_semantic(self, query: str) -> Optional[str]:
        await self._ensure_connected()
        if not self._semantic_store:
            return None

        try:
            query_vec = np.array(await self._embed(query))
            query_norm = np.linalg.norm(query_vec)
            if query_norm == 0:
                return None

            best_score = 0.0
            best_answer: Optional[str] = None

            for entry in self._semantic_store:
                cached_vec = np.array(entry["vec"])
                cached_norm = np.linalg.norm(cached_vec)
                if cached_norm == 0:
                    continue
                score = float(np.dot(query_vec, cached_vec) / (query_norm * cached_norm))
                if score > best_score:
                    best_score = score
                    best_answer = entry["answer"]

            if best_score >= SEMANTIC_THRESHOLD:
                log.debug("cache.semantic_hit", score=round(best_score, 3))
                return best_answer
        except Exception as exc:
            log.warning("cache.semantic_lookup_failed", error=str(exc))

        return None

    async def set_semantic(self, query: str, answer: str) -> None:
        await self._ensure_connected()
        try:
            vec = await self._embed(_normalise(query))
            key = _NS_SEMANTIC + hashlib.sha256(_normalise(query).encode()).hexdigest()
            entry = {"query": _normalise(query), "vec": vec, "answer": answer}
            await self._redis.setex(key, SEMANTIC_TTL, json.dumps(entry))
            self._semantic_store.append(entry)
        except Exception as exc:
            log.warning("cache.semantic_write_failed", error=str(exc))

    # ------------------------------------------------------------------ #
    # Unified check / store                                                #
    # ------------------------------------------------------------------ #

    async def check(self, query: str) -> tuple[Optional[str], str]:
        """Check both cache layers.

        Returns:
            (answer, cache_type) where cache_type is "exact", "semantic", or "miss".
        """
        try:
            exact = await self.get_exact(query)
            if exact:
                log.debug("cache.exact_hit", query=query[:60])
                return exact, "exact"

            semantic = await self.get_semantic(query)
            if semantic:
                return semantic, "semantic"
        except Exception as exc:
            log.warning("cache.check_failed", error=str(exc))

        return None, "miss"

    async def store(self, query: str, answer: str) -> None:
        """Write query→answer to both cache layers concurrently."""
        if not answer or not answer.strip():
            return
        try:
            await asyncio.gather(
                self.set_exact(query, answer),
                self.set_semantic(query, answer),
                return_exceptions=True,
            )
            log.debug("cache.stored", query=query[:60])
        except Exception as exc:
            log.warning("cache.store_failed", error=str(exc))

    # ------------------------------------------------------------------ #
    # Session store — lightweight conversation history                    #
    # ------------------------------------------------------------------ #

    async def get_session(self, conversation_id: str) -> list[dict]:
        await self._ensure_connected()
        raw = await self._redis.get(_NS_SESSION + conversation_id)
        if not raw:
            return []
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return []

    async def append_session(
        self, conversation_id: str, role: str, content: str
    ) -> None:
        """Append one turn and reset the TTL."""
        history = await self.get_session(conversation_id)
        history.append({"role": role, "content": content})
        await self._redis.setex(
            _NS_SESSION + conversation_id,
            SESSION_TTL,
            json.dumps(history),
        )
