# Step 10: Observability

**Goal**: one Grafana dashboard shows tokens and cost by team, budget left, p95 latency by model,
guardrail actions, fallbacks and errors; every request has a trace with one span per stage;
k6 traffic fills it.
**Estimate**: 5 h · **Depends on**: 06, 08 · **Models needed**: no (fake-llm), real data in step 11

## Design

```
gateway ── /metrics ◄── scrape ── prometheus ──┐
   │                                           ├──► grafana :3000 (provisioned, read-only)
   └── OTLP gRPC ──► otel-collector ──► tempo ─┘
```

### Metrics (prometheus-client)

| Metric | Type | Labels | Recorded at |
|--------|------|--------|-------------|
| `sentinel_requests_total` | counter | team, alias, model, status | response end |
| `sentinel_request_seconds` | histogram | alias, model | response end |
| `sentinel_tokens_total` | counter | team, model, direction (`prompt`/`completion`) | settle |
| `sentinel_cost_total` | counter | team, model | settle |
| `sentinel_budget_remaining_tokens` | gauge | team | reserve and settle |
| `sentinel_guard_seconds` | histogram | layer (`L1`/`L2`/`engine`) | guardrail stage |
| `sentinel_guard_actions_total` | counter | entity, action, team | guardrail stage |
| `sentinel_guard_degraded_total` | counter | layer | L2 failure |
| `sentinel_fallbacks_total` | counter | from, to | fallback |

- `sentinel_budget_remaining_tokens` is new (not on slide 8): the "budget left today" panel needs it.
- Labels are bounded: teams and aliases come from config; anything else is recorded as `other`.
- Request buckets: `0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 30, 60, 120` s. Guard buckets:
  `0.0005 … 0.5` s.
- One uvicorn worker (POC), so no Prometheus multiprocess mode is needed. Note it in the README.

### Traces (OpenTelemetry SDK, manual spans)

```
gateway.request  (sentinel.team, sentinel.alias, sentinel.model, sentinel.fallback, http.status_code)
├── auth
├── ratelimit
├── guard ── guard.secrets   (overlap: L1 and L2 run in parallel)
│        └── guard.presidio
├── route
├── budget.reserve
├── model.call   (one child per attempt: model.attempt target=..., outcome=...)
└── budget.settle
```

- The runner opens one span per stage, so stages don't import tracing code.
- In streaming, the root span ends in the body generator's `finally`, not when the handler
  returns, so it covers the whole stream.
- Incoming W3C `traceparent` is honoured; the response carries `x-trace-id` so the demo can paste
  it into Grafana → Tempo.
- No prompt text, matched values or keys in attributes. A test enforces this.

### Infrastructure (Compose)

Add with pinned tags (checked on 2026-12-23; recheck when starting):
`otel/opentelemetry-collector-contrib:0.167.0`, `grafana/tempo:3.1.2`, `prom/prometheus:v3.17.0`,
`grafana/grafana:13.4.1`. Configs already sit in `infra/`, but they have **not been run yet**:
validate them first (exporter names and Tempo 3.x keys may have changed).

```bash
docker compose run --rm otel-collector validate --config=/etc/otelcol-contrib/config.yaml
docker compose run --rm --entrypoint promtool prometheus check config /etc/prometheus/prometheus.yml
docker compose up -d tempo && docker compose logs tempo | grep -i -E 'error|ready'
```

Grafana: anonymous Viewer access for the demo (`GF_AUTH_ANONYMOUS_ENABLED=true`,
`GF_AUTH_ANONYMOUS_ORG_ROLE=Viewer`); the admin password comes from `.env`. Port 3000 is the only
other host port.

### Dashboard panels (PromQL)

| Panel | Query |
|-------|-------|
| Tokens by team | `sum by (team) (rate(sentinel_tokens_total[1m]))` |
| Cost by team (range) | `sum by (team) (increase(sentinel_cost_total[$__range]))` |
| Budget left today | `sentinel_budget_remaining_tokens` |
| p95 latency by model | `histogram_quantile(0.95, sum by (le, model) (rate(sentinel_request_seconds_bucket[5m])))` |
| Guardrail actions | `sum by (entity, action) (increase(sentinel_guard_actions_total[$__range]))` |
| Guard latency p95 | `histogram_quantile(0.95, sum by (le, layer) (rate(sentinel_guard_seconds_bucket[5m])))` |
| Fallbacks | `sum by (from, to) (increase(sentinel_fallbacks_total[$__range]))` |
| Errors by status | `sum by (status) (rate(sentinel_requests_total{status!="200"}[1m]))` |

Build it in the Grafana UI, export the JSON to `infra/grafana/dashboards/sentinel.json` with
datasource uids `prometheus` and `tempo`, commit. Provisioned dashboards are read-only.

### k6 (`load/chat.js`)

Compose service `k6` (profile `load`, `grafana/k6:2.4.0`), `load/` mounted, demo keys from `.env`.
Mix: 60 % `fast` short, 20 % `smart`, 10 % PII prompts as `support`, 5 % secret (expect 400),
5 % `auto` long. Checks accept the expected status per request type. CPU models are slow, so
keep the rate low (0.5 req/s) and `max_tokens: 32` against real models; use `gateway-test` +
fake-llm to test the script itself.

## Files

| File | Action |
|------|--------|
| `gateway/pyproject.toml` | `prometheus-client`, `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-grpc` |
| `sentinel/telemetry/metrics.py` | metric objects + `/metrics` route |
| `sentinel/telemetry/tracing.py` | provider setup, `stage_span()` helper |
| `sentinel/pipeline/runner.py` | span per stage |
| stages | record metrics at the points in the table |
| `docker-compose.yml` | collector, tempo, prometheus, grafana; `k6` under profile `load` |
| `infra/**` | validated configs, exported dashboard |
| `load/chat.js` | scenario mix |
| `Makefile` | `load` target |

## Tests

Unit:
- After a pipeline run with fakes, `REGISTRY.get_sample_value(...)` shows the expected counters
  and labels; an unknown alias is recorded as `other`.
- `InMemorySpanExporter`: span names and parent/child structure; L1 and L2 spans overlap in time.
- **Privacy test**: run a request containing a generated email and secret; assert neither value
  appears in any span attribute, metric label or log line captured during the test.

Integration:
- `GET /metrics` on gateway-test contains `sentinel_requests_total` after one request.
- Trace reaches Tempo: read `x-trace-id`, poll `http://tempo:3200/api/traces/<id>` for up to 10 s,
  assert the `guard.presidio` span exists. (Needs the observability services in the test profile.)

## Verify

```bash
make check
make load                                  # 2 minutes
open http://localhost:3000                 # Sentinel dashboard: all panels have data
```

## Done when

- [ ] All eight panels show data from `make load`.
- [ ] A trace found by `x-trace-id` shows the stage spans, with L1/L2 overlapping.
- [ ] Privacy test passes.

## Pitfalls

- High-cardinality labels (request id, key id, raw model strings) blow up Prometheus; the
  `other` bucket is what prevents it.
- `BatchSpanProcessor` must be shut down in `lifespan`, or the last spans are lost on restart.
- Prometheus counters reset when the gateway restarts; use `increase()`/`rate()`, never raw values.

## Not in this step

Logs pipeline (Loki), alerting rules, SLOs. Exemplars linking panels to traces are a stretch
(cut-list item 1).
