"""Answer Synthesizer node.

Takes the reranked context chunks and generates:
- A direct, grounded answer
- Numbered citations back to source documents
- A self-assessed confidence score
- Follow-up questions when evidence is thin

System prompt is loaded from prompts/synthesizer.md and hot-reloads on file change.
Swapping the prompt file is all that is needed to change the assistant's persona,
tone, output language, or domain focus.
"""

from __future__ import annotations

import structlog
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import JsonOutputParser

from agents.state import AgentState
from core.llm_factory import get_llm
from core.prompt_loader import load_prompt, load_few_shot_messages

log = structlog.get_logger(__name__)


def _build_prompt() -> ChatPromptTemplate:
    # Few-shot examples are injected between the system prompt and the live
    # query so the LLM sees the expected input→output pattern before answering.
    # load_few_shot_messages() returns [] gracefully if few_shot.md is absent.
    few_shot = load_few_shot_messages()
    messages: list = [
        ("system", load_prompt("synthesizer")),
        *few_shot,
        ("human", "Question: {query}\n\nContext:\n{context}"),
    ]
    return ChatPromptTemplate.from_messages(messages)


def _format_context(chunks: list[dict]) -> str:
    lines = []
    for i, c in enumerate(chunks, 1):
        content = c.get("content", "")
        if not content and isinstance(c.get("chunk"), dict):
            content = c["chunk"].get("content", "")
        doc_id = c.get("doc_id", c.get("chunk", {}).get("doc_id", "unknown"))
        chunk_id = c.get("id", c.get("chunk", {}).get("id", "unknown"))
        title = c.get("title", c.get("metadata", {}).get("title", "Untitled"))
        lines.append(f"[{i}] (doc:{doc_id} | chunk:{chunk_id} | title:{title})\n{content[:500]}")
    return "\n\n---\n\n".join(lines) or "No context available."


async def synthesizer_node(state: AgentState) -> dict:
    """Generate a grounded answer with citations."""
    query = state["query"]
    reranked = state.get("reranked_chunks", [])

    # Prefer CLaRa-compressed context when available (produced by compress_node).
    # The compressed text still contains chunk/doc ID labels so the LLM can cite.
    compressed_ctx = state.get("compressed_context")
    if compressed_ctx and compressed_ctx.strip():
        context_str = compressed_ctx
        log.info("synthesizer.using_compressed_context", chars=len(context_str))
    else:
        context_str = _format_context(reranked)
        log.info("synthesizer.using_raw_chunks", context_chunks=len(reranked))

    log.info("synthesizer.start", query=query[:80])

    try:
        llm = get_llm(temperature=0.1, fast=False)
        chain = _build_prompt() | llm | JsonOutputParser()
        result = await chain.ainvoke({
            "query": query,
            "context": context_str,
        })

        answer = result.get("answer", "I could not generate an answer from the available context.")
        citations = result.get("citations", [])
        confidence = float(result.get("confidence", 0.5))
    except Exception as exc:
        log.warning("synthesizer.failed", error=str(exc))
        answer = "An error occurred while generating the answer."
        citations = []
        confidence = 0.0

    log.info("synthesizer.done", confidence=confidence, citations=len(citations))
    return {"answer": answer, "citations": citations, "confidence": confidence}
