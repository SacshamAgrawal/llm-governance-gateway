# Step 07: Guardrails framework, L1 secrets and policy

**Goal**: prompts with secrets are blocked with the rule id before any model call; the policy
engine and replacer that L2 will reuse are in place.
**Estimate**: 5 h · **Depends on**: 04 (can run before 05-06) · **Models needed**: no

## Design

```
request body ──extract──► scan units ──► detectors (L1 now, L2 in step 08) ──► findings
                                                                                  │
                         policy (entity + score + team) ──► actions ──► merge spans ──► replacer
                                                                                  │
                      any block → 400 policy_violation      else → masked body + flags header
```

**Scan units**: `(message_index, location, text)` for string content, each text part,
`tool` role content and assistant `tool_calls[].function.arguments` (cut-list item 3).
Texts longer than `max_scan_chars` are flagged `too_large` and blocked by default.
An unscanned prompt must not pass through silently.

**L1 detector**:
1. Rules from gitleaks' default config, converted once by a script and committed as
   `guardrails/secrets/rules.yaml`, with source tag and SHA-256 in the header (MIT notice kept).
2. Custom rules in `custom_rules.yaml`: `sentinel-api-key` (`sk-snl-…`) and a generic
   `key/token/secret/password = <value>` assignment with an entropy check.
3. Per text: lowercase once; run a rule only if one of its `keywords` occurs (gitleaks' prefilter;
   this is what keeps L1 under 2 ms); match; take `secretGroup`; skip if Shannon entropy is below
   the rule's `entropy`; skip global allowlist matches.
4. Emits `Finding(entity="SECRET", rule_id=..., score=1.0, start, end)`.

**Regex engine**: gitleaks rules are written for Go RE2 (linear time). Python `re` backtracks,
so a crafted prompt could stall a worker (ReDoS). At the start of the step:
`uv add google-re2`. If it has wheels for Python 3.15, use it: RE2 syntax and linear time.
Otherwise use `re`, and rely on the `max_scan_chars` cap plus the port script's compile report.

**Policy**: `action = teams[team].get(entity) or default.get(entity) or unknown_entity_action`.
Overall: any `block` → block; else mask the `mask` spans; `flag` adds to the header and metrics.

**Span merge** (per scan unit): drop spans fully inside another span (for example the URL inside
an email that Presidio reported on Day 1); for partial overlaps, SECRET beats PII, then the longer span.

**Replacer**: one per request. `value → placeholder` map so the same email in two messages
becomes `<EMAIL_ADDRESS_1>` both times. Replace right-to-left inside each unit so offsets stay
valid. Works on a deep copy of the body.

**Block response**: 400, `error.code = "policy_violation"`, message
`"Blocked by policy: SECRET (rule aws-access-token) in message 2"`, header `x-sentinel-rule`.
The matched value is never echoed, logged or put in a metric.

**Flags header**: `x-sentinel-guardrails: EMAIL_ADDRESS=mask;PERSON=mask` (entity and action only).

## Files

| File | Action |
|------|--------|
| `scripts/port_gitleaks.py` | create: TOML → YAML converter with compile report |
| `sentinel/guardrails/secrets/rules.yaml` | generated, committed |
| `sentinel/guardrails/secrets/custom_rules.yaml` | create |
| `sentinel/guardrails/secrets/detector.py` | L1 detector |
| `sentinel/guardrails/secrets/entropy.py` | create: Shannon entropy |
| `sentinel/guardrails/units.py` | create: scan-unit extraction and write-back |
| `sentinel/guardrails/policy.py` | policy engine |
| `sentinel/guardrails/spans.py` | create: merge rules |
| `sentinel/guardrails/replacer.py` | placeholders |
| `sentinel/guardrails/engine.py` | create: runs detectors, policy, replacer; `GuardrailStage` |
| `config/guardrails.yaml` | `unknown_entity_action`, `max_scan_chars` (step 02) |
| `eval/cases/secrets.yaml`, `lookalikes.yaml` | start them here (templates, see step 09) |

## How to build

1. **Port script** (run once, output committed):
   ```bash
   # pin a gitleaks release tag and record it in the generated file header
   curl -sSfLo /tmp/gitleaks.toml https://raw.githubusercontent.com/gitleaks/gitleaks/<tag>/config/gitleaks.toml
   docker compose --profile test run --rm -T \
     -v /tmp/gitleaks.toml:/in.toml:ro -v "$PWD/scripts:/scripts:ro" tester \
     uv run python /scripts/port_gitleaks.py /in.toml > gateway/src/sentinel/guardrails/secrets/rules.yaml
   ```
   Uses `tomllib`. Keeps `id, regex, keywords, entropy, secretGroup, allowlists`; skips rules that
   match on file paths only. Compiles every regex and prints `ported N / skipped M (reasons)` to
   stderr. Target: ≥ 95 % ported; list the skipped ones in the file header.
2. **Detector**: precompile at start-up; a rule file that fails to load stops the gateway (fail closed).
3. **Units, policy, spans, replacer**: pure functions, no I/O. Build and unit-test them first.
4. **Engine + stage**: L1 runs in `asyncio.to_thread` so it overlaps with L2's network wait
   (step 08). The stage writes the masked body back to `ctx.body` and sets `ctx.guardrails`.
5. Insert `GuardrailStage` after the rate limit, before route. (If this step is built before
   step 06, insert it after auth; step 06 then puts the rate limit in front of it.)

## Tests

Unit:
- Port script on a small TOML fixture: fields mapped, Go-only regex reported as skipped.
- Detection table generated from templates (never literal secrets in the repo):
  AWS access key, GitHub PAT (classic and fine-grained), Slack bot token, Stripe secret key,
  private key block, JWT, Google API key, Sentinel key, generic `api_key = "…"` with high entropy.
  Each must produce a SECRET with the expected `rule_id`.
- Look-alikes must **not** match: low-entropy `api_key = "changeme"`, a git SHA, a UUID,
  `AKIA` followed by too few characters.
- Entropy function: known values (`"aaaa"` = 0, random base64 ≈ 6).
- Policy matrix: `default`, `support` (EMAIL allowed), `payments` (CARD block), unknown entity → flag.
- Spans: nested drop, partial overlap precedence, adjacent spans kept.
- Replacer: same value twice → same placeholder; two different emails → `_1`, `_2`; multiple
  messages and content parts; right-to-left offsets; original body untouched.
- `max_scan_chars` exceeded → block `too_large`.
- Timing: a 4 KB prompt through L1 in < 2 ms median (reported, not a hard gate in CI).

Integration:
- AWS-format key in the user message → 400 `policy_violation`, `x-sentinel-rule: aws-access-token`,
  and fake-llm `/_calls/a` is **empty** (no model call).
- Fixture team with `SECRET: mask` → fake-llm receives `<SECRET_1>` in place of the token.
- Secret inside a tool message → blocked.
- Clean prompt → unchanged at fake-llm, no `x-sentinel-guardrails` header.

## Verify

```bash
make check
head -5 gateway/src/sentinel/guardrails/secrets/rules.yaml   # source tag, sha256, ported/skipped
```

## Done when

- [ ] `make check` passes.
- [ ] Port report shows ≥ 95 % of gitleaks rules ported; skipped rules listed.
- [ ] Blocked requests make no upstream call and reserve no budget.

## Pitfalls

- **Never commit realistic secrets**, not even in tests: GitHub push protection rejects the push.
  Generate them from templates at test time.
- AWS's documented example key (`…EXAMPLE`) is on gitleaks' allowlist; using it in the demo would
  show a pass, not a block.
- Python `re` raises on a global inline flag `(?i)` that isn't at the start; the port script must
  report it, not crash.
- Lowercasing changes offsets for some Unicode characters. Use the lowercase text only for the
  keyword prefilter; run regexes on the original text.

## Not in this step

L2 personal data, prompt-injection (L3), output scanning, decoding base64 to find hidden secrets.
