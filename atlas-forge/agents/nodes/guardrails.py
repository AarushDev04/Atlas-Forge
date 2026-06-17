"""Guardrails node — final safety check before response is sent to user."""

from __future__ import annotations

import structlog

from agents.state import AgentState, GuardrailResult
from guardrails.output.hallucination import check_hallucination
from guardrails.output.toxicity import check_toxicity
from guardrails.output.schema import validate_schema

log = structlog.get_logger(__name__)


async def guardrails_node(state: AgentState) -> dict:
    """Apply output guardrails to the synthesised answer."""
    answer = state.get("answer", "")
    query = state.get("query", "")
    context = state.get("reranked_chunks", [])

    issues: list[str] = []

    # Hallucination check
    try:
        hall_result = await check_hallucination(answer, context)
        if not hall_result["passed"]:
            issues.append(f"Hallucination risk: {hall_result['reason']}")
    except Exception as exc:
        log.warning("guardrails.hallucination_check_failed", error=str(exc))

    # Toxicity check
    try:
        tox_result = await check_toxicity(answer)
        if not tox_result["passed"]:
            issues.append(f"Toxicity: {tox_result['reason']}")
    except Exception as exc:
        log.warning("guardrails.toxicity_check_failed", error=str(exc))

    # Schema validation
    try:
        schema_result = validate_schema(state)
        if not schema_result["passed"]:
            issues.append(f"Schema: {schema_result['reason']}")
    except Exception as exc:
        log.warning("guardrails.schema_check_failed", error=str(exc))

    passed = len(issues) == 0
    result: GuardrailResult = {
        "passed": passed,
        "blocked_reason": "; ".join(issues) if issues else None,
        "sanitized_query": None,
    }

    log.info("guardrails.result", passed=passed, issues=len(issues))
    return {"guardrail_result": result}
