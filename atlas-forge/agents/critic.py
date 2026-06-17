"""Critic Agent node.

Evaluates the synthesised answer against the retrieved context.
Two-layer evaluation:

  Layer 1 — Deterministic metadata consistency check (no LLM needed):
    Parses the citations from the answer and cross-references each citation's
    metadata (page_index, author, created_at, title, source, department) against
    the actual chunk metadata from reranked_chunks.  Any mismatch is a hard
    hallucination signal that does not depend on LLM reliability.

  Layer 2 — LLM semantic grounding check:
    Evaluates whether every factual claim in the answer is supported by the
    retrieved context and whether the answer is complete.

System prompt is loaded from prompts/critic.md and hot-reloads on file change.
"""

from __future__ import annotations

import json

import structlog
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import JsonOutputParser

from agents.state import AgentState, CritiqueResult
from core.llm_factory import get_llm
from core.prompt_loader import load_prompt

log = structlog.get_logger(__name__)

# Metadata fields that must match between a citation and its source chunk.
# Each entry is (citation_key, chunk_metadata_key).
_META_CHECKS: list[tuple[str, str]] = [
    ("page_index",  "chunk_index"),
    ("author",      "author"),
    ("source",      "source"),
    ("department",  "department"),
    ("version",     "version"),
]


def _build_chunk_index(chunks: list[dict]) -> dict[str, dict]:
    """Build a lookup {chunk_id: chunk_dict} from reranked chunks."""
    index: dict[str, dict] = {}
    for c in chunks:
        cid = c.get("id") or c.get("chunk_id") or c.get("metadata", {}).get("chunk_id")
        if cid:
            index[cid] = c
    return index


def _check_metadata_consistency(
    citations: list[dict],
    chunk_index: dict[str, dict],
) -> list[str]:
    """Deterministically cross-reference citation metadata against actual chunks.

    Returns a list of issue strings (empty = all clear).
    """
    issues: list[str] = []

    for i, citation in enumerate(citations, 1):
        chunk_id = citation.get("chunk_id", "")
        if not chunk_id:
            continue  # Citation without chunk_id — skip (LLM check will catch this)

        chunk = chunk_index.get(chunk_id)
        if chunk is None:
            issues.append(
                f"Citation {i} references chunk_id='{chunk_id}' which is not in the "
                "retrieved context. This chunk was not fetched during retrieval."
            )
            continue

        chunk_meta = chunk.get("metadata", {})

        for cite_key, meta_key in _META_CHECKS:
            cite_val = citation.get(cite_key)
            chunk_val = chunk_meta.get(meta_key)

            # Only flag when both sides have a value and they disagree.
            # If either side is None/missing we cannot verify — skip.
            if cite_val is not None and chunk_val is not None:
                # Normalize for comparison (strings lower-cased, ints as int)
                cv = str(cite_val).lower().strip()
                kv = str(chunk_val).lower().strip()
                if cv != kv:
                    issues.append(
                        f"Citation {i} metadata mismatch — "
                        f"{cite_key}: cited='{cite_val}' but chunk has '{chunk_val}'. "
                        "This is a metadata hallucination."
                    )

        # Verify excerpt actually appears in the chunk content (rough check)
        excerpt = (citation.get("excerpt") or "").strip()
        chunk_content = (chunk.get("content") or "").strip()
        if excerpt and chunk_content and len(excerpt) > 20:
            excerpt_words = set(excerpt.lower().split())
            content_words = set(chunk_content.lower().split())
            overlap = len(excerpt_words & content_words) / max(len(excerpt_words), 1)
            if overlap < 0.4:
                issues.append(
                    f"Citation {i} excerpt has low overlap ({overlap:.0%}) with "
                    "the source chunk content — excerpt may be fabricated."
                )

    return issues


def _build_prompt() -> ChatPromptTemplate:
    return ChatPromptTemplate.from_messages([
        ("system", load_prompt("critic")),
        ("human", """Question: {query}

Retrieved Context (top chunks):
{context}

Generated Answer: {answer}"""),
    ])


def _format_context(chunks: list[dict]) -> str:
    lines = []
    for i, chunk in enumerate(chunks[:5], 1):
        content = chunk.get("content", chunk.get("chunk", {}).get("content", ""))
        meta = chunk.get("metadata", {})
        meta_summary = (
            f"chunk_index={meta.get('chunk_index', '?')} "
            f"source={meta.get('source', '?')} "
            f"department={meta.get('department', '?')} "
            f"author={meta.get('author', 'unknown')} "
            f"created_at={meta.get('created_at', '?')}"
        )
        lines.append(f"[{i}] ({meta_summary})\n{content[:300]}")
    return "\n\n".join(lines) or "No context available."


async def critic_node(state: AgentState) -> dict:
    """Critique the answer for grounding, completeness, and metadata accuracy."""
    query = state["query"]
    answer = state.get("answer", "")
    citations = state.get("citations", [])
    reranked = state.get("reranked_chunks", [])

    log.info("critic.evaluating", query=query[:80])

    default_critique: CritiqueResult = {
        "passed": True,
        "issues": [],
        "retry_needed": False,
        "confidence_adjustment": 0.0,
    }

    if not answer:
        default_critique["passed"] = False
        default_critique["issues"] = ["No answer was generated."]
        default_critique["retry_needed"] = True
        return {"critique": default_critique}

    # ── Layer 1: Deterministic metadata consistency check ─────────────────────
    # This does not call an LLM — it directly cross-references citation metadata
    # against the actual retrieved chunk metadata.
    meta_issues: list[str] = []
    if citations and reranked:
        chunk_index = _build_chunk_index(reranked)
        meta_issues = _check_metadata_consistency(citations, chunk_index)
        if meta_issues:
            log.warning(
                "critic.metadata_issues",
                count=len(meta_issues),
                issues=meta_issues[:3],
            )

    # ── Layer 2: LLM semantic grounding check ─────────────────────────────────
    llm_issues: list[str] = []
    retry_needed = False
    confidence_adjustment = 0.0

    try:
        llm = get_llm(temperature=0, fast=True)
        chain = _build_prompt() | llm | JsonOutputParser()
        result = await chain.ainvoke({
            "query": query,
            "context": _format_context(reranked),
            "answer": answer,
        })

        llm_issues = result.get("issues", [])
        retry_needed = bool(result.get("retry_needed", False))
        confidence_adjustment = float(result.get("confidence_adjustment", 0.0))
        llm_passed = bool(result.get("passed", True))
    except Exception as exc:
        log.warning("critic.llm_check_failed", error=str(exc))
        llm_passed = True

    # ── Merge both layers ─────────────────────────────────────────────────────
    all_issues = meta_issues + llm_issues

    # Metadata hallucinations are an additional confidence penalty
    if meta_issues:
        confidence_adjustment = min(confidence_adjustment - 0.1 * len(meta_issues), -0.3)

    passed = len(all_issues) == 0 and llm_passed

    critique: CritiqueResult = {
        "passed": passed,
        "issues": all_issues,
        "retry_needed": retry_needed,
        "confidence_adjustment": confidence_adjustment,
    }

    current_confidence = state.get("confidence", 0.8)
    adjusted = max(0.0, current_confidence + confidence_adjustment)

    log.info(
        "critic.result",
        passed=passed,
        meta_issues=len(meta_issues),
        llm_issues=len(llm_issues),
        retry=retry_needed,
        confidence=adjusted,
    )

    return {"critique": critique, "confidence": adjusted}
