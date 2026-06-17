"""Generation quality metrics beyond Ragas defaults."""

from __future__ import annotations

import re


def token_f1(prediction: str, ground_truth: str) -> float:
    """Token-level F1 score between prediction and ground truth.

    Same metric used in SQuAD evaluation.
    """
    def tokenize(text: str) -> list[str]:
        return re.findall(r"\b\w+\b", text.lower())

    pred_tokens = tokenize(prediction)
    gt_tokens = tokenize(ground_truth)

    if not pred_tokens or not gt_tokens:
        return float(pred_tokens == gt_tokens)

    common = set(pred_tokens) & set(gt_tokens)
    if not common:
        return 0.0

    precision = sum(min(pred_tokens.count(t), gt_tokens.count(t)) for t in common) / len(pred_tokens)
    recall = sum(min(pred_tokens.count(t), gt_tokens.count(t)) for t in common) / len(gt_tokens)

    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def citation_coverage(citations: list[dict], expected_doc_ids: list[str]) -> float:
    """Fraction of expected source documents that appear in citations."""
    if not expected_doc_ids:
        return 1.0
    cited_ids = {c.get("doc_id", "") for c in citations}
    return len(cited_ids & set(expected_doc_ids)) / len(expected_doc_ids)


def answer_length_score(answer: str, min_words: int = 20, max_words: int = 500) -> float:
    """Penalise answers that are too short or too long."""
    words = len(answer.split())
    if words < min_words:
        return words / min_words
    if words > max_words:
        return max_words / words
    return 1.0
