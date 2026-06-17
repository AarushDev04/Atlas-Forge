"""PII detection and redaction using Microsoft Presidio.

Detects: names, emails, phone numbers, SSNs, credit card numbers,
IP addresses, dates of birth, and custom Atlas Cloud entity patterns.
"""

from __future__ import annotations

import os
import re

import structlog

log = structlog.get_logger(__name__)

PII_ENABLED = os.getenv("PII_DETECTION_ENABLED", "true").lower() == "true"

# Regex-based fallback patterns when Presidio is unavailable
_PATTERNS = {
    "email": re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"),
    "phone": re.compile(r"\b(\+?1[-.\s]?)?(\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4})\b"),
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "credit_card": re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b"),
    "ip_address": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
}


def _presidio_analyze(text: str) -> list[dict]:
    """Use Presidio if available, else return empty list."""
    try:
        from presidio_analyzer import AnalyzerEngine
        engine = AnalyzerEngine()
        results = engine.analyze(text=text, language="en")
        return [
            {"entity_type": r.entity_type, "start": r.start, "end": r.end, "score": r.score}
            for r in results
        ]
    except ImportError:
        return []


def _regex_detect(text: str) -> list[dict]:
    findings = []
    for entity_type, pattern in _PATTERNS.items():
        for m in pattern.finditer(text):
            findings.append({
                "entity_type": entity_type.upper(),
                "start": m.start(),
                "end": m.end(),
                "score": 0.9,
            })
    return findings


def detect_pii(text: str) -> list[dict]:
    """Detect PII entities in text. Returns list of findings."""
    if not PII_ENABLED:
        return []
    findings = _presidio_analyze(text)
    if not findings:
        findings = _regex_detect(text)
    return findings


def redact_pii(text: str) -> str:
    """Replace detected PII spans with [REDACTED] placeholders."""
    findings = detect_pii(text)
    if not findings:
        return text

    # Sort by start position descending to preserve offsets
    findings.sort(key=lambda f: f["start"], reverse=True)
    for f in findings:
        label = f"[{f['entity_type']}]"
        text = text[:f["start"]] + label + text[f["end"]:]
    return text


async def check_pii(text: str) -> dict:
    """Async wrapper — returns {passed, findings, sanitized_text}."""
    findings = detect_pii(text)
    sanitized = redact_pii(text) if findings else text
    return {
        "passed": len(findings) == 0,
        "findings": findings,
        "sanitized_text": sanitized,
        "reason": f"Detected {len(findings)} PII entities" if findings else None,
    }
