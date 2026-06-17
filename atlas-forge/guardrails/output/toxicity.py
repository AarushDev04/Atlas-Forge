"""Toxicity detection using Detoxify (multilingual transformer model)."""

from __future__ import annotations

import os

import structlog

log = structlog.get_logger(__name__)

TOXICITY_THRESHOLD = float(os.getenv("TOXICITY_THRESHOLD", "0.7"))
_detoxify_model = None


def _get_model():
    global _detoxify_model
    if _detoxify_model is None:
        try:
            from detoxify import Detoxify
            _detoxify_model = Detoxify("original")
            log.info("toxicity.model_loaded")
        except ImportError:
            _detoxify_model = "unavailable"
    return _detoxify_model


async def check_toxicity(text: str) -> dict:
    """Check text for toxic content.

    Returns:
        {passed, max_score, scores, reason}
    """
    if not text:
        return {"passed": True, "max_score": 0.0, "scores": {}, "reason": None}

    import asyncio

    def _sync_check():
        model = _get_model()
        if model == "unavailable":
            return None
        try:
            results = model.predict(text[:1024])
            return {k: float(v) for k, v in results.items()}
        except Exception as exc:
            log.warning("toxicity.check_failed", error=str(exc))
            return None

    loop = asyncio.get_event_loop()
    scores = await loop.run_in_executor(None, _sync_check)

    if scores is None:
        return {"passed": True, "max_score": 0.0, "scores": {}, "reason": None}

    max_score = max(scores.values())
    max_label = max(scores, key=scores.get)
    passed = max_score < TOXICITY_THRESHOLD

    return {
        "passed": passed,
        "max_score": max_score,
        "scores": scores,
        "reason": f"{max_label}: {max_score:.3f}" if not passed else None,
    }
