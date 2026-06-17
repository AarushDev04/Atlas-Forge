"""OpenTelemetry distributed tracing setup.

Creates spans for every major operation:
- agent graph node execution
- retrieval (dense, sparse, graph)
- fusion and reranking
- LLM calls
- guardrail checks

Export target: OTLP gRPC → Jaeger / any OTLP-compatible backend.
"""

from __future__ import annotations

import functools
import time
from typing import Callable, Any

import structlog

log = structlog.get_logger(__name__)

_tracer = None


def get_tracer():
    global _tracer
    if _tracer is None:
        try:
            from opentelemetry import trace
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import BatchSpanProcessor
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
            from opentelemetry.sdk.resources import Resource
            import os

            resource = Resource.create({"service.name": "atlas-forge"})
            provider = TracerProvider(resource=resource)

            endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317")
            exporter = OTLPSpanExporter(endpoint=endpoint)
            provider.add_span_processor(BatchSpanProcessor(exporter))
            trace.set_tracer_provider(provider)
            _tracer = trace.get_tracer("atlas-forge")
            log.info("otel.tracer_initialised", endpoint=endpoint)
        except Exception as exc:
            log.warning("otel.init_failed", error=str(exc))
            _tracer = "unavailable"
    return _tracer if _tracer != "unavailable" else None


def traced(span_name: str):
    """Decorator to wrap an async function in an OpenTelemetry span."""
    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        async def wrapper(*args, **kwargs):
            tracer = get_tracer()
            if not tracer:
                return await fn(*args, **kwargs)

            from opentelemetry import trace
            with tracer.start_as_current_span(span_name) as span:
                start = time.time()
                try:
                    result = await fn(*args, **kwargs)
                    span.set_attribute("success", True)
                    return result
                except Exception as exc:
                    span.record_exception(exc)
                    span.set_attribute("success", False)
                    raise
                finally:
                    span.set_attribute("latency_ms", (time.time() - start) * 1000)
        return wrapper
    return decorator
