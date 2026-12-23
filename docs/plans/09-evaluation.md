# Step 09: Evaluation

**Goal**: `make eval` measures precision, recall and p95 latency per entity on about 300 cases,
recommends thresholds, and fails if quality regresses. The numbers fill slide 7 and the demo.
**Estimate**: 4 h (cases were started in steps 07-08) · **Depends on**: 08 · **Models needed**: no

## Design

```
eval/cases/*.yaml ──expand templates (seeded)──► cases with expected spans
                                                       │
            same detectors the gateway uses (imported from sentinel.guardrails)
                                                       │
                  match findings ↔ expected ──► TP / FP / FN per entity, latency per layer
                                                       │
       eval/reports/<ts>.md + .json, latest.md  ──► gate against eval/thresholds.yaml
```

The harness calls the detectors directly, not the HTTP gateway: it measures detection, not
transport. It runs in the `tester` container, so L2 latency includes the same network hop as
in the gateway.

### Case format

Inline markers carry the expected spans, so a case stays readable:

```yaml
# eval/cases/pii.yaml
- text: "Please refund [[EMAIL_ADDRESS:{email}]] and call [[PHONE_NUMBER:{phone}]]."
  generate: 20                 # 20 variants with seeded Faker values
- text: "Ticket from [[PERSON:Priya Raman]] in [[LOCATION:Pune]] about invoice 4471."
```

```yaml
# eval/cases/secrets.yaml
- text: "deploy with aws key [[SECRET:{aws_access_key}]] in us-east-1"
  rule: aws-access-token
  generate: 5
```

The loader strips `[[ENTITY:value]]` to `value` and records `(entity, start, end)`.
Generators (`{aws_access_key}`, `{github_pat}`, `{stripe_key}`, …) build format-valid random
values with `random.Random(42)`, so runs are reproducible and nothing realistic is committed.
Cards and IBANs come from Faker (`credit_card_number`, `iban`): Luhn and IBAN checksums valid.

### Sets (target sizes)

| File | Cases | What |
|------|-------|------|
| `secrets.yaml` | 60 | 12 formats × 5, in prose, code, config and log contexts |
| `lookalikes.yaml` | 40 | UUIDs, git SHAs, base64 images, `api_key = "changeme"`, test card numbers in docs, hashes |
| `pii.yaml` | 100 | 60 generated + 40 hand-written (names in non-English, emails in code, phones in different formats) |
| `clean.yaml` | 100 | normal work prompts: code review, SQL, stack traces, meeting notes |

### Matching and metrics

- A finding matches an expected span if the entity is the same and the overlap is at least
  50 % of the expected span (SECRET: any overlap with the secret group).
- Precision = TP / (TP + FP), recall = TP / (TP + FN), per entity and overall.
- Clean false-positive rate = clean prompts with any finding that policy would act on / 100.
- Latency: p50 and p95 per layer (`L1`, `L2`) and for the combined engine.

### Threshold sweep

For each PII entity, rerun L2 matching at `min_score` 0.30, 0.35 … 0.90 (Presidio once with a low
threshold, then filter locally; no repeated calls). Pick the lowest threshold with
**precision ≥ 0.90 and clean FP ≤ 2 %**; if none qualifies, take the best F1 and say so in the
report. The report prints a ready-to-paste `min_score_by_entity` block. Changing
`config/guardrails.yaml` is a human decision, not automatic.

### Regression gate (`eval/thresholds.yaml`)

```yaml
SECRET:        { recall: 0.95, precision: 0.95 }
lookalikes:    { max_false_positives: 2 }
clean:         { max_false_positive_rate: 0.02 }
latency_ms:    { L1_p95: 2, L2_p95: 80 }
```

`make eval` exits 1 if any gate fails, so it can be run before the demo and in CI.

## Files

| File | Action |
|------|--------|
| `eval/harness.py` | loader, generators, runner, metrics, sweep, report |
| `eval/generators.py` | create: secret format generators |
| `eval/cases/{secrets,lookalikes,pii,clean}.yaml` | complete the sets |
| `eval/thresholds.yaml` | create |
| `gateway/pyproject.toml` | dev dep `faker` |
| `Makefile` | `eval` target |
| `config/guardrails.yaml` | apply the recommended thresholds (after reading the report) |

```make
eval: ## Guardrail precision/recall/p95 report; fails on regression
	docker compose --profile test run --rm -v "$(CURDIR)/config:/config:ro" tester \
	  uv run python /eval/harness.py \
	  --config /config --cases /eval/cases --out /eval/reports --gate /eval/thresholds.yaml
```

## Tests

Unit (the harness has bugs too):
- Marker parser: offsets correct with several markers and Unicode text.
- Generators: same seed → same values; formats match the gitleaks rule for each.
- Matcher: exact, partial ≥ 50 %, partial < 50 %, wrong entity.
- Metrics on a hand-computed confusion table.
- Sweep picks the expected threshold on a synthetic score list.

## Verify

```bash
make eval
cat eval/reports/latest.md
```

Expected report shape (numbers are what the run measures):

```
entity          cases  precision  recall  p95 ms
SECRET             60      …         …      …
EMAIL_ADDRESS      30      …         …      …
CREDIT_CARD        30      …         …      …
PERSON             40      …         …      …
false positives on 100 clean prompts: …
recommended min_score_by_entity: { PERSON: …, … }
gate: PASS
```

## Done when

- [ ] `make eval` runs about 300 cases in under 2 minutes and writes the report.
- [ ] Thresholds in `config/guardrails.yaml` are set from the report and the gate passes.
- [ ] Slide 7's table can be filled from `latest.md`.

## Pitfalls

- Don't tune thresholds on the same cases you report: hold out 20 % of PII cases (seeded split)
  and report on the holdout; mention it in the report header.
- Clean prompts must be realistic for the company (code, tickets, logs), or the FP rate means nothing.
- A test card number that appears in documentation (`4111…`) is a valid Luhn number: decide
  explicitly that it counts as a CREDIT_CARD, and put it in the PII set, not the look-alikes.

## Not in this step

Model-output evaluation, injection detection evaluation, large public benchmarks.
