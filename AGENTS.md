# AGENTS.md

Context for any AI agent working in this repo. Read this first; read other files only when the
task needs them (see "Where to look").

## What this is

**Sentinel**: an OpenAI-compatible LLM gateway that adds per-team token budgets, rate limits,
secret blocking and PII masking (gitleaks rules + Presidio), alias routing with fallback, and
metrics/traces. It is a **2-week POC (10 days × 4 h)** for the Bimodal pre-hire programme,
built to show senior engineering judgement in a live demo. Runs locally on Docker Compose with
open Qwen models on CPU.

Success = the six demo scenarios in `docs/demo-script.md` work live, backed by tests and an
evaluation report. Nothing else counts.

## How to work here

- **Production-grade thinking, POC-grade scope.** Typed code, explicit failure modes, tests for
  every behaviour, no secrets or prompt text in logs/metrics/traces, pinned versions. But **no**
  Kubernetes, HA Redis, SSO, admin UI, hosted providers, output scanning or injection detection.
- **Follow the plan.** Work is split into steps in `docs/plans/`. Do the step asked for, nothing
  from later steps. If the plan is wrong, say so and update the plan file; don't silently diverge.
- **Smallest change that does the job.** No speculative abstractions, no extra features, no
  refactors outside the step. Over-engineering hurts this POC as much as bugs do.
- **Decisions are documented.** A changed design decision means updating its ADR in `docs/adr/`
  (or adding one). Keep the README status table current.
- **Time is the constraint.** If a step runs long, use the cut list in `docs/plans/00-overview.md`.

## Where to look (read only what the task needs)

| Need | Read |
|------|------|
| The step you're implementing | `docs/plans/NN-*.md` (one file, self-contained) |
| Decisions already made, pipeline order, test levels, cut list | `docs/plans/00-overview.md` |
| Components and target repo layout | `docs/architecture.md` |
| Why something is designed a certain way | the matching `docs/adr/000N-*.md` |
| Policy and routing values | `config/*.yaml` |
| Gateway code | `gateway/src/sentinel/<area>/` (`api`, `pipeline`, `auth`, `budget`, `routing`, `providers`, `guardrails`, `telemetry`) |
| Services, images, ports, health checks | `docker-compose.yml` |
| Available commands | `make help` (don't read the Makefile unless changing it) |
| Demo acceptance criteria | `docs/demo-script.md` |
| Progress | README "Status" table |

**Don't read** (large or generated, no useful context): `gateway/uv.lock`, `eval/reports/`,
`infra/grafana/dashboards/*.json`, `docs/AGENT_LOG.md`, the `.pptx` deck.

## Commands

```bash
make up                 # start the stack, wait for health checks
make health SKIP_MODELS=1
make test               # ruff, ruff format --check, mypy --strict, unit tests (in Docker)
make lock               # after changing gateway/pyproject.toml dependencies
make config             # validate docker-compose.yml
```

`make test-integration`, `make check`, `make eval`, `make keys` and others arrive with their plan
steps. If a target doesn't exist yet, the step that adds it is in `docs/plans/`.

## Conventions

- **Python 3.15, uv, FastAPI, Pydantic v2, httpx2** (not httpx). Dependencies pinned via `uv.lock`.
- **No `__init__.py` files.** `sentinel` is a namespace package under `gateway/src`; mypy and
  pytest are configured for it.
- **Only Docker and Make on the host.** Lint, tests and locking run in containers.
- **Tests**: unit tests have no I/O. Integration tests (`@pytest.mark.integration`) run in the
  `tester` container against `gateway-test` + `fake-llm`, never real models. End-to-end tests
  (`@pytest.mark.e2e`) are the only ones that use Qwen.
- **Config is data**: values live in `config/*.yaml`, validated by Pydantic at start-up; code
  doesn't hard-code models, budgets or policy.
- **Errors use the OpenAI format** (`{"error": {"message", "type", "param", "code"}}`) via the
  typed errors in `gateway/src/sentinel/api/errors.py`.
- **Never log, label or trace** prompt text, completions, matched secret/PII values or API keys.
- **Images and tools are pinned** to exact versions (digests from step 11). Never `latest`.
  Check the registry for the current version before adding one; don't guess.
- **Commits**: one per plan step, imperative subject (`Add budget reserve and settle`).

## Careful

- **Don't pull models** (`make models`, about 3.3 GB) unless the user asks. They are needed
  from step 11 on.
- `make clean` deletes volumes, including pulled models.
- **Never commit realistic secrets**, even fake ones in tests: GitHub push protection blocks them.
  Generate them from templates at test time (see `docs/plans/09-evaluation.md`).
- `docs/AGENT_LOG.md` is written by tooling; don't edit it.
- `.env` holds local values and is git-ignored; add new variables to `.env.example`.
