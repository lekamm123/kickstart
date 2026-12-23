# FinAssist AI developer commands (spec Section 12)
# Requires: Python 3.12, uv (https://docs.astral.sh/uv/)

.PHONY: setup test test-live lint format typecheck coverage ingest evaluate demo demo-ui smoke demo-down clean help

setup: ## Install locked dependencies
	uv sync --locked --all-groups

test: ## Run the offline test suite
	uv run pytest

test-live: ## Call the real providers using keys from .env (OpenAI is billed)
	uv run pytest tests/live -m live -rs

lint: ## Ruff lint + format check
	uv run ruff check .
	uv run ruff format --check .

format: ## Apply ruff formatting
	uv run ruff format .
	uv run ruff check --fix .

typecheck: ## mypy
	uv run mypy app

coverage: ## Tests with coverage report
	uv run pytest --cov=app --cov-report=term-missing

ingest: ## Ingest the corpus into the Qdrant server at QDRANT_URL
	uv run python -m scripts.ingest_knowledge --manifest data/sources.yaml

evaluate: ## Run the benchmark and the held-out set (demo fixtures)
	uv run python -m evaluation.run_evaluation
	uv run python -m evaluation.run_evaluation --dataset evaluation/heldout.jsonl

demo: ## Run the API locally in demo mode (embedded Qdrant, no credentials)
	uv run uvicorn app.main:get_app --factory --port 8000

demo-ui: ## Run the Streamlit UI against a local API
	uv run streamlit run frontend/streamlit_app.py

smoke: ## Smoke-test a running local API
	uv run python scripts/smoke_test.py --base-url http://127.0.0.1:8000

demo-down: ## Stop the compose stack
	docker compose down

clean: ## Remove caches
	rm -rf .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov

help: ## List targets
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'
