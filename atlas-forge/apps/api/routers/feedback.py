"""POST /api/v1/feedback — submit human thumbs up/down feedback."""

from __future__ import annotations

import uuid
from typing import Literal

import structlog
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, field_validator

from apps.api.rate_limiter import limiter

from observability.langfuse_client import log_feedback as langfuse_feedback
from observability.metrics import feedback_total

log = structlog.get_logger(__name__)
router = APIRouter()


class FeedbackRequest(BaseModel):
    conversation_id: str
    trace_id: str | None = None
    question: str
    answer: str
    rating: Literal["up", "down"]
    comment: str | None = None


class FeedbackResponse(BaseModel):
    status: str
    feedback_id: str


@router.post("/feedback", response_model=FeedbackResponse)
@limiter.limit("120/minute")
async def submit_feedback(request: Request, body: FeedbackRequest) -> FeedbackResponse:
    """Record human feedback for a query-answer pair."""
    feedback_id = str(uuid.uuid4())

    if body.trace_id:
        langfuse_feedback(body.trace_id, body.rating, body.comment)

    feedback_total.labels(rating=body.rating).inc()

    log.info(
        "feedback.received",
        rating=body.rating,
        conversation_id=body.conversation_id,
        feedback_id=feedback_id,
    )

    return FeedbackResponse(status="recorded", feedback_id=feedback_id)
