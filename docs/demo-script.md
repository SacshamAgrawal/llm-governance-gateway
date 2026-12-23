# Demo script (acceptance test)

About 15 minutes, run in this order from a clean start (`make clean && make up && make models`).

| # | Scenario | Do | Expect | ✓ |
|---|----------|----|--------|---|
| 1 | Secret blocked | Send a prompt containing an AWS access key | 400 with the rule ID; trace has no model call | ☐ |
| 2 | Personal data masked | Ask the model to repeat a message with an email and a card number, as `payments` and as `support` | Placeholders for payments; support sees the email, card masked | ☐ |
| 3 | Routing | Call `auto` with a short prompt, then a long one | Model header changes from 1.5B to 3B | ☐ |
| 4 | Budget | Lower the payments budget in `config/teams.yaml`, restart the gateway | Next request: 429 with remaining balance | ☐ |
| 5 | Fallback | `docker compose stop ollama-primary`, send a request | Answer from secondary; fallback in dashboard and trace | ☐ |
| 6 | Evidence | `make eval`, then 2 minutes of `make load` | Precision/recall table; cost, latency and guardrail panels fill in | ☐ |

Before going live: `scripts/warm-up.sh`, Grafana open on http://localhost:3000, two API keys ready.
