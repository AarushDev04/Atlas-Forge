"""Compression node — CLaRa-style context compression before synthesis.

Sits between the retriever and the synthesizer nodes in the LangGraph graph.
Builds a formatted raw context from reranked chunks (preserving chunk IDs and
doc IDs so the synthesizer's LLM can still produce accurate citations), then
compresses it to ~25% of its original word count via ClaraCompressor.

Skips compression transparently when:
- The raw context is below COMPRESSION_MIN_WORDS (200 words by default).
- The compressor raises an exception (falls back to raw context).

Populates AgentState fields:
  raw_context        — formatted context built from reranked_chunks
  compressed_context — compressed version (equals raw_context if skipped)
  telemetry          — "compression:ratio=X.XX" or "compression:skipped"
"""

from __future__ import annotations

import os

import structlog

from agents.state import AgentState
from rag.compression.clara import get_compressor

log = structlog.get_logger(__name__)

COMPRESSION_MIN_WORDS = int(os.getenv("COMPRESSION_MIN_WORDS", "200"))


def _format_context_for_compression(chunks: list[dict]) -> str:
    """Format chunks into a labelled context string.

    Includes chunk IDs and doc IDs in the text so the downstream LLM
    can reference them in citations even after compression.

    Format per chunk:
        [N] chunk:<chunk_id> doc:<doc_id>
        <content>
    """
    lines = []
    for i, c in enumerate(chunks, 1):
        chunk_id = c.get("id", "?")
        doc_id = c.get("doc_id", "?")
        content = c.get("content", "")
        title = c.get("metadata", {}).get("title", "")
        header = f"[{i}] chunk:{chunk_id} doc:{doc_id}"
        if title:
            header += f" title:{title}"
        lines.append(f"{header}\n{content}")
    return "\n\n---\n\n".join(lines)


async def compress_node(state: AgentState) -> dict:
    """Build raw context and compress it for the synthesizer.

    Reads ``reranked_chunks`` from state (falls back to ``fused_chunks``
    if reranked is empty) and passes the formatted text through
    ClaraCompressor.compress().

    Returns:
        Partial AgentState update with raw_context, compressed_context,
        and a telemetry tag.
    """
    chunks = state.get("reranked_chunks") or state.get("fused_chunks") or []

    if not chunks:
        log.debug("compress_node.no_chunks")
        return {
            "raw_context": "",
            "compressed_context": "",
            "telemetry": ["compression:skipped_no_chunks"],
        }

    raw_context = _format_context_for_compression(chunks)
    word_count = len(raw_context.split())

    log.info("compress_node.start", chunks=len(chunks), words=word_count)

    compressor = get_compressor()
    compressed = await compressor.compress(raw_context, state["query"])

    compressed_words = len(compressed.split())
    actual_ratio = compressed_words / max(word_count, 1)

    if word_count < COMPRESSION_MIN_WORDS or compressed == raw_context:
        telemetry_tag = "compression:skipped"
    else:
        telemetry_tag = f"compression:ratio={actual_ratio:.2f}"

    log.info(
        "compress_node.done",
        original_words=word_count,
        compressed_words=compressed_words,
        ratio=round(actual_ratio, 3),
    )

    return {
        "raw_context": raw_context,
        "compressed_context": compressed,
        "telemetry": [telemetry_tag],
    }
