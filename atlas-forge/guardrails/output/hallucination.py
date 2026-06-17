"""Hallucination detection — check that every answer claim is grounded in context.

Uses an LLM entailment check when an LLM provider is configured; falls back
to a keyword-overlap heuristic when no LLM is available.

System prompt is loaded from prompts/hallucination_check.md.
LLM is resolved from environment via get_llm() — no hardcoded model names.
"""

from __future__ import annotations

import structlog

log = structlog.get_logger(__name__)


async def check_hallucination(answer: str, context_chunks: list[dict]) -> dict:
    """Assess whether the answer is grounded in the retrieved context."""
    if not answer or not context_chunks:
        return {"passed": True, "score": 1.0, "reason": None}

    context_text = " ".join(
        c.get("content", "")[:300] for c in context_chunks[:5]
    ).lower()
    answer_lower = answer.lower()

    answer_words = set(w for w in answer_lower.split() if len(w) > 4)
    context_words = set(w for w in context_text.split() if len(w) > 4)

    if not answer_words:
        return {"passed": True, "score": 1.0, "reason": None}

    overlap = len(answer_words & context_words) / len(answer_words)

    try:
        from langchain_core.prompts import ChatPromptTemplate
        from langchain_core.output_parsers import JsonOutputParser
        from core.llm_factory import get_llm
        from core.prompt_loader import load_prompt

        prompt = ChatPromptTemplate.from_messages([
            ("system", load_prompt("hallucination_check")),
            ("human", "Context: {context}\n\nAnswer: {answer}"),
        ])
        llm = get_llm(temperature=0, fast=True)
        result = await (prompt | llm | JsonOutputParser()).ainvoke({
            "context": context_text[:2000],
            "answer": answer[:500],
        })
        grounded = bool(result.get("grounded", True))
        score = float(result.get("score", 1.0))
        issue = result.get("issue")
        return {
            "passed": grounded,
            "score": score,
            "reason": issue,
        }
    except Exception:
        threshold = 0.3
        passed = overlap >= threshold
        return {
            "passed": passed,
            "score": overlap,
            "reason": f"Low context overlap: {overlap:.2f}" if not passed else None,
        }
