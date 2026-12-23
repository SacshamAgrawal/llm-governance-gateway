# 0002. Atomic budgets with Redis Lua reserve and settle

Status: accepted · Date: 2026-12-23

## Context
Actual token use is known only after the call. Check-then-increment from Python lets parallel
requests overspend.

## Decision
Hold and settle, as with card payments:
1. **Reserve** `prompt_tokens + max_tokens` with one Lua script (`budget:<team>:<yyyymmdd>`, UTC).
2. **Call** the model.
3. **Settle** in `finally`: keep actual usage, refund the rest.

Keys expire after the day, so there is no reset job. Redis runs with `noeviction` so counters are
never dropped under memory pressure.

## Consequences
- 20 parallel requests cannot exceed the budget (Day 4 test).
- A large `max_tokens` can block a team near its limit; a per-alias default cap limits that.
- Redis down means no budget check: the gateway fails closed (503).
