# Sentinel: design notes

Sentinel is an OpenAI-compatible gateway between internal callers and LLMs. It identifies the
calling team, enforces budgets and rate limits, blocks secrets and masks personal data, routes by
alias with fallback, and emits metrics and traces. Scope: a 2-week local POC on Docker Compose,
not a production deployment.

## Request pipeline

Every `POST /v1/chat/completions` passes through ordered stages. Each stage is a small class with
one job, so stages can be tested alone and traced as one span each.

| # | Stage | Input → output | Failure |
|---|-------|----------------|---------|
| 1 | Authenticate | API key → `team` | 401 |
| 2 | Guardrails | messages → findings → block / mask / flag / allow | 400 `policy_violation` |
| 3 | Budget | team, est. tokens → reservation | 429 + remaining balance |
| 4 | Route | alias (`fast`, `smart`, `auto`) → ordered targets | 400 unknown model |
| 5 | Model call | targets → stream; fall back before first token | 503 with targets tried |
| 6 | Usage | actual tokens → settle, metrics, headers | always runs (`finally`) |

## Components

| Service | Role | State |
|---------|------|-------|
| gateway | pipeline above (FastAPI) | stateless; config read-only |
| redis | budget counters, rate-limit windows (Lua) | volume |
| presidio-analyzer | L2 personal-data detection | none |
| ollama-primary | `qwen2.5:1.5b` (fast), `qwen2.5:3b` (smart) | model volume |
| ollama-secondary | `qwen2.5:0.5b` (fallback) | model volume |
| otel-collector, tempo, prometheus, grafana | telemetry (Day 8) | volumes |

Only the gateway (8080) and Grafana (3000) publish host ports.

## Decisions

Recorded as ADRs in [`adr/`](adr/):

1. [Pipeline of stages in one process](adr/0001-request-pipeline.md)
2. [Atomic budgets with Redis Lua reserve and settle](adr/0002-atomic-budgets.md)
3. [Layered guardrails with explicit failure modes](adr/0003-layered-guardrails.md)
4. [Fallback only before the first token](adr/0004-fallback-before-first-token.md)
5. [Thin provider layer, pinned dependencies](adr/0005-provider-layer-and-supply-chain.md)

## Open questions (decide before the day that needs them)

| Question | Needed by | Leaning |
|----------|-----------|---------|
| How are prompt tokens estimated for reserve and `auto` routing? | Day 3 | Qwen tokenizer file baked into the image; `chars/3` fallback |
| Default `max_tokens` when the caller sends none? | Day 4 | Per-alias cap in `routing.yaml` |
| Rate-limit algorithm? | Day 4 | Sliding window in Lua (ZSET per key) |
| How are overlapping L1/L2 spans merged? | Day 6 | Longest span wins, SECRET beats PII |
| Same value in several messages gets the same placeholder? | Day 6 | Yes: one replacer per request |
| Fake secrets in the eval set vs. GitHub push protection? | Day 7 | Generate at test time from templates; never commit realistic tokens |

## Repository layout (target)

```
.
├── docker-compose.yml        # whole stack, pinned images
├── Makefile                  # the demo interface: up, models, keys, eval, load, scan
├── .env.example
├── config/                   # policy as data, mounted read-only (Day 3+)
│   ├── teams.yaml            #   hashed keys → team, budgets, rpm
│   ├── routing.yaml          #   aliases, targets, timeouts
│   ├── pricing.yaml          #   chargeback per 1K tokens
│   └── guardrails.yaml       #   detectors + per-team policy
├── gateway/                  # the only code written from scratch (Day 2+)
│   ├── Dockerfile            #   non-root, read-only fs
│   ├── pyproject.toml
│   ├── src/sentinel/
│   │   ├── app.py            #   app factory, lifespan (Redis, Lua, config)
│   │   ├── settings.py       #   env + YAML, validated with Pydantic at start
│   │   ├── api/              #   routes, OpenAI schemas, error mapping
│   │   ├── pipeline/         #   stage protocol + the six stages
│   │   ├── auth/
│   │   ├── budget/           #   limiter + lua/{reserve,settle,ratelimit}.lua
│   │   ├── routing/          #   alias resolver, fallback executor
│   │   ├── providers/        #   OpenAI-compatible client adapter
│   │   ├── guardrails/       #   findings.py, secrets/, pii/, policy.py, replacer.py
│   │   └── telemetry/        #   metrics, tracing setup
│   └── tests/
│       ├── unit/             #   no I/O
│       └── integration/      #   real Redis + Ollama from Compose
├── eval/                     # guardrail accuracy harness + case templates (Day 7)
├── load/                     # k6 scripts (Day 8)
├── infra/                    # otel-collector, tempo, prometheus, grafana provisioning (Day 8)
├── scripts/                  # check-health.sh, gen-key, warm-up
└── docs/
    ├── architecture.md       # this file
    ├── adr/
    └── demo-script.md        # slide 11 as a runnable checklist (Day 9)
```
