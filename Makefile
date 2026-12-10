# Atalhos dos dois loops de trabalho: desenvolvimento (HMR/reload) e
# produção (imagem imutável). Ver README.md.

.PHONY: help dev prod test lint build check

help: ## Lista os alvos disponíveis
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-6s\033[0m %s\n", $$1, $$2}'

dev: ## Backend com reload + frontend com HMR (http://localhost:5173)
	./scripts/dev.sh

prod: ## Build da imagem e app completo em http://localhost:8000
	docker compose up -d --build backend

test: ## Roda a suíte do backend
	uv run pytest

lint: ## Lint do frontend
	cd frontend && npm run lint

build: ## Build de produção do frontend
	cd frontend && npm run build

check: test lint build ## Validação exigida antes de PR
