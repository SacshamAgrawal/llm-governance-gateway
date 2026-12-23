# Step 03: Walking skeleton (OpenAI passthrough)

**Goal**: the OpenAI SDK, pointed at Sentinel, gets streamed and non-streamed answers from a
configured provider. Errors come back in OpenAI format. No controls yet.
**Estimate**: 4 h · **Depends on**: 02 · **Models needed**: no (fake-llm)

## Why now

This is the path every control sits on. Proving it end to end first (SDK → gateway → model →
SDK) means later steps only add stages; they never debug transport and policy at the same time.

## Design

```
POST /v1/chat/completions
  → RequestIdMiddleware (x-request-id)
  → parse ChatCompletionRequest (Pydantic, extra fields allowed and passed through)
  → Pipeline.run(ctx)   stages = []   (filled by later steps)
  → ModelCall: provider.complete(...) or provider.stream(...)
  → JSONResponse | StreamingResponse (text/event-stream)
```

- **Pipeline runner** exists now with an empty stage list, so steps 04-08 only append stages.
- **Provider adapter** (`OpenAICompatProvider`) wraps one shared `httpx2.AsyncClient`. It turns
  transport failures into a typed `ProviderError(kind, status)`; step 05 decides on fallback from `kind`.
- **Model selection for now**: `model` must be `provider/model` from `routing.yaml` providers.
  Step 05 replaces this with aliases.
- **Errors**: one exception handler maps `SentinelError` to
  `{"error": {"message", "type", "param", "code"}}`. Validation errors become 400 `invalid_request_error`.
  An error after streaming has started is sent as a final `data: {"error": ...}` event.
- **Logging**: JSON lines to stdout: `ts, level, msg, request_id, team, alias, model, status,
  duration_ms`. Prompt and completion text are **never** logged.

## Files

| File | Action |
|------|--------|
| `sentinel/api/schemas.py` | request/response models |
| `sentinel/api/routes.py` | `/v1/chat/completions`, `/v1/models` |
| `sentinel/api/errors.py` | add `UpstreamError` (502), exception handlers |
| `sentinel/api/sse.py` | create: encode chunks, `[DONE]`, error event |
| `sentinel/api/middleware.py` | create: request id + access log |
| `sentinel/logging.py` | create: JSON formatter, contextvars |
| `sentinel/providers/openai_compat.py` | adapter + SSE parsing |
| `sentinel/providers/registry.py` | create: provider name → adapter |
| `sentinel/pipeline/runner.py` | `Pipeline(stages, call)` |
| `sentinel/app.py` | lifespan: config, shared client, registry; handlers; routes |
| `docs/architecture.md`, ADR 0001 | new pipeline order (see overview) |
| `gateway/pyproject.toml` | dev dep `openai` for contract tests |

## How to build

### 1. Schemas

```python
class Message(BaseModel):
    model_config = ConfigDict(extra="allow")
    role: Literal["system", "developer", "user", "assistant", "tool"]
    content: str | list[ContentPart] | None = None
    tool_calls: list[dict[str, Any]] | None = None
    tool_call_id: str | None = None

class ChatCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="allow")     # temperature, top_p, tools, ... pass through
    model: str
    messages: list[Message] = Field(min_length=1)
    stream: bool = False
    max_tokens: PositiveInt | None = None
    max_completion_tokens: PositiveInt | None = None
    stream_options: dict[str, Any] | None = None
```

`extra="allow"` + `model_dump(exclude_none=True)` forwards fields Sentinel doesn't model.

### 2. Provider adapter

```python
class ProviderError(Exception):
    def __init__(self, kind: Literal["connect", "timeout", "status", "protocol"],
                 status: int | None = None) -> None: ...
    @property
    def retryable(self) -> bool:          # used by step 05
        return self.kind in ("connect", "timeout", "protocol") or (self.status or 0) >= 500

async def stream(self, model, body) -> AsyncIterator[dict[str, Any]]:
    body = {**body, "model": model, "stream": True,
            "stream_options": {"include_usage": True}}       # always ask upstream for usage
    async with self._client.stream("POST", f"{self.base_url}/chat/completions", json=body) as r:
        if r.status_code >= 400:
            raise ProviderError("status", r.status_code)
        async for line in r.aiter_lines():
            if not line.startswith("data: "): continue
            data = line[6:]
            if data == "[DONE]": return
            yield json.loads(data)
```

Map `httpx2.ConnectError` → `connect`, `httpx2.TimeoutException` → `timeout`,
`httpx2.RemoteProtocolError` / JSON errors → `protocol`. Check the exact httpx2 exception
names when you start; they follow httpx.

**Usage passthrough**: Sentinel always requests usage upstream (step 06 needs it) but forwards
the usage-only chunk to the client only if the client asked for `include_usage`.

**Ollama check (once models are pulled)**: confirm that Ollama's `/v1` returns the usage chunk
with `include_usage`. If it doesn't, step 06's meter counts chunks instead; the code handles both.

### 3. Streaming response

```python
async def sse_body(chunks: AsyncIterator[dict[str, Any]]) -> AsyncIterator[bytes]:
    try:
        async for chunk in chunks:
            yield f"data: {json.dumps(chunk, separators=(',', ':'))}\n\n".encode()
        yield b"data: [DONE]\n\n"
    except ProviderError as e:
        yield error_event(UpstreamError(str(e)))       # stream already started: no status change

return StreamingResponse(sse_body(...), media_type="text/event-stream",
                         headers={"cache-control": "no-cache", "x-accel-buffering": "no"})
```

Status code and headers are sent with the first byte, so everything that sets headers (route,
fallback, guardrail summary) must finish before the first chunk is yielded. Steps 05-07 rely on this.

### 4. `/v1/models`

OpenAI list format. For now the configured `provider/model` pairs; step 05 switches to aliases.

## Tests

Unit:
- SSE encoder: chunk framing, `[DONE]`, error event shape.
- `ProviderError` classification using `httpx2.MockTransport` (connect error, timeout, 500, 400,
  malformed SSE line).
- Schema: content parts accepted; unknown fields preserved in `model_dump`; empty `messages` → 400.
- Error handler: each `SentinelError` subclass → right status and `error.code`.

Integration (`gateway-test` + fake-llm):
- Non-stream: reply is `echo: hi`; `x-request-id` header present; incoming `x-request-id` echoed.
- Stream: chunks arrive in order, ends with `[DONE]`; usage chunk only when the client asked.
- Upstream 500 → 502 `upstream_error` in OpenAI format.
- `fail_mid_stream` → stream ends with an error event, no hang.

Contract (`tests/integration/test_openai_sdk.py`, official `openai` package):
```python
client = OpenAI(base_url=f"{SENTINEL_URL}/v1", api_key="unused-until-step-04")
r = client.chat.completions.create(model="fake-a/echo", messages=[{"role": "user", "content": "hi"}])
assert r.choices[0].message.content == "echo: hi"
chunks = list(client.chat.completions.create(model="fake-a/echo", messages=..., stream=True))
with pytest.raises(openai.BadRequestError): client.chat.completions.create(model="fake-a/echo", messages=[])
```

## Verify

```bash
make check
docker compose logs gateway-test | tail -3    # JSON lines, no prompt text
```

## Done when

- [ ] `make check` passes, including the OpenAI SDK contract tests.
- [ ] Logs contain request id, model, status and duration, and no message content.
- [ ] Architecture doc and ADR 0001 show the new stage order.

## Pitfalls

- Don't create an `httpx2.AsyncClient` per request: one shared client from `lifespan`, closed on shutdown.
- Set client timeouts explicitly (`connect=2s`); the default may be unlimited for reads.
- `aiter_lines` must not buffer the whole body. Test with fake-llm `slow_stream`: the first chunk
  must arrive before the last is sent.
- Uvicorn's own access log duplicates yours; disable it (`--no-access-log`).

## Not in this step

Auth, aliases, fallback, budgets, guardrails, metrics.
