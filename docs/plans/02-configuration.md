# Step 02: Configuration and domain model

**Goal**: all policy YAML is parsed into typed, cross-checked objects at start-up. A bad file
stops the gateway with a message naming the file and field.
**Estimate**: 2 h · **Depends on**: 01 · **Models needed**: no

## Why now

Every later stage reads config: auth (teams, keys), routing (aliases), budgets (limits, pricing),
guardrails (policy). Getting the shape right once means later steps only consume it.

## Design

```
config/*.yaml ──load──► raw dicts ──Pydantic──► TeamsFile, RoutingFile, PricingFile, GuardrailsFile
                                                         │
                                              Config (aggregate, cross-checks)
                                                         │
                                         app.state.config (immutable, read per request)
```

- One Pydantic model per file, `extra="forbid"`, so a typo is an error, not ignored.
- A `Config` aggregate runs the cross-file checks.
- Config is loaded once in `lifespan`. Changes need a restart (demo scenario 4 does exactly that).
  Hot reload is out of scope.
- `python -m sentinel.config /config` validates and prints a summary. `make config-check` wraps it.

## Files

| File | Action |
|------|--------|
| `gateway/src/sentinel/config/models.py` | create: file models |
| `gateway/src/sentinel/config/loader.py` | create: read, validate, aggregate errors |
| `gateway/src/sentinel/config/__main__.py` | create: CLI validator |
| `gateway/src/sentinel/settings.py` | add `config_dir` use; keep env settings separate |
| `gateway/src/sentinel/app.py` | load config in `lifespan`, store on `app.state` |
| `config/routing.yaml` | add `max_tokens: { fast: 512, smart: 1024 }` |
| `config/pricing.yaml` | set `qwen2.5:0.5b: 0.0005` (half the 1.5B rate; adjust if you prefer) |
| `config/guardrails.yaml` | add `unknown_entity_action: flag`, `max_scan_chars: 32768`, `pii.timeout_ms: 500` |
| `gateway/tests/unit/test_config.py` | create |
| `Makefile` | add `config-check` |

## How to build

### 1. Models

```python
Action = Literal["block", "mask", "flag", "allow"]
TeamName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{1,31}$")]  # bounded metric label

class TeamConfig(Strict):            # Strict = BaseModel with extra="forbid", frozen=True
    daily_tokens: PositiveInt
    requests_per_minute: PositiveInt

class TargetRef(Strict):
    provider: str
    model: str
    @classmethod
    def parse(cls, s: str) -> "TargetRef": ...   # "primary/qwen2.5:3b" -> ("primary", "qwen2.5:3b")

class AutoAlias(Strict):
    below_tokens: PositiveInt
    use: str
    else_: str = Field(alias="else")

class RoutingFile(Strict):
    providers: dict[str, Provider]
    aliases: dict[str, list[TargetRef] | AutoAlias]   # validator parses "p/m" strings
    timeouts: Timeouts                               # first_token_s, total_s (first < total)
    max_tokens: dict[str, PositiveInt]
```

Same pattern for `PricingFile` (`Decimal` rates, never float), `GuardrailsFile`
(`policy.default: dict[Entity, Action]`, `policy.teams: dict[TeamName, dict[Entity, Action]]`).

### 2. Cross-file checks (`Config` model validator)

| Rule | Error example |
|------|---------------|
| Every target's provider exists | `routing.yaml aliases.fast[0]: unknown provider 'primry'` |
| `auto.use` / `auto.else` name list aliases, not `auto` | `routing.yaml aliases.auto.use: must be a list alias` |
| Every list alias has `max_tokens` | `routing.yaml max_tokens: missing 'smart'` |
| Every target model has a price | `pricing.yaml: no price for 'qwen2.5:0.5b'` |
| Every team in `guardrails.policy.teams` exists in `teams.yaml` | `guardrails.yaml policy.teams.suport: unknown team` |

Collect all errors, then raise one `ConfigError` listing them, so one run shows every problem.

### 3. Loading and failing fast

`load_config(dir) -> Config`: `yaml.safe_load` each file, validate, aggregate. In `lifespan`,
a `ConfigError` is logged as one structured error and re-raised: uvicorn exits non-zero and
Compose shows the container as unhealthy, with the reason in `docker compose logs gateway`.

## Tests

`tests/unit/test_config.py`, table-driven with `tmp_path`:
- The fixture config dir loads.
- Each row of the cross-check table fails with the expected message fragment.
- `extra="forbid"`: unknown key `daily_token` (typo) fails.
- `first_token_s >= total_s` fails.
- Negative or zero budget fails.
- `TargetRef.parse` rejects `"no-slash"` and splits only on the first `/`.
- Prices load as `Decimal`, not float.

Integration: the real `config/` is checked by `make config-check`, which runs the CLI inside the
gateway image with `./config` mounted.

## Verify

```bash
make test
make config-check          # "config OK: 2 teams, 3 aliases, 2 providers, 3 priced models"
# break it on purpose:
sed -i '' 's/primary\//primry\//' config/routing.yaml && make config-check   # names the field
git checkout config/routing.yaml
```

## Done when

- [ ] `make test` passes with the new config tests.
- [ ] `make config-check` passes on the real `config/`.
- [ ] The gateway container exits with a readable error when a config file is broken.

## Pitfalls

- YAML parses `no`, `on`, `yes` as booleans and `0.0010` as float: use `Decimal(str(value))`.
- `else` is a Python keyword: use a field alias.
- Keep config immutable (`frozen=True`); stages must not mutate shared config.

## Not in this step

Keys (step 04 adds `keys.yaml`). Hot reload. Admin API.
