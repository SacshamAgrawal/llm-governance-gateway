SHELL := /usr/bin/env bash
.DEFAULT_GOAL := help

-include .env
export

PRIMARY_MODELS   ?= qwen2.5:1.5b qwen2.5:3b
SECONDARY_MODELS ?= qwen2.5:0.5b

PYTHON_IMAGE := python:3.15.3-slim-trixie
UV_VERSION   := 0.14.0

.PHONY: help env config up down ps logs models health clean lock test

help: ## List targets
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

env: ## Create .env from .env.example if missing
	@test -f .env || cp .env.example .env

config: ## Validate docker-compose.yml
	docker compose config --quiet && echo "compose file OK"

up: env ## Start the stack and wait until healthy
	docker compose up -d --wait

down: ## Stop the stack (keeps volumes and models)
	docker compose down

ps: ## Show service status
	docker compose ps

logs: ## Follow logs (svc=<name> for one service)
	docker compose logs -f $(svc)

models: ## Pull models into the Ollama volumes
	@for m in $(PRIMARY_MODELS);   do docker compose exec -T ollama-primary   ollama pull $$m; done
	@for m in $(SECONDARY_MODELS); do docker compose exec -T ollama-secondary ollama pull $$m; done

health: ## Day 1 check: services healthy and models present (SKIP_MODELS=1 to skip models)
	@./scripts/check-health.sh

lock: ## Resolve gateway dependencies into gateway/uv.lock (in Docker)
	docker run --rm -v "$(CURDIR)/gateway:/app" -w /app $(PYTHON_IMAGE) \
	  sh -c "pip install -q --root-user-action=ignore uv==$(UV_VERSION) && uv lock"

test: ## Lint, type-check and unit-test the gateway (image test stage)
	docker build --target test -t sentinel-gateway:test gateway

clean: ## Stop and DELETE volumes (models must be pulled again)
	docker compose down -v
