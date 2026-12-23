# Step 12: Demo

**Goal**: a 15-minute live demo that runs from a script, with a recorded fallback if anything fails.
**Estimate**: 2 h (script, two full rehearsals) · **Depends on**: 11 · **Models needed**: yes

## 1. Demo script as code

`scripts/demo.sh <n>` runs scenario `n`: it prints the command, runs it against
`localhost:8080`, and shows status, Sentinel headers and the answer. `make demo s=3` wraps it.
Keys come from `.env` (`DEMO_KEY_PAYMENTS`, `DEMO_KEY_SUPPORT`, made with `make keys`).
Output is pretty-printed with `jq` if installed, else `python3 -m json.tool`.

| # | Scenario | Command behind it | Audience sees |
|---|----------|-------------------|---------------|
| 1 | Secret blocked | prompt with an AWS-format key (generated at run time) | 400 + rule id; trace has no `model.call` |
| 2 | Per-team PII | "repeat this message: Refund <email>, card <card>" as `support`, then `payments` | support: email visible, `<CREDIT_CARD_1>`; payments: 400 |
| 3 | Routing | `auto` with a short prompt, then a long one | `x-sentinel-model` 1.5B → 3B |
| 4 | Budget | `scripts/demo.sh 4` lowers `payments.daily_tokens` in `config/teams.yaml`, restarts the gateway | 429 with remaining balance |
| 5 | Fallback | `docker compose stop ollama-primary`, request `smart` | answer from 0.5B; fallback in the header, dashboard and trace |
| 6 | Evidence | `make eval`, then `make load` for 2 minutes | precision/recall table; dashboard panels fill |

Scenario 4 edits a tracked file. `make demo-reset` restores it with
`git checkout -- config/teams.yaml` and restarts the gateway, and also restarts `ollama-primary`.
It changes nothing else.

## 2. Before the demo (checklist)

- [ ] Docker memory 10 GB; laptop on power; notifications off.
- [ ] `docker compose down && make up && make warm` (models already in volumes).
- [ ] `make demo-reset`; budgets fresh (`redis-cli del` the demo team's key for today).
- [ ] `make eval` run; `eval/reports/latest.md` open in a tab.
- [ ] `make load` run once, so dashboard panels have history.
- [ ] Browser tabs: Grafana dashboard, Grafana Explore → Tempo, the slides.
- [ ] Terminal font large; `scripts/demo.sh` in shell history.

## 3. Rehearsal

Two full runs, timed. Each scenario should take under 2 minutes; anything slower gets a
shorter prompt or a lower `max_tokens`. Note where the model's answer is slow and talk over it
(explain the trace while the 3B answers).

## 4. Backup plan

- Record one complete successful run the day before (screen recording) and keep it local.
- Screenshots of the dashboard after `make load` and of one trace.
- If a live scenario fails: say what should happen, show the recording for that scenario, continue.
  The e2e tests are the proof that it works.

## 5. Questions to prepare

| Question | Short answer |
|----------|-------------|
| Why build rather than use LiteLLM proxy, Kong or Portkey? | POC shows the controls and their trade-offs; for production, compare those against this design. litellm's March 2026 supply-chain incident is also why dependencies are pinned. |
| How does it scale? | Gateway is stateless; replicas share Redis (Lua keeps budgets atomic). Next: HA Redis. |
| What about hosted models (OpenAI, Bedrock)? | Add a `Provider` adapter; pipeline unchanged (ADR 0005). |
| Prompt injection? Output leaks? | L3 classifier and output scanning are new stages, designed in, out of POC scope. |
| What if Presidio is down? | Secrets still blocked, PII passes marked degraded, metric + header. |
| A slow (not dead) model? | First-token timeout falls back; a circuit breaker is the production addition. |
| How accurate are the guardrails? | Show the eval report; thresholds came from it. |
| Kubernetes? | Same images and config; Helm chart and ArgoCD were explicitly out of scope. |

## Done when

- [ ] Two timed rehearsals completed, both under 15 minutes.
- [ ] Recording and screenshots saved.
- [ ] `make demo-reset` returns everything to the starting state.
