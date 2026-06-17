"""Integration tests for the FastAPI endpoints."""

import pytest
from httpx import AsyncClient, ASGITransport
from apps.api.main import app


@pytest.mark.asyncio
async def test_health():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


@pytest.mark.asyncio
async def test_ingest_status():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/ingest/status")
    assert response.status_code == 200
    data = response.json()
    assert "running" in data


@pytest.mark.asyncio
async def test_eval_results():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/eval/results")
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_feedback_endpoint():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/api/v1/feedback", json={
            "conversation_id": "test-conv-1",
            "trace_id": None,
            "question": "What is the rate limit?",
            "answer": "The rate limit is 1000 req/min.",
            "rating": "up",
        })
    assert response.status_code == 200
    assert response.json()["status"] == "recorded"
