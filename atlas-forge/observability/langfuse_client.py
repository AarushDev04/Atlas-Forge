"""Langfuse observability client.

Wraps the Langfuse SDK to provide a consistent interface for tracing
agent runs, scoring responses, and logging feedback.

Every agent invocation should start a trace here; every retrieval step
should create a span; every LLM call should be a generation event.
"""

from __future__ import annotations

import os
import time
from contextlib import contextmanager
from typing import Any

import structlog

log = structlog.get_logger(__name__)

_langfuse = None


def get_langfuse():
    """Lazy-initialise and return the Langfuse client singleton."""
    global _langfuse
    if _langfuse is None:
        try:
            from langfuse import Langfuse
            _langfuse = Langfuse(
                secret_key=os.getenv("LANGFUSE_SECRET_KEY", ""),
                public_key=os.getenv("LANGFUSE_PUBLIC_KEY", ""),
                host=os.getenv("LANGFUSE_HOST", "http://localhost:3000"),
            )
            log.info("langfuse.initialised")
        except Exception as exc:
            log.warning("langfuse.init_failed", error=str(exc))
            _langfuse = None
    return _langfuse


class TraceContext:
    """Context manager that wraps an agent run in a Langfuse trace."""

    def __init__(
        self,
        name: str,
        user_id: str | None = None,
        session_id: str | None = None,
        metadata: dict | None = None,
    ):
        self.name = name
        self.user_id = user_id
        self.session_id = session_id
        self.metadata = metadata or {}
        self.trace = None
        self._start = 0.0

    def __enter__(self) -> "TraceContext":
        self._start = time.time()
        client = get_langfuse()
        if client:
            self.trace = client.trace(
                name=self.name,
                user_id=self.user_id,
                session_id=self.session_id,
                metadata=self.metadata,
            )
        return self

    def __exit__(self, *_):
        elapsed = (time.time() - self._start) * 1000
        if self.trace:
            self.trace.update(metadata={"latency_ms": elapsed})

    @property
    def trace_id(self) -> str | None:
        return self.trace.id if self.trace else None

    def span(self, name: str, **kwargs) -> Any:
        if self.trace:
            return self.trace.span(name=name, **kwargs)
        return None

    def generation(
        self,
        name: str,
        model: str,
        prompt: str,
        completion: str,
        usage: dict | None = None,
    ) -> None:
        if self.trace:
            self.trace.generation(
                name=name,
                model=model,
                prompt=prompt,
                completion=completion,
                usage=usage,
            )

    def score(self, name: str, value: float, comment: str | None = None) -> None:
        """Log an evaluation score to the trace."""
        client = get_langfuse()
        if client and self.trace:
            client.score(
                trace_id=self.trace.id,
                name=name,
                value=value,
                comment=comment,
            )


def log_feedback(trace_id: str, rating: str, comment: str | None = None) -> None:
    """Log human feedback (thumbs up/down) to a Langfuse trace."""
    client = get_langfuse()
    if not client:
        return
    score_value = 1.0 if rating == "up" else 0.0
    try:
        client.score(
            trace_id=trace_id,
            name="human_feedback",
            value=score_value,
            comment=comment,
        )
        log.info("langfuse.feedback_logged", trace_id=trace_id, rating=rating)
    except Exception as exc:
        log.warning("langfuse.feedback_failed", error=str(exc))
