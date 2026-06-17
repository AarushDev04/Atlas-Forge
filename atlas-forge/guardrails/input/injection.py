"""SQL and code injection detection for tool-call inputs."""

from __future__ import annotations

import re

_SQL_PATTERNS = [
    re.compile(r"\b(DROP|DELETE|TRUNCATE|ALTER|INSERT|UPDATE)\b.*\b(TABLE|DATABASE|FROM)\b", re.I),
    re.compile(r";\s*(DROP|DELETE|TRUNCATE)\b", re.I),
    re.compile(r"'.*OR.*'.*=.*'", re.I),
    re.compile(r"\bUNION\s+(ALL\s+)?SELECT\b", re.I),
    re.compile(r"--\s*$", re.M),   # SQL comment injection
]


def check_sql_injection(text: str) -> dict:
    """Check for SQL injection patterns in tool call inputs."""
    findings = []
    for pattern in _SQL_PATTERNS:
        if pattern.search(text):
            findings.append({"type": "sql_injection", "pattern": pattern.pattern[:40]})

    return {
        "passed": len(findings) == 0,
        "findings": findings,
        "reason": "SQL injection pattern detected" if findings else None,
    }


async def check_injection(text: str) -> dict:
    """Combined injection check."""
    sql = check_sql_injection(text)
    return {
        "passed": sql["passed"],
        "findings": sql["findings"],
        "reason": sql["reason"],
    }
