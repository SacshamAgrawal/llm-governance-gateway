# Step 01: Test harness and dev loop

**Goal**: every later step can be proven by `make check` in under two minutes, without real LLMs.
**Estimate**: 3 h · **Depends on**: Day 1 stack · **Models needed**: no

## Why first

The gateway's hard parts are failure paths: a model that stalls, dies mid-stream, or returns 500.
Real Ollama cannot produce those on demand, and CPU inference makes every test run slow. A fake
model server makes failures deterministic and the loop fast. Everything after this builds on it.

## Design

```
                   docker compose --profile test
 ┌────────┐  HTTP  ┌──────────────┐  HTTP  ┌──────────┐
 │ tester │ ─────► │ gateway-test │ ─────► │ fake-llm │  /a/v1, /b/v1, /_control, /_calls
 └────────┘        └──────────────┘        └──────────┘
     │                │      │
     │                ▼      ▼
     └──────────► redis (db 1)   presidio-analyzer
```

- **fake-llm**: tiny FastAPI app speaking the OpenAI chat API on two backends (`a`, `b`).
  A control endpoint sets each backend's behaviour; a calls endpoint returns what it received,
  so tests can assert what the model actually saw (masking!).
- **gateway-test**: the real gateway image with test config from `gateway/tests/fixtures/config`,
  pointing at fake-llm and Redis db 1 (the dev gateway uses db 0).
- **tester**: the image's `test` stage with `src/` and `tests/` bind-mounted, so code changes
  need no rebuild. It is on the Compose network, so no host ports are needed.
- **gateway** (real): added to Compose now on port 8080. It talks to Ollama.

## Files

| File | Action |
|------|--------|
| `gateway/tests/fakes/fake_llm.py` | create |
| `gateway/tests/fixtures/config/{teams,routing,pricing,guardrails}.yaml` | create |
| `gateway/tests/conftest.py` | create: shared fixtures |
| `gateway/tests/integration/test_harness.py` | create: smoke tests for the harness itself |
| `docker-compose.yml` | add `gateway`, and `gateway-test`, `fake-llm`, `tester` under profile `test` |
| `gateway/Dockerfile` | test stage runs `-m "not integration and not e2e"` |
| `gateway/pyproject.toml` | add `e2e` marker |
| `Makefile` | add `test-integration`, `check`, `fmt`, `shell` |
| `.github/workflows/ci.yml` | create (cut-list item 2) |

## How to build

### 1. fake-llm

Behaviour per backend, set by `POST /_control/{backend}`:

| mode | Effect |
|------|--------|
| `ok` (default) | replies `"echo: <last user message>"`, streamed as one chunk per word |
| `error_500` | HTTP 500 with an OpenAI-style error body |
| `error_400` | HTTP 400 (used to prove client errors do **not** fall back) |
| `slow_first_token` | waits `delay_s` before the first chunk |
| `fail_mid_stream` | sends two chunks, then drops the connection |
| `slow_stream` | waits `delay_s` between chunks (for disconnect tests) |

Each entry in `/_calls/{backend}` holds the request body and `cancelled: true` if the client
went away before the stream finished (step 06 asserts this). `GET /_health` returns 200 for the
Compose health check.

```python
# gateway/tests/fakes/fake_llm.py  (sketch)
app = FastAPI()
STATE: dict[str, dict[str, Any]] = {}          # backend -> {"mode", "delay_s"}
CALLS: dict[str, list[dict[str, Any]]] = {}    # backend -> request bodies received

@app.post("/_control/{backend}")
async def control(backend: str, cfg: dict[str, Any]) -> dict[str, str]: ...
@app.post("/_reset")
async def reset() -> None: ...                 # STATE.clear(); CALLS.clear()
@app.get("/_calls/{backend}")
async def calls(backend: str) -> list[dict[str, Any]]: ...

@app.post("/{backend}/v1/chat/completions")
async def chat(backend: str, request: Request) -> Response:
    body = await request.json()
    CALLS.setdefault(backend, []).append(body)
    mode = STATE.get(backend, {}).get("mode", "ok")
    ...
    # usage is deterministic: prompt_tokens = chars // 4, completion_tokens = number of words
    # when stream_options.include_usage is true, send a final chunk with "usage" and empty choices
```

Deterministic usage numbers let budget tests assert exact counter values.

### 2. Fixture config

`gateway/tests/fixtures/config/routing.yaml` defines providers `fake-a`, `fake-b` and `dead`
(`http://nowhere.invalid:1/v1`, for real connection errors), and short timeouts
(`first_token_s: 1`, `total_s: 5`) so fallback tests run in about a second. Teams `alpha` and `beta`
with small budgets. Keys are added in step 04.

### 3. Compose services

```yaml
  gateway:
    <<: *defaults
    build: { context: ./gateway, target: runtime }
    image: sentinel-gateway:dev
    ports: ["8080:8080"]
    env_file: .env
    volumes: ["./config:/config:ro"]
    depends_on:
      redis: { condition: service_healthy }
      presidio-analyzer: { condition: service_healthy }
      ollama-primary: { condition: service_healthy }
      ollama-secondary: { condition: service_healthy }

  gateway-test:
    <<: *defaults
    image: sentinel-gateway:dev
    profiles: [test]
    environment:
      SENTINEL_REDIS_URL: redis://redis:6379/1
    volumes: ["./gateway/tests/fixtures/config:/config:ro"]
    depends_on:
      redis: { condition: service_healthy }
      presidio-analyzer: { condition: service_healthy }
      fake-llm: { condition: service_healthy }

  fake-llm:
    <<: *defaults
    build: { context: ./gateway, target: test }
    image: sentinel-gateway:test
    profiles: [test]
    command: ["uv", "run", "--frozen", "uvicorn", "fakes.fake_llm:app",
              "--app-dir", "tests", "--host", "0.0.0.0", "--port", "9000"]
    healthcheck: { test: [CMD, python, -c, "import urllib.request as u; u.urlopen('http://localhost:9000/_health')"],
                   interval: 2s, retries: 15 }

  tester:
    image: sentinel-gateway:test
    profiles: [test]
    networks: [sentinel]
    volumes: ["./gateway/src:/app/src:ro", "./gateway/tests:/app/tests:ro", "./eval:/eval"]
    environment:
      SENTINEL_URL: http://gateway-test:8080
      FAKE_LLM_URL: http://fake-llm:9000
      REDIS_URL: redis://redis:6379/1
      PRESIDIO_URL: http://presidio-analyzer:3000
    command: ["uv", "run", "--frozen", "pytest", "-m", "integration"]
```

Integration tests run serially (no xdist): fake-llm state is global.

### 4. conftest fixtures

```python
@pytest.fixture
async def gw() -> AsyncIterator[httpx2.AsyncClient]:      # client for gateway-test
@pytest.fixture(autouse=True)
async def reset_fake_llm(...) -> None:                    # POST /_reset before each integration test
@pytest.fixture
def fake(...) -> FakeLLM:                                 # .set("a", mode="error_500"), .calls("a")
@pytest.fixture
async def redis_db(...) -> AsyncIterator[Redis]:          # db 1, FLUSHDB before each test
```

Mark integration modules with `pytestmark = pytest.mark.integration`.

### 5. Makefile

```make
test-integration: ## Integration tests against fake-llm, Redis and Presidio
	docker compose build gateway
	docker compose --profile test up -d --build --wait gateway-test fake-llm
	docker compose --profile test run --rm tester

check: test test-integration ## Everything that must pass before a commit

shell: ## Python shell in the tester container
	docker compose --profile test run --rm tester bash
```

### 6. CI (cut-list item)

`.github/workflows/ci.yml`: on push and pull request, run `make test` and `make test-integration`
on `ubuntu-latest`. Pin each action to a full commit SHA (look it up at the time), never a tag.

## Tests in this step

`tests/integration/test_harness.py`:
- `gateway-test` `/healthz` returns 200.
- fake-llm `ok` mode echoes; `/_calls/a` records the body.
- fake-llm `error_500` returns 500; `_reset` restores `ok`.
- Redis db 1 is reachable and empty after the fixture runs.

## Verify

```bash
make test               # unit stage still green
make test-integration   # 4 passed
make check
docker compose ps       # gateway healthy on 8080 (after models are pulled, or set
                        # ollama depends_on to service_started until step 11)
```

## Done when

Automated:
- [ ] `make check` passes from a clean `docker compose down`.
- [ ] `make test-integration` runs in under 2 minutes after the first build.

Manual:
- [ ] Editing a test file and re-running `make test-integration` needs no image rebuild.

## Pitfalls

- The real `gateway` waits for both Ollama servers to be healthy; that holds without models.
  If the healthy check starts requiring models later, use `service_started` for Ollama.
- `fake-llm` must flush each SSE chunk; use `StreamingResponse` with an async generator and
  `await asyncio.sleep(0)` between chunks so the client sees them separately.
- Don't share Redis db 0 between the dev gateway and tests: budget tests flush the db.

## Not in this step

Any gateway feature. The gateway still answers only `/healthz`.
