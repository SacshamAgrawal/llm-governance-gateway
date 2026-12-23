# Step 04: Authentication

**Goal**: every request carries a team API key; Sentinel maps it to a team in constant time.
Keys are created with `make keys team=<name>` and stored only as keyed hashes.
**Estimate**: 2 h · **Depends on**: 03 · **Models needed**: no

## Design

**Key format**: `sk-snl-<key_id>-<secret>`
- `key_id`: 8 hex characters, public, used for lookup, rate limits and logs.
- `secret`: `secrets.token_urlsafe(32)` (43 characters).
- The prefix makes Sentinel keys recognisable, so L1 can block them when pasted into prompts (step 07).

**Storage**: `config/keys.yaml`, generated, git-ignored:
```yaml
keys:
  - { id: 3f9a1c2e, team: payments, hash: "<hex>", created: 2026-12-24T10:00:00Z }
```
`hash = HMAC-SHA256(pepper, full_key)`. The pepper is `SENTINEL_KEY_PEPPER` in `.env`
(32 random bytes, hex), so a leaked `keys.yaml` alone cannot be brute-forced offline.

**Why HMAC, not bcrypt/argon2**: the secret has 256 bits of entropy, so slow hashing adds nothing,
and it would cost tens of milliseconds on every request. Password hashing is for low-entropy secrets.

**Lookup**: `dict[key_id, KeyEntry]`, then `hmac.compare_digest(expected, computed)`. Missing,
malformed, unknown id and wrong secret all return the **same** 401, so a caller cannot tell them apart.

**Why keys.yaml is separate from teams.yaml**: `teams.yaml` is hand-edited policy with
comments; `keys.yaml` is machine-written. Writing YAML from Python drops comments, so keeping
them apart keeps the policy file reviewable.

## Files

| File | Action |
|------|--------|
| `sentinel/auth/keys.py` | `KeyStore`, `hash_key`, `parse_key` |
| `sentinel/auth/keygen.py` | create: CLI `python -m sentinel.auth.keygen --team payments` |
| `sentinel/auth/stage.py` | create: `AuthStage` |
| `sentinel/config/models.py` | `KeysFile`, cross-check: key's team exists |
| `sentinel/settings.py` | `key_pepper: SecretStr` (required, min 32 chars) |
| `config/teams.yaml` | remove `keys: []` from each team |
| `config/keys.example.yaml` | create: empty list, committed |
| `.gitignore` | add `config/keys.yaml` |
| `.env.example`, `Makefile` | `SENTINEL_KEY_PEPPER=`; `make env` fills it with `openssl rand -hex 32` |
| `Makefile` | `keys` target |
| `scripts/gen-key.py` | delete (replaced by the package CLI) |
| `gateway/tests/fixtures/config/keys.yaml` | keys for fixture teams, made with the test pepper |
| `gateway/tests/fixtures/keys.py` | the matching plain test keys (test values only) |

## How to build

1. **Key functions** (`auth/keys.py`): `new_key() -> (plain, key_id)`, `hash_key(pepper, plain)`,
   `parse_key(plain) -> (key_id, plain) | None` (regex `^sk-snl-([0-9a-f]{8})-([A-Za-z0-9_-]{43})$`).
2. **KeyStore**: built from `KeysFile` at start-up; `authenticate(plain) -> KeyEntry | None`.
3. **AuthStage**: reads `Authorization: Bearer …`; sets `ctx.team`, `ctx.key_id`; raises
   `AuthenticationError("Invalid API key")` otherwise. First stage in the pipeline.
4. **Keygen CLI**: checks the team exists in `teams.yaml`, appends to `keys.yaml` (creates it
   if missing), prints the plain key once with a "store it now" note.
   ```make
   keys: ## Create an API key: make keys team=payments
   	docker compose run --rm --no-deps -v "$(CURDIR)/config:/config" gateway \
   	  python -m sentinel.auth.keygen --team $(team) --file /config/keys.yaml
   ```
   This `run` mounts `config/` read-write for the CLI only; the serving gateway keeps it read-only.
5. **Revocation**: delete the line and restart the gateway. Document this in the README.
   A missing `keys.yaml` means zero keys: the gateway starts and every request gets 401. A fresh
   clone therefore works before `make keys` has been run.
6. **Test keys**: `gateway-test` gets `SENTINEL_KEY_PEPPER=test-pepper-not-secret-0123456789abcdef`
   in Compose; the fixture `keys.yaml` is generated once with that pepper. These are test values for
   a local test environment, not credentials.

## Tests

Unit:
- `new_key` → `parse_key` → `hash_key` → `KeyStore.authenticate` round trip.
- Tampered secret, unknown id, wrong prefix, truncated key, extra whitespace → `None`.
- Same input, two peppers → different hashes.
- `AuthStage`: missing header, `Basic` scheme, lowercase `bearer` (accepted), valid key → team set.
- Config: a key for an unknown team fails `load_config`.

Integration:
- No key → 401 `invalid_api_key` in OpenAI format; body doesn't reveal the reason.
- Valid fixture key → 200, `team` appears in the JSON log line.
- OpenAI SDK with a wrong key raises `openai.AuthenticationError`.

## Verify

```bash
make check
make keys team=payments      # prints sk-snl-xxxxxxxx-...
make keys team=nope          # error: unknown team 'nope'
grep -c hash config/keys.yaml
git status --short config/   # keys.yaml not listed (ignored)
```

## Done when

- [ ] `make check` passes.
- [ ] `make keys` works for an existing team and refuses an unknown one.
- [ ] Gateway refuses to start without `SENTINEL_KEY_PEPPER`.
- [ ] No plain key appears in logs, `keys.yaml` or git.

## Pitfalls

- Don't log the `Authorization` header in the access log or in error traces.
- Use `hmac.compare_digest`, never `==`, for the hash comparison.
- `make keys` runs as UID 10001 in the container: `config/keys.yaml` must be writable by it,
  or run the CLI with `--user "$(id -u)"`.

## Not in this step

Key expiry, scopes, admin API, SSO. Per-key rate limits come in step 06.
