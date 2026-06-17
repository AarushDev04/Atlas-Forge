.PHONY: help install dev infra-up infra-down ingest eval lint test format clean docker-build-api docker-build-frontend docker-build

PYTHON := python
UV := uv
COMPOSE := docker compose

help:
	@echo "Atlas Forge — Development Commands"
	@echo ""
	@echo "  install      Install all Python dependencies via uv"
	@echo "  dev          Start FastAPI dev server (hot reload)"
	@echo "  infra-up     Start all Docker infra services"
	@echo "  infra-down   Stop all Docker infra services"
	@echo "  ingest       Run full ingestion pipeline"
	@echo "  gen-corpus   Generate synthetic corpus (600 docs)"
	@echo "  eval         Run full eval suite (Ragas + DeepEval)"
	@echo "  lint         Run ruff linter + mypy"
	@echo "  format       Auto-fix formatting with ruff"
	@echo "  test         Run unit + integration tests"
	@echo "  test-unit    Run unit tests only"
	@echo "  clean              Remove build artifacts and caches"
	@echo "  docker-build-api   Build API Docker image (non-root, healthcheck, proxy-headers)"
	@echo "  docker-build-frontend  Build frontend Docker image (nginx SPA, VITE_API_KEY=<key>)"
	@echo "  docker-build       Build both images"

install:
	$(UV) sync --extra all

dev:
	$(UV) run uvicorn apps.api.main:app --host 0.0.0.0 --port 8080 --reload

infra-up:
	$(COMPOSE) -f docker-compose.yml up -d
	@echo "Waiting for services to be healthy..."
	@sleep 10
	@echo "Infra ready. Run 'make ingest' to populate indexes."

infra-down:
	$(COMPOSE) -f docker-compose.yml down

infra-logs:
	$(COMPOSE) -f docker-compose.yml logs -f

gen-corpus:
	$(UV) run python datasets/generate_corpus.py

ingest:
	$(UV) run python -m rag.ingestion.pipeline --source datasets/

eval:
	$(UV) run python -m evals.ragas_suite
	$(UV) run python -m evals.deepeval_suite

eval-retrieval:
	$(UV) run python -m evals.metrics.retrieval

lint:
	$(UV) run ruff check .
	$(UV) run mypy agents/ rag/ memory/ guardrails/ evals/ observability/ apps/api/

format:
	$(UV) run ruff check --fix .
	$(UV) run ruff format .

test:
	$(UV) run pytest tests/ -v

test-unit:
	$(UV) run pytest tests/unit/ -v

test-integration:
	$(UV) run pytest tests/integration/ -v --timeout=60

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .mypy_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	rm -rf htmlcov/ .coverage coverage.xml

# ── Docker build targets ───────────────────────────────────────────────────────

docker-build-api:
	docker build -f infrastructure/docker/Dockerfile.api -t atlas-forge-api:latest .

docker-build-frontend:
	@if [ -z "$(VITE_API_KEY)" ]; then echo "ERROR: set VITE_API_KEY=<secret> before building"; exit 1; fi
	docker build -f infrastructure/docker/Dockerfile.frontend \
		--build-arg VITE_API_KEY=$(VITE_API_KEY) \
		-t atlas-forge-frontend:latest .

docker-build: docker-build-api docker-build-frontend
	@echo "Both images built. Push to ECR:"
	@echo "  docker tag atlas-forge-api:latest <account>.dkr.ecr.<region>.amazonaws.com/atlas-forge-api:latest"
	@echo "  docker push <account>.dkr.ecr.<region>.amazonaws.com/atlas-forge-api:latest"
