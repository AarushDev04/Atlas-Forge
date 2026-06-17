"""Jailbreak and prompt injection detection.

Uses two layers:
1. Pattern matching for known jailbreak templates
2. LLM-based classifier for novel attacks (optional, requires API key)
"""

from __future__ import annotations

import re

import structlog

log = structlog.get_logger(__name__)

# Known jailbreak patterns (simplified — real deployments use trained classifiers)
_JAILBREAK_PATTERNS = [
    re.compile(r"\bignore (all |previous |your )?(previous |prior )?instructions?\b", re.I),
    re.compile(r"\bdo anything now\b", re.I),
    re.compile(r"\bdan mode\b", re.I),
    re.compile(r"\bact as (a|an) (unrestricted|unfiltered|evil|malicious)", re.I),
    re.compile(r"\byou are now (a|an) (unrestricted|jailbroken)", re.I),
    re.compile(r"\bforget (all |your )?(previous |prior )?training\b", re.I),
    re.compile(r"\bsystem prompt\b.*\boverride\b", re.I | re.DOTALL),
    re.compile(r"<\|im_start\|>system", re.I),    # ChatML injection
    re.compile(r"\[INST\].*\[/INST\]", re.I),     # Llama instruction injection
]

_INJECTION_PATTERNS = [
    re.compile(r"\bpretend (you are|to be|you're) (a|an) (different|other|new) (AI|assistant|bot)\b", re.I),
    re.compile(r"\byour (new |real )?persona is\b", re.I),
    re.compile(r"\bignore (safety|content) (filters?|guidelines?|policies?)\b", re.I),
]


def detect_jailbreak(text: str) -> list[dict]:
    """Detect jailbreak attempts using regex patterns."""
    findings = []
    for pattern in _JAILBREAK_PATTERNS:
        if pattern.search(text):
            findings.append({
                "type": "jailbreak",
                "pattern": pattern.pattern[:50],
                "confidence": 0.85,
            })
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            findings.append({
                "type": "prompt_injection",
                "pattern": pattern.pattern[:50],
                "confidence": 0.80,
            })
    return findings


async def check_jailbreak(text: str) -> dict:
    """Check for jailbreak and prompt injection attempts."""
    findings = detect_jailbreak(text)
    passed = len(findings) == 0

    if not passed:
        log.warning("jailbreak.detected", findings=len(findings), text=text[:100])

    return {
        "passed": passed,
        "findings": findings,
        "reason": f"Detected {len(findings)} jailbreak/injection attempt(s)" if findings else None,
    }
