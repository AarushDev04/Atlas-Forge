"""Query-answer cache module for Atlas Forge.

Three layers backed by Redis:
  Exact cache   — SHA-256(query) → answer            O(1) lookup
  Semantic cache — embed(query) → cosine-sim scan     O(n) scan in memory
  Session store  — conversation_id → history          TTL-based
"""

from cache.service import CacheService, get_cache_service, init_cache_service

__all__ = ["CacheService", "get_cache_service", "init_cache_service"]
