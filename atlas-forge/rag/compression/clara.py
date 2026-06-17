"""CLaRa-style context compression.

Compresses retrieved context windows before passing them to the generation
LLM, reducing token usage while preserving facts relevant to the query.
Targets ~25% of original word count (4× compression ratio).

Also provides ``encode_memory()`` to produce dense memory representations
for the CLaRa memory index (``clara_memory_index`` Qdrant collection).

System prompts are loaded from:
  prompts/clara_compress.md     — context compression prompt
  prompts/clara_encode_memory.md — memory encoding prompt

Both files hot-reload on change.  LLM is resolved from environment via
get_llm() so no model names are hardcoded here.
"""

from __future__ import annotations

import os

import structlog
from langchain_core.messages import HumanMessage, SystemMessage

from core.llm_factory import get_llm
from core.prompt_loader import load_prompt

log = structlog.get_logger(__name__)

COMPRESSION_MIN_WORDS = int(os.getenv("COMPRESSION_MIN_WORDS", "200"))


class ClaraCompressor:
    """Context compressor mirroring CLaRa Memory architecture.

    Uses the fast LLM variant (LLM_FAST_MODEL) to compress context before
    passing it to the main generation LLM.  Skipping compression for short
    contexts avoids unnecessary LLM round-trips.

    Args:
        compression_ratio: Target word count as a fraction of original.
                           0.25 = 4× compression (architecture default).
    """

    def __init__(self, compression_ratio: float = 0.25) -> None:
        self.compression_ratio = compression_ratio

    async def compress(
        self,
        context: str,
        query: str,
        ratio: float | None = None,
    ) -> str:
        """Compress a retrieved context window.

        Skips compression and returns the original context unchanged when
        it is below COMPRESSION_MIN_WORDS.

        Args:
            context: Full retrieved context (all chunks joined).
            query: The user's question — guides what facts to preserve.
            ratio: Override the instance-level compression_ratio.

        Returns:
            Compressed context string.
        """
        word_count = len(context.split())
        if word_count < COMPRESSION_MIN_WORDS:
            log.debug("clara.compress_skipped", words=word_count)
            return context

        effective_ratio = ratio if ratio is not None else self.compression_ratio
        target_words = max(int(word_count * effective_ratio), 64)

        system_prompt = load_prompt("clara_compress").format(target_words=target_words)

        try:
            llm = get_llm(temperature=0.0, fast=True)
            result = await llm.ainvoke([
                SystemMessage(content=system_prompt),
                HumanMessage(content=f"Query: {query}\n\nContext to compress:\n{context}"),
            ])
            compressed = result.content.strip()
            actual_ratio = len(compressed.split()) / max(word_count, 1)
            log.info(
                "clara.compressed",
                original_words=word_count,
                compressed_words=len(compressed.split()),
                ratio=round(actual_ratio, 3),
            )
            return compressed
        except Exception as exc:
            log.warning("clara.compress_failed", error=str(exc))
            return context

    async def encode_memory(self, chunk_text: str) -> str:
        """Encode a chunk into a dense memory representation.

        Used during ingestion to produce CLaRa memory index entries.

        Args:
            chunk_text: Raw chunk content to encode.

        Returns:
            Dense memory representation string.
        """
        try:
            llm = get_llm(temperature=0.0, fast=True)
            result = await llm.ainvoke([
                SystemMessage(content=load_prompt("clara_encode_memory")),
                HumanMessage(content=chunk_text),
            ])
            return result.content.strip()
        except Exception as exc:
            log.warning("clara.encode_memory_failed", error=str(exc))
            return chunk_text


# Module-level singleton
_compressor: ClaraCompressor | None = None


def get_compressor() -> ClaraCompressor:
    global _compressor
    if _compressor is None:
        _compressor = ClaraCompressor()
    return _compressor
