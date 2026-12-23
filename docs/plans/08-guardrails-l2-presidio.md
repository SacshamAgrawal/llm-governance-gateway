# Step 08: Guardrails L2 (Presidio)

**Goal**: names, emails, phone numbers, cards, IBANs, IPs and locations are detected by Presidio
in parallel with L1, and masked or blocked per team. If Presidio is down, secrets are still
blocked and the response is marked degraded.
**Estimate**: 3 h · **Depends on**: 07 · **Models needed**: no

## Design

```
                ┌── L1 secrets (to_thread) ──┐
scan units ─────┤                            ├──► merge findings ──► policy ──► replacer
                └── L2 Presidio (HTTP, async)┘
latency = max(L1, L2), not the sum
```

**Client**: `POST {presidio_url}/analyze` per scan unit, all units concurrently
(`asyncio.gather`, semaphore of 8), one shared `httpx2.AsyncClient`.
```json
{"text": "...", "language": "en", "score_threshold": 0.6,
 "entities": ["PERSON","EMAIL_ADDRESS","PHONE_NUMBER","CREDIT_CARD","IBAN_CODE","IP_ADDRESS","LOCATION"]}
```
- The `entities` list comes from the policy config, so Presidio doesn't run recognizers whose
  results would be ignored (fewer false positives, lower latency). `URL` is not requested.
- `score_threshold` is `pii.min_score`; per-entity overrides (`pii.min_score_by_entity`) are added
  here and filled in from the eval report (step 09).
- The whole L2 call runs under `asyncio.timeout(pii.timeout_ms)`.

**Failure mode** (`on_error: secrets_only`): on timeout, connection error or 5xx, L2 findings are
empty, `ctx.degraded = True`, header `x-sentinel-degraded: pii`, one warning log line. Secrets
are still blocked because L1 does not depend on Presidio.

**Demo scenario 2 (changed from the deck)**: the deck's policy blocks cards for `payments`, so
`payments` cannot "see placeholders" for a card. The scenario becomes:
- as `support`: email passes, card is masked (`<CREDIT_CARD_1>`)
- as `payments`: 400, because card data may never leave payments

Update `docs/demo-script.md` in this step.

## Files

| File | Action |
|------|--------|
| `sentinel/guardrails/pii/presidio_client.py` | client, timeout, degraded result |
| `sentinel/guardrails/engine.py` | run L1 and L2 with `asyncio.gather`; degraded flag |
| `sentinel/config/models.py` | `pii.timeout_ms`, `pii.min_score_by_entity` |
| `docker-compose.yml` | `gateway-test-degraded` (profile test): `SENTINEL_PRESIDIO_URL=http://nowhere.invalid:3000` |
| `docs/demo-script.md` | scenario 2 as above |
| `eval/cases/pii.yaml` | start hand-written cases here |

## How to build

1. Client returns `list[Finding]` mapped from Presidio results (`entity_type`, `start`, `end`,
   `score`), with `layer="L2"`. Empty or whitespace-only units are skipped without a call.
2. Engine: `l1, l2 = await asyncio.gather(to_thread(l1.detect, units), l2.detect(units))`.
   L2 catches its own errors and returns `(findings=[], degraded=True)`; it never raises into the gather.
3. Header and degraded flag are set by the stage; step 10 adds the metric.
4. Add the `gateway-test-degraded` service and include it in `test-integration`'s `up --wait`.

## Tests

Unit (`httpx2.MockTransport`):
- Response mapping; entity list sent matches the policy; empty unit not sent.
- Timeout → degraded, no exception; 500 → degraded; connection error → degraded.
- Gather: L1 findings kept when L2 fails.
- Merge: Presidio `URL` inside `EMAIL_ADDRESS` dropped (Day 1 observation).

Integration (real Presidio):
- `support`: `"Refund john.doe@acme.com, card 4111 1111 1111 1111"` → fake-llm receives the email
  unchanged and `<CREDIT_CARD_1>`.
- `payments`: same prompt → 400 `policy_violation` with entity `CREDIT_CARD`; no model call.
- `alpha` (default policy): email and card both masked; the same email in two messages → same placeholder.
- Clean technical prompt (`"Explain Redis Lua scripts"`) → no findings.
- `gateway-test-degraded`: AWS-format key still → 400; email passes unmasked; header `x-sentinel-degraded: pii`.

## Verify

```bash
make check
docker compose stop presidio-analyzer    # manual check against the real gateway
# send an email + a secret → secret blocked, email passes, degraded header
docker compose start presidio-analyzer
```

## Done when

- [ ] `make check` passes, including degraded-mode tests.
- [ ] Demo script scenario 2 updated to the support/payments version.
- [ ] Guardrail latency for a typical prompt is the slower layer, not the sum (log L1 and L2 ms
      at debug level; step 10 makes it a metric).

## Pitfalls

- Presidio's `PERSON` (spaCy NER) is the noisiest entity: it tagged `john.doe` on Day 1. Its
  threshold is tuned in step 09; don't hand-tune it here.
- Presidio offsets are Python string indexes; they match the gateway's text only if you send
  exactly the same string (no stripping or normalising before the call).
- Don't send the whole conversation as one text joined with separators: offsets get harder and
  one long call is slower than parallel short ones.

## Not in this step

Languages other than English, custom recognizers, output scanning.
