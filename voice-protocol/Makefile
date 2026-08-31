#          Voice Protocol
#
# `make help` lists every target. The common path is:
#   make setup     # .env + python venv + npm install
#   make dev       # full stack in Docker (add AI workers with `make dev-ai`)

SHELL := /bin/bash
.DEFAULT_GOAL := help

COMPOSE ?= docker compose
API_DIR := apps/api
WEB_DIR := apps/web
VENV := $(API_DIR)/.venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip

.PHONY: help
help: ## Show this help
	@grep -hE '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'

# --- setup ------------------------------------------------------------------

.PHONY: setup
setup: .env venv node_modules ## Create .env, the python venv and node_modules

.env:
	@cp .env.example .env
	@./scripts/generate-secrets.sh --write
	@echo "Created .env with freshly generated secrets. Set HF_TOKEN before running diarization."

.PHONY: venv
venv: $(VENV)/bin/activate

$(VENV)/bin/activate: $(API_DIR)/pyproject.toml
	python3 -m venv $(VENV)
	$(PIP) install --upgrade pip
	$(PIP) install -e "$(API_DIR)[dev]"
	@touch $(VENV)/bin/activate

.PHONY: venv-ai
venv-ai: venv ## Add the heavy AI extras to the local venv (torch, whisper, pyannote)
	$(PIP) install -e "$(API_DIR)[ai]"

node_modules: package-lock.json
	npm ci
	@touch node_modules

# --- docker stack -----------------------------------------------------------

.PHONY: dev
dev: .env ## Start the stack without the AI workers (fast build)
	$(COMPOSE) up --build -d postgres redis minio minio-init migrate api worker-media worker-analysis worker-maintenance beat web
	@echo "web  http://localhost:3000"
	@echo "api  http://localhost:8000/docs"
	@echo "minio console http://localhost:9001"

.PHONY: dev-ai
dev-ai: .env ## Start the full stack including transcription and diarization workers
	$(COMPOSE) --profile ai up --build -d

.PHONY: down
down: ## Stop the stack, keeping volumes
	$(COMPOSE) --profile ai down

.PHONY: clean
clean: ## Stop the stack and delete all data (database, objects, models)
	$(COMPOSE) --profile ai down -v

.PHONY: logs
logs: ## Tail logs (make logs SERVICE=api)
	$(COMPOSE) logs -f $(SERVICE)

.PHONY: ps
ps: ## Show container status
	$(COMPOSE) ps

.PHONY: shell-api
shell-api: ## Open a shell in the API container
	$(COMPOSE) exec api bash

.PHONY: psql
psql: ## Open psql against the dev database
	$(COMPOSE) exec postgres psql -U voice -d voice_protocol

# --- database ---------------------------------------------------------------

.PHONY: migrate
migrate: ## Apply migrations inside the stack
	$(COMPOSE) run --rm migrate

.PHONY: migration
migration: ## Autogenerate a migration (make migration NAME="add x")
	@test -n "$(NAME)" || (echo "NAME is required: make migration NAME=\"add x\"" && exit 1)
	cd $(API_DIR) && ../../$(VENV)/bin/alembic revision --autogenerate -m "$(NAME)"

.PHONY: downgrade
downgrade: ## Roll back one migration
	cd $(API_DIR) && ../../$(VENV)/bin/alembic downgrade -1

.PHONY: seed
seed: ## Create the dev sign-in account (dev@voice-protocol.local / devpassword123)
	$(COMPOSE) run --rm --no-deps -v "$(PWD)/scripts:/scripts:ro" \
		api python /scripts/seed_dev_data.py

# --- local (non-docker) processes ------------------------------------------

.PHONY: api
api: venv ## Run the API on the host with autoreload
	cd $(API_DIR) && ../../$(VENV)/bin/uvicorn app.main:app --reload --port 8000

.PHONY: worker
worker: venv ## Run a worker on the host (make worker ROLE=transcription)
	cd $(API_DIR) && PATH="$(PWD)/$(VENV)/bin:$$PATH" WORKER_ROLE=$(or $(ROLE),all) \
		$(PWD)/infrastructure/docker/entrypoint-worker.sh

.PHONY: web
web: node_modules ## Run the Next.js dev server on the host
	npm run dev

# --- quality ----------------------------------------------------------------

.PHONY: lint
lint: lint-api lint-web ## Lint everything

.PHONY: lint-api
lint-api: venv
	$(VENV)/bin/ruff check $(API_DIR)
	$(VENV)/bin/ruff format --check $(API_DIR)

.PHONY: lint-web
lint-web: node_modules
	npm run lint --workspace @voice-protocol/web

.PHONY: format
format: venv node_modules ## Auto-format python and typescript
	$(VENV)/bin/ruff check --fix $(API_DIR)
	$(VENV)/bin/ruff format $(API_DIR)

.PHONY: typecheck
typecheck: typecheck-api typecheck-web ## Type-check everything

.PHONY: typecheck-api
typecheck-api: venv
	cd $(API_DIR) && ../../$(VENV)/bin/mypy app

.PHONY: typecheck-web
typecheck-web: node_modules
	npm run typecheck --workspaces --if-present

.PHONY: test
test: test-api test-web ## Run all tests

.PHONY: test-api
test-api: venv
	cd $(API_DIR) && ../../$(VENV)/bin/pytest

.PHONY: test-web
test-web: node_modules
	npm run test --workspace @voice-protocol/web

.PHONY: build-web
build-web: node_modules ## Production build of the frontend
	npm run build

.PHONY: verify
verify: ## Everything CI runs, in one command
	./scripts/verify.sh

# --- images -----------------------------------------------------------------

.PHONY: build-images
build-images: ## Build all production images locally
	docker build -f infrastructure/docker/api.Dockerfile -t voice-protocol/api:local .
	docker build -f infrastructure/docker/web.Dockerfile -t voice-protocol/web:local .
	docker build -f infrastructure/docker/worker-ai.Dockerfile -t voice-protocol/worker-ai:local .

.PHONY: warm-models
warm-models: ## Pre-download the whisper and pyannote weights into the models volume
	$(COMPOSE) --profile ai run --rm -e WORKER_ROLE=all worker-transcription \
		python /usr/local/bin/warm-models.py
