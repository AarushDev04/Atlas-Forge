"""Ragas evaluation suite.

Measures:
- Faithfulness: are claims supported by context?
- Answer Relevancy: does the answer address the question?
- Context Precision: are retrieved chunks relevant?
- Context Recall: does the context cover the ground truth?

Usage:
    python -m evals.ragas_suite
    python -m evals.ragas_suite --limit 50
    python -m evals.ragas_suite --golden datasets/evals/golden/golden_questions.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

import structlog

log = structlog.get_logger(__name__)

# Real golden set (JSONL) — used by default; falls back to the legacy path.
_DEFAULT_GOLDEN_PATH = Path("datasets/evals/golden/golden_questions.jsonl")
_LEGACY_GOLDEN_PATH = Path("evals/datasets/golden_set.json")


def load_golden_set(path: Path) -> list[dict[str, Any]]:
    """Load and normalise a golden evaluation set.

    Supports:
    - JSONL format (one JSON object per line) — produced by the real dataset generator
    - JSON array format — produced by generate_golden_set.py

    Field normalisation applied to every entry:
    - ``answer``   → ``ground_truth``  (real dataset uses ``answer``)
    - ``category`` → ``question_type`` (real dataset uses ``category``)

    Falls back to ``_LEGACY_GOLDEN_PATH`` if ``path`` is not found.
    """
    resolved = path
    if not resolved.exists():
        if _LEGACY_GOLDEN_PATH.exists():
            log.warning(
                "ragas.golden_path_not_found",
                tried=str(path),
                fallback=str(_LEGACY_GOLDEN_PATH),
            )
            resolved = _LEGACY_GOLDEN_PATH
        else:
            raise FileNotFoundError(
                f"Golden dataset not found at '{path}' or fallback '{_LEGACY_GOLDEN_PATH}'"
            )

    raw_items: list[dict[str, Any]] = []
    suffix = resolved.suffix.lower()

    with open(resolved, encoding="utf-8") as f:
        if suffix == ".jsonl":
            for line in f:
                line = line.strip()
                if line:
                    raw_items.append(json.loads(line))
        else:
            data = json.load(f)
            if isinstance(data, list):
                raw_items = data
            else:
                raw_items = [data]

    normalised: list[dict[str, Any]] = []
    for item in raw_items:
        entry = dict(item)
        # Normalise field names from the real dataset to the internal schema names
        if "answer" in entry and "ground_truth" not in entry:
            entry["ground_truth"] = entry.pop("answer")
        if "category" in entry and "question_type" not in entry:
            entry["question_type"] = entry.pop("category")
        normalised.append(entry)

    log.info("ragas.golden_loaded", path=str(resolved), count=len(normalised))
    return normalised


async def run_ragas_eval(
    golden_path: Path = _DEFAULT_GOLDEN_PATH,
    limit: int | None = None,
    output_path: Path = Path("evals/results/ragas_results.json"),
) -> dict:
    """Run Ragas evaluation against the golden dataset.

    Returns:
        Dict with aggregate scores for each metric.
    """
    from agents.graph import graph

    golden_set = load_golden_set(golden_path)

    if limit:
        golden_set = golden_set[:limit]

    log.info("ragas.start", questions=len(golden_set))

    questions: list[str] = []
    ground_truths: list[str] = []
    answers: list[str] = []
    contexts: list[list[str]] = []

    for item in golden_set:
        q = item.get("question", "")
        gt = item.get("ground_truth", "")

        try:
            result = await graph.ainvoke(
                {
                    "query": q,
                    "conversation_id": f"eval-{item.get('id', 'unknown')}",
                    "messages": [],
                    "filters": None,
                    # Cache / telemetry bootstrap
                    "cache_hit": False,
                    "cache_type": "miss",
                    "context_safe": True,
                    "raw_context": None,
                    "compressed_context": None,
                    "metadata_filters": None,
                    "active_filters": None,
                    "telemetry": [],
                },
                config={"configurable": {"thread_id": f"eval-{item.get('id', 'unknown')}"}},
            )
            answer = result.get("answer", "")
            chunks = result.get("reranked_chunks", [])
            context = [c.get("content", "") for c in chunks[:5]]
        except Exception as exc:
            log.warning("ragas.agent_failed", question=q[:60], error=str(exc))
            answer = ""
            context = []

        questions.append(q)
        ground_truths.append(gt)
        answers.append(answer)
        contexts.append(context)

    # Score with Ragas
    try:
        from ragas import evaluate
        from ragas.metrics import (
            faithfulness,
            answer_relevancy,
            context_precision,
            context_recall,
        )
        from datasets import Dataset

        dataset = Dataset.from_dict({
            "question": questions,
            "answer": answers,
            "contexts": contexts,
            "ground_truth": ground_truths,
        })

        result = evaluate(
            dataset,
            metrics=[faithfulness, answer_relevancy, context_precision, context_recall],
        )
        scores = {
            "faithfulness": float(result["faithfulness"]),
            "answer_relevancy": float(result["answer_relevancy"]),
            "context_precision": float(result["context_precision"]),
            "context_recall": float(result["context_recall"]),
            "n_questions": len(questions),
        }

    except Exception as exc:
        log.error("ragas.scoring_failed", error=str(exc))
        scores = {"error": str(exc), "n_questions": len(questions)}

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(scores, f, indent=2)

    log.info("ragas.complete", **{k: round(v, 4) if isinstance(v, float) else v
                                  for k, v in scores.items()})
    return scores


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--golden",
        default=str(_DEFAULT_GOLDEN_PATH),
        help="Path to golden set (.jsonl or .json)",
    )
    args = parser.parse_args()
    asyncio.run(run_ragas_eval(Path(args.golden), limit=args.limit))
