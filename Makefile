.PHONY: check lint typecheck test e2e fmt dev image

UV ?= uv

# lint + typing + tests (before every commit)
check: lint typecheck test

lint:
	$(UV) run ruff check src tests tools
	$(UV) run ruff format --check src tests tools

typecheck:
	$(UV) run mypy src

test:
	$(UV) run pytest -m "not e2e and not kura_live and not ollama_live"

# Browser tests (Playwright, Chromium) — before each version
e2e:
	$(UV) run pytest -m e2e

fmt:
	$(UV) run ruff format src tests
	$(UV) run ruff check --fix src tests

# Dev server on port 4580 (D-17), data in ./data/dev, env from .env
dev:
	set -a; . ./.env; set +a; CLASSY_DATA_DIR=./data/dev CLASSY_PORT=4580 CLASSY_HOST=127.0.0.1 \
	CLASSY_SECURE_COOKIES=false $(UV) run classy serve

image:
	docker build -f install/Dockerfile -t classy:dev .
