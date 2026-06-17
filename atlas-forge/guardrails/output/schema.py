"""Schema validation guardrail — ensures the answer has required structure."""

from __future__ import annotations

from agents.state import AgentState


def validate_schema(state: AgentState) -> dict:
    """Validate that the state has the required output fields."""
    issues = []

    answer = state.get("answer", "")
    if not answer or len(answer.strip()) < 10:
        issues.append("Answer is empty or too short.")

    confidence = state.get("confidence", None)
    if confidence is None or not isinstance(confidence, (int, float)):
        issues.append("Missing or invalid confidence score.")
    elif confidence < 0 or confidence > 1:
        issues.append(f"Confidence {confidence} out of range [0, 1].")

    return {
        "passed": len(issues) == 0,
        "reason": "; ".join(issues) if issues else None,
    }
