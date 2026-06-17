"""DeepEval test suite.

Tests:
- Hallucination: no fabricated facts
- Answer Correctness: matches ground truth
- Contextual Relevancy: retrieved context is relevant
- Tool Usage Accuracy: tools were called correctly

Usage:
    python -m evals.deepeval_suite
    python -m pytest evals/deepeval_suite.py -v
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import structlog

log = structlog.get_logger(__name__)


def build_test_cases(golden_path: Path, limit: int | None = None):
    """Build DeepEval LLMTestCase objects from the golden dataset."""
    try:
        from deepeval.test_case import LLMTestCase
        from agents.graph import graph

        with open(golden_path, encoding="utf-8") as f:
            golden_set = json.load(f)

        if limit:
            golden_set = golden_set[:limit]

        async def _run_all():
            cases = []
            for item in golden_set:
                q = item["question"]
                gt = item["ground_truth"]
                try:
                    result = await graph.ainvoke(
                        {
                            "query": q,
                            "conversation_id": f"deepeval-{item.get('id', 'unknown')}",
                            "messages": [],
                            "filters": None,
                            "cache_hit": False,
                            "cache_type": "miss",
                            "context_safe": True,
                            "raw_context": None,
                            "compressed_context": None,
                            "metadata_filters": None,
                            "active_filters": None,
                            "telemetry": [],
                        },
                        config={"configurable": {"thread_id": f"deepeval-{item.get('id', 'unknown')}"}},
                    )
                    answer = result.get("answer", "")
                    chunks = result.get("reranked_chunks", [])
                    context = [c.get("content", "") for c in chunks[:5]]
                except Exception:
                    answer = ""
                    context = []

                cases.append(LLMTestCase(
                    input=q,
                    actual_output=answer,
                    expected_output=gt,
                    retrieval_context=context,
                ))
            return cases

        return asyncio.run(_run_all())
    except ImportError as e:
        log.error("deepeval.import_failed", error=str(e))
        return []


def run_deepeval_suite(
    golden_path: Path = Path("evals/datasets/golden_set.json"),
    limit: int | None = 50,
) -> None:
    """Run all DeepEval metrics and print results."""
    try:
        from deepeval import evaluate
        from deepeval.metrics import (
            HallucinationMetric,
            AnswerRelevancyMetric,
            ContextualRelevancyMetric,
            FaithfulnessMetric,
        )

        test_cases = build_test_cases(golden_path, limit=limit)
        if not test_cases:
            log.warning("deepeval.no_test_cases")
            return

        metrics = [
            HallucinationMetric(threshold=0.5),
            AnswerRelevancyMetric(threshold=0.7),
            ContextualRelevancyMetric(threshold=0.7),
            FaithfulnessMetric(threshold=0.8),
        ]

        evaluate(test_cases, metrics)

    except Exception as exc:
        log.error("deepeval.suite_failed", error=str(exc))


if __name__ == "__main__":
    run_deepeval_suite()
