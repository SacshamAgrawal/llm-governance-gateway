# Sentinel: LLM governance gateway

OpenAI-compatible LLM gateway with per-team token budgets, secret and PII guardrails (gitleaks
rules + Presidio), model routing with fallback, and OpenTelemetry observability. Runs locally on
Docker Compose with open models on CPU. 2-week POC, not a production deployment.

Design notes: [docs/architecture.md](docs/architecture.md) · Decisions: [docs/adr/](docs/adr/)

## Quick start

Requirements: Docker with about 10 GB of memory and 12 GB of free disk.

```bash
cp .env.example .env
make up        # redis, presidio-analyzer, ollama-primary, ollama-secondary
make models    # qwen2.5:1.5b + 3b (primary), 0.5b (secondary), about 3.3 GB
make health    # every service healthy, every model present
```

`make help` lists all targets.

## Status

| Day | Focus | State |
|-----|-------|-------|
| 1 | Foundations: Compose, health checks, models, design notes | in progress |
| 2 | Gateway core | – |
| 3 | Keys, routing, fallback | – |
| 4 | Budgets and limits | – |
| 5 | Guardrails L1 + policy | – |
| 6 | Guardrails L2 | – |
| 7 | Evaluation | – |
| 8 | Telemetry | – |
| 9 | Hardening and dry run | – |
| 10 | Demo | – |
