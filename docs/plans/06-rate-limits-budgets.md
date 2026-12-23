# Step 06: Rate limits and budgets

**Goal**: requests-per-minute per key and a daily token budget per team, enforced atomically in
Redis; tokens are settled even when the client disconnects.
**Estimate**: 4 h · **Depends on**: 05 · **Models needed**: no

## Design

```
auth → RateLimitStage → (guardrails) → route → BudgetStage.reserve → model call → settle (finally)
```

| Redis key | Type | TTL | Script |
|-----------|------|-----|--------|
| `sentinel:rpm:<key_id>` | sorted set | 60 s | `ratelimit.lua` |
| `sentinel:budget:<team>:<yyyymmdd>` (UTC) | string counter | 48 h | `reserve.lua`, `settle.lua` |

- **Reserve** `estimate_tokens(messages) + max_tokens` (both from step 05). Denied → 429
  `budget_exceeded`: "remaining 1200, requested 1536; lower max_tokens or wait for the daily reset".
- **Settle** keeps actual usage and refunds the rest. Actual comes from the upstream usage chunk;
  if missing (disconnect, no usage support), it is `prompt_estimate + completion chunks counted`.
  A failed call (all targets failed) settles to 0.
- **The reservation records its key**, so a request reserved at 23:59:59 settles against the same
  day's counter after midnight. That's why the TTL is 48 h, not 24 h.
- **Limits come from YAML on every call** (ARGV), so a budget change takes effect at restart
  without resetting counters (demo scenario 4).
- **Redis down** → 503 `budget_unavailable` (fail closed, ADR 0002).
- **Clock**: the rate limiter uses Redis `TIME`, so every gateway replica shares one clock.

### Scripts

```lua
-- settle.lua  KEYS[1]=budget key  ARGV[1]=reserved  ARGV[2]=actual
local delta = tonumber(ARGV[2]) - tonumber(ARGV[1])
local used = redis.call('INCRBY', KEYS[1], delta)
if used < 0 then redis.call('SET', KEYS[1], 0, 'KEEPTTL'); used = 0 end
return used
```

```lua
-- ratelimit.lua  KEYS[1]=rpm key  ARGV[1]=limit  ARGV[2]=window_ms  ARGV[3]=member (request id)
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local window = tonumber(ARGV[2])
redis.call('ZREMRANGEBYSCORE', KEYS[1], 0, now - window)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[1]) then
  local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
  return {0, tonumber(oldest[2]) + window - now}       -- retry after (ms)
end
redis.call('ZADD', KEYS[1], now, ARGV[3])
redis.call('PEXPIRE', KEYS[1], window)
return {1, 0}
```

`window_ms` is an argument (60000 in production) so tests can use 1000.

### Settle that survives disconnects

```python
async def stream_body(served, reservation, meter):
    settled = False
    try:
        async for chunk in served.stream:
            meter.observe(chunk)                  # counts chunks, keeps the usage chunk if any
            yield encode(chunk)
        yield DONE
    finally:
        await aclose_quietly(served.stream)       # stop generation upstream on disconnect
        if not settled:
            settled = True
            await asyncio.shield(budget.settle(reservation, meter.actual()))
```

When the client disconnects, Starlette cancels the response task. `asyncio.shield` lets settle
finish even though the surrounding task is cancelled.

### Response headers

Names match OpenAI's, so existing client code reads them:
- `x-ratelimit-limit-requests`, `x-ratelimit-remaining-requests`
- `x-ratelimit-remaining-tokens` (after settle for non-streaming; after reserve for streaming)
- `retry-after` (seconds) on 429
- `x-sentinel-cost` (non-streaming, from `pricing.yaml`)

For streaming, the final usage arrives in the usage chunk (when the client asked for it), not in headers.

## Files

| File | Action |
|------|--------|
| `gateway/pyproject.toml` | add `redis>=8.2.1` |
| `sentinel/budget/lua/settle.lua`, `ratelimit.lua` | implement as above |
| `sentinel/budget/limiter.py` | `Budget.reserve/settle`, `RateLimiter.check`; scripts via `register_script` |
| `sentinel/budget/meter.py` | create: usage meter |
| `sentinel/budget/stages.py` | create: `RateLimitStage`, `BudgetStage` |
| `sentinel/pricing.py` | create: `cost(model, prompt, completion) -> Decimal` |
| `sentinel/api/routes.py` | settle in `finally` for both paths; headers |
| `sentinel/app.py` | Redis client in lifespan; scripts loaded once |

## Tests

Unit:
- Reservation amount; meter with and without a usage chunk; cost math with `Decimal`.
- Header builder; 429 messages.

Integration, Lua against real Redis (db 1, flushed per test):
- reserve under limit → `{1, remaining}`; over limit → `{0, remaining}`, counter unchanged.
- settle refunds (`reserved 1000, actual 300` → used 300); overage (`actual > reserved`) adds;
  never negative; TTL kept.
- ratelimit: `limit=3, window=1000`: 3 allowed, 4th denied with `0 < retry_after <= 1000`;
  allowed again after 1.1 s.
- **Concurrency** (must-have): 20 parallel `reserve(100)` with limit 1000 → exactly 10 succeed,
  counter == 1000.

Integration through gateway-test:
- 20 parallel requests for team `alpha` (budget sized for 5) → 5 × 200, 15 × 429; Redis counter
  ≤ limit after all settle.
- Settle correctness: one request; counter == fake-llm's deterministic usage (not the reservation).
- RPM: fixture key with `requests_per_minute: 2` → third request 429 with `retry-after`.
- **Disconnect** (cut-list item 4): fake-llm `slow_stream`; read the first chunk, close the client;
  after 1 s the counter equals the settled estimate, not the full reservation; fake-llm records the
  stream as cancelled.
- Redis unavailable: a `gateway-test` variant with a wrong Redis URL → 503 `budget_unavailable`.

## Verify

```bash
make check
docker compose exec redis redis-cli --scan --pattern 'sentinel:*'
docker compose exec redis redis-cli get "sentinel:budget:payments:$(date -u +%Y%m%d)"
```

## Done when

- [ ] `make check` passes, including the 20-parallel test.
- [ ] Usage headers appear on non-streaming responses.
- [ ] Disconnect test shows the reservation refunded.

## Pitfalls

- Never settle twice (the `settled` flag), and never settle a request that was never reserved
  (blocked by guardrails or rate-limited).
- Keep budget keys out of `EXPIRE` on settle: `KEEPTTL` on `SET`, and `INCRBY` keeps the TTL.
- `redis.asyncio` connection pool per process; don't create a client per request.
- `noeviction` is already set in Compose; budget keys must never be evicted.

## Not in this step

Cost-based budgets, monthly budgets, per-key token budgets, budget admin API.
