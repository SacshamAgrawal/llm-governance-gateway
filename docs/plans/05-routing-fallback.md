# Step 05: Routing and fallback

**Goal**: callers ask for `fast`, `smart` or `auto`; Sentinel picks the target list, sets
`max_tokens`, and fails over to the next target before the first token.
**Estimate**: 4 h · **Depends on**: 04 · **Models needed**: no (fake-llm), real check in step 11

## Design

**RouteStage** (after guardrails in the final order, but built now):
```
alias ── fast | smart ──► targets from routing.yaml
      └─ auto ──► estimate_tokens(messages) < below_tokens ? fast : smart
max_tokens = min(request.max_tokens or default[alias], default[alias])
```
- Only aliases are accepted. `provider/model` from step 03 is removed: callers must not bypass
  routing. Unknown model → 400 `model_not_found` listing the valid aliases.
- `estimate_tokens = ceil(total_chars / 3)` over every text part. Slightly high for English on
  purpose: it feeds the budget reservation, and settle corrects it (step 06).

**FallbackExecutor** (the model-call step):
```python
async def call(route: Route, body: dict, stream: bool) -> Served:
    tried: list[Attempt] = []
    for target in route.targets:
        provider = registry[target.provider]
        try:
            if not stream:
                async with asyncio.timeout(timeouts.total_s):
                    resp = await provider.complete(target.model, body)
                return Served(target, response=resp, attempts=tried)
            chunks = provider.stream(target.model, body)
            async with asyncio.timeout(timeouts.first_token_s):
                first = await anext(chunks)
            return Served(target, stream=prepend(first, chunks), attempts=tried)
        except ProviderError as e:
            if not e.retryable:
                raise                                    # 4xx: the request is wrong, don't retry
            tried.append(Attempt(target, e.kind))
        except TimeoutError:
            tried.append(Attempt(target, "timeout"))
        await aclose_quietly(chunks)                     # stop the abandoned upstream stream
    raise AllTargetsFailed(tried)                        # 503, message lists target + reason
```

- **Commit point** = the first chunk received from upstream. Nothing has been sent to the client
  before that, so switching targets is invisible. After it, errors are returned as they are
  (ADR 0004).
- Non-streaming has no "first token"; `total_s` applies, and fallback covers any failure
  before a response.
- After the commit point, streaming is bounded by `total_s` (deadline checked per chunk).

**Headers** (set before the first byte):
- `x-sentinel-alias: auto`, `x-sentinel-model: primary/qwen2.5:3b` (what served)
- `x-sentinel-fallback: primary/qwen2.5:3b=connect` (only when a fallback happened)

**`/v1/models`** now lists the aliases.

## Files

| File | Action |
|------|--------|
| `sentinel/tokens.py` | create: `estimate_tokens(messages)` |
| `sentinel/routing/resolver.py` | `Router.resolve(alias, messages, max_tokens) -> Route` |
| `sentinel/routing/fallback.py` | `FallbackExecutor` as above |
| `sentinel/routing/stage.py` | create: `RouteStage` |
| `sentinel/api/routes.py` | use executor; headers; `/v1/models` from aliases |
| `gateway/tests/fixtures/config/routing.yaml` | aliases `fast: [fake-a/m1, fake-b/m2]`, `deadfirst: [dead/x, fake-b/m2]` |

## How to build

1. `estimate_tokens`: sum `len()` of string content, text parts and tool-call arguments; `ceil(/3)`.
2. `Router.resolve`: table lookup, `auto` branch, `max_tokens` cap. Returns an immutable `Route`.
3. `FallbackExecutor` with `asyncio.timeout` (Python 3.11+) and an `aclose_quietly` helper that
   swallows errors from closing a dead stream.
4. Wire into the pipeline: the route goes into `ctx.route`; the executor replaces step 03's direct call.
5. Rewrite `max_tokens` in the upstream body; drop `max_completion_tokens` after merging both.
6. Update step 03's tests and the OpenAI SDK contract tests from `fake-a/echo` to the `fast` alias.

## Tests

Unit (`FakeProvider` in-memory classes; no HTTP):
- Resolver: `fast` → its targets; `auto` with a 100-char and a 3000-char prompt; unknown alias;
  `max_tokens` above the cap is lowered; missing `max_tokens` uses the default.
- `estimate_tokens` with string, parts, tool calls, empty content.
- Executor matrix:

| Primary | Secondary | Expect |
|---------|-----------|--------|
| ok | – | served by primary, no attempts |
| connect error | ok | served by secondary, one attempt `connect` |
| 500 | ok | secondary, attempt `status` |
| 400 | ok | raises `ProviderError` 400; secondary **not called** |
| first token after timeout | ok | secondary, attempt `timeout`; primary stream closed |
| fails after first chunk | ok | error reaches the client; secondary not called |
| connect error | connect error | `AllTargetsFailed` listing both |

Integration (gateway-test + fake-llm):
- `fake.set("a", "error_500")` → header `x-sentinel-fallback`, answer from `b`; `/_calls/b` has one call.
- `fake.set("a", "slow_first_token", delay_s=2)` with `first_token_s: 1` → served by `b` in about 1 s.
- `deadfirst` alias → served by `fake-b` (real DNS/connect failure).
- `fake.set("a", "fail_mid_stream")` → stream ends with an error event; `/_calls/b` is empty.
- `auto` short vs long prompt → `x-sentinel-model` differs.
- OpenAI SDK `client.models.list()` returns `fast`, `smart`, `auto`.

## Verify

```bash
make check
# after models are pulled (step 11):
docker compose stop ollama-primary
curl -s -D- localhost:8080/v1/chat/completions -H "Authorization: Bearer $KEY" \
  -H 'content-type: application/json' -d '{"model":"smart","messages":[{"role":"user","content":"hi"}]}' \
  | grep -i x-sentinel
docker compose start ollama-primary
```

## Done when

- [ ] `make check` passes, including all executor matrix rows.
- [ ] A fallback adds only the failed attempt's time (about 1 s with the test timeouts).
- [ ] Abandoned upstream streams are closed (fake-llm logs the disconnect).

## Pitfalls

- `asyncio.timeout` around `anext()` cancels the generator's pending read; always `aclose` it
  afterwards, or the upstream connection leaks.
- With a stopped container, Docker DNS fails fast (connect error). A *hung* server instead costs
  `first_token_s` per request: that is what the timeout is for. A circuit breaker that skips a
  failed target for N seconds is the production fix; it is out of scope here and worth a sentence
  in the demo Q&A.
- Don't fall back on 429 from upstream either; return it.

## Not in this step

Circuit breaker, weighted or cost-based routing, hedged requests.
