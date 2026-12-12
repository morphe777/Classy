.PHONY: check lint typecheck test e2e fmt dev image web web-deps

UV ?= uv

PNPM ?= pnpm -C web

# lint + typing + tests, back and front (before every commit)
check: lint typecheck test

lint: web-deps
	$(UV) run ruff check src tests tools
	$(UV) run ruff format --check src tests tools
	$(PNPM) exec biome check .

typecheck: web-deps
	$(UV) run mypy src
	$(PNPM) exec tsc -p tsconfig.json

web-deps:
	$(PNPM) install --frozen-lockfile --silent

# The React front (D-31), built to web/dist and served by `classy serve`
web: web-deps
	$(PNPM) build

test:
	$(UV) run pytest -m "not e2e and not kura_live and not ollama_live"

# Browser tests (Playwright, Chromium) — before each version
e2e: web
	$(UV) run pytest -m e2e

fmt:
	$(UV) run ruff format src tests
	$(UV) run ruff check --fix src tests
	$(PNPM) exec biome check --write .

# Dev server on port 4580 (D-17), data and settings in ./data/dev (D-26), with the front built.
# Front with live reload: `pnpm -C web dev` (port 4581, API sent to 4580).
dev: web
	CLASSY_DATA_DIR=./data/dev CLASSY_PORT=4580 CLASSY_HOST=127.0.0.1 CLASSY_SECURE_COOKIES=false \
	$(UV) run classy serve

image:
	docker build -f install/Dockerfile -t classy:dev .
