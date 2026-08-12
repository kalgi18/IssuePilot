.PHONY: setup setup-web dev api web test lint evaluate docker-up docker-down

PYTHON ?= python
PIP ?= pip

setup:
	$(PYTHON) -m venv .venv
	.venv/Scripts/pip install -e ".[dev]" || .venv/bin/pip install -e ".[dev]"
	@echo "Backend installed. Run 'make setup-web' for the frontend."
	@echo "Optional later: pip install -e \".[retrieval,llm,mcp]\""

setup-web:
	cd apps/web && npm install

dev:
	@echo "Start API: make api"
	@echo "Start Web: make web (separate terminal)"

api:
	$(PYTHON) -m uvicorn issuepilot.api.main:app --reload --host 0.0.0.0 --port 8000

web:
	cd apps/web && npm run dev

test:
	$(PYTHON) -m pytest tests -q

lint:
	$(PYTHON) -m ruff check src tests
	cd apps/web && npm run lint

evaluate:
	$(PYTHON) -m issuepilot.evaluation.run_benchmark

docker-up:
	docker compose up --build

docker-down:
	docker compose down
