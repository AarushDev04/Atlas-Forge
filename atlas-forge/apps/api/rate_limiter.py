"""Shared SlowAPI rate limiter instance.

Import this in any router to apply per-endpoint rate limits:

    from apps.api.rate_limiter import limiter

    @router.post("/heavy-route")
    @limiter.limit("20/minute")
    async def heavy_route(request: Request, body: MyBodyModel):
        ...

Key function:
    ``get_real_ip`` reads the *first* address in X-Forwarded-For so the
    rate limit is applied against the real client IP, not the ALB / nginx
    reverse-proxy IP that appears as request.client.host.

    Uvicorn must be started with ``--proxy-headers --forwarded-allow-ips=*``
    (already set in Dockerfile.api) for Starlette to populate
    request.headers["X-Forwarded-For"] from the upstream proxy.

Rate limits (per real client IP):
  POST /query       → 20/minute  (multiple LLM calls per request)
  POST /ingest      → 5/hour     (full corpus re-indexing)
  POST /eval/run    → 3/hour     (runs entire eval suite)
  POST /feedback    → 120/minute (lightweight log write)
  Default           → 200/minute
"""

from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request


def get_real_ip(request: Request) -> str:
    """Return the real client IP, honouring X-Forwarded-For from ALB / nginx.

    X-Forwarded-For format: ``client, proxy1, proxy2``
    We take the leftmost (real originating) IP.
    Falls back to ``request.client.host`` when the header is absent (dev mode).
    """
    forwarded_for = request.headers.get("X-Forwarded-For", "")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return get_remote_address(request)


limiter = Limiter(
    key_func=get_real_ip,
    default_limits=["200/minute"],
)
