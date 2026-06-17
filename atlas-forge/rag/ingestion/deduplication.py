"""Near-duplicate chunk detection using MinHash LSH.

Prevents the same content from being indexed multiple times when
documents share boilerplate or are multiple versions of the same page.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict

from rag.schemas import Chunk


def _shingle(text: str, k: int = 5) -> set[str]:
    """Create character k-shingles from text."""
    text = " ".join(text.lower().split())
    return {text[i : i + k] for i in range(len(text) - k + 1)}


def _minhash(shingles: set[str], num_hashes: int = 128) -> list[int]:
    """Compute a MinHash signature for a set of shingles."""
    sig = []
    for seed in range(num_hashes):
        min_val = float("inf")
        for s in shingles:
            h = int(hashlib.md5(f"{seed}:{s}".encode()).hexdigest(), 16)
            if h < min_val:
                min_val = h
        sig.append(min_val)
    return sig


def _jaccard_from_minhash(sig_a: list[int], sig_b: list[int]) -> float:
    matches = sum(a == b for a, b in zip(sig_a, sig_b))
    return matches / len(sig_a)


class ChunkDeduplicator:
    """Remove near-duplicate chunks using MinHash Jaccard similarity.

    Args:
        threshold: Jaccard similarity above which two chunks are considered duplicates.
        num_hashes: Number of hash functions for MinHash.
    """

    def __init__(self, threshold: float = 0.85, num_hashes: int = 128):
        self.threshold = threshold
        self.num_hashes = num_hashes

    def deduplicate(self, chunks: list[Chunk]) -> list[Chunk]:
        """Return chunks with near-duplicates removed (keeps first occurrence)."""
        if not chunks:
            return chunks

        signatures: list[tuple[Chunk, list[int]]] = []
        for chunk in chunks:
            shingles = _shingle(chunk.content)
            sig = _minhash(shingles, self.num_hashes) if shingles else []
            signatures.append((chunk, sig))

        kept: list[Chunk] = []
        for i, (chunk_i, sig_i) in enumerate(signatures):
            is_dup = False
            for chunk_j, sig_j in signatures[:i]:
                if sig_i and sig_j:
                    if _jaccard_from_minhash(sig_i, sig_j) >= self.threshold:
                        is_dup = True
                        break
            if not is_dup:
                kept.append(chunk_i)

        removed = len(chunks) - len(kept)
        if removed:
            import structlog
            structlog.get_logger(__name__).info(
                "dedup.removed_duplicates", removed=removed, kept=len(kept)
            )
        return kept


def exact_dedup(chunks: list[Chunk]) -> list[Chunk]:
    """Exact-match deduplication by content hash."""
    seen: set[str] = set()
    result = []
    for chunk in chunks:
        h = hashlib.sha256(chunk.content.encode()).hexdigest()
        if h not in seen:
            seen.add(h)
            result.append(chunk)
    return result
