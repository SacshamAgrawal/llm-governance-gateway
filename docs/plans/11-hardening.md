# Step 11: Hardening and real models

**Goal**: the gateway runs locked down, the image passes a Trivy scan, images are pinned by
digest, models are warm, and the demo scenarios pass as automated end-to-end tests on real Qwen.
**Estimate**: 3 h · **Depends on**: 10 · **Models needed**: **yes** (first step that pulls them)

## 1. Models and memory

1. Docker Desktop → Settings → Resources: memory **10 GB** (it is 8.2 GB now).
2. `make models` (about 3.3 GB).
3. `make health` → services healthy, models present.
4. Implement `scripts/warm-up.sh`: for each model, one short generation so it is loaded
   (`OLLAMA_KEEP_ALIVE=-1` keeps it resident):
   ```bash
   docker compose exec -T ollama-primary   ollama run qwen2.5:1.5b "ok" >/dev/null
   docker compose exec -T ollama-primary   ollama run qwen2.5:3b   "ok" >/dev/null
   docker compose exec -T ollama-secondary ollama run qwen2.5:0.5b "ok" >/dev/null
   ```
   `make warm` wraps it.
5. Measure cold and warm first-token time for each model. If warm `smart` first-token on CPU is
   near 30 s, raise `first_token_s` and record why in `routing.yaml`.
6. Confirm Ollama `/v1` returns the usage chunk with `include_usage` (step 03 note).

## 2. Container hardening (gateway)

```yaml
  gateway:
    read_only: true
    tmpfs: ["/tmp"]
    user: "10001:10001"
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    pids_limit: 256
    deploy: { resources: { limits: { memory: 512m } } }
    volumes: ["./config:/config:ro"]
```

Check: `docker compose exec gateway sh -c 'touch /app/x'` fails; `id` shows uid 10001.

## 3. Pin images by digest

`scripts/pin-digests.sh` resolves each `image:` tag in `docker-compose.yml` and rewrites it as
`name:tag@sha256:…`:
```bash
docker buildx imagetools inspect redis:8.12.2-alpine --format '{{json .Manifest.Digest}}'
```
Same for the Dockerfile base (`python:3.15.3-slim-trixie@sha256:…`) and the uv image.

## 4. Trivy scan

Trivy itself was the entry point of the March 2026 litellm compromise (a malicious Trivy release
in an unpinned CI). Pin the Trivy image by digest from the official release, and never use `latest`.

```make
scan: ## Trivy scan of the gateway image (HIGH/CRITICAL, fixed only)
	mkdir -p .scan && docker save sentinel-gateway:dev -o .scan/gateway.tar
	docker run --rm -v "$(CURDIR)/.scan:/scan" -v trivy-cache:/root/.cache \
	  aquasec/trivy:0.77.0@sha256:<digest> image --input /scan/gateway.tar \
	  --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1
```
Scanning a saved tarball means the Docker socket is never mounted into a container.
Fix findings by bumping the base image or dependency; record any accepted finding in
`.trivyignore` with a reason. Add `.scan/` to `.gitignore`.

## 5. End-to-end acceptance tests (real models)

`gateway/tests/e2e/test_demo.py`, marked `e2e`, runs in `tester` against the real `gateway`
with demo keys from `.env`. One test per demo scenario:

| # | Assertion (on headers and status, not model wording) |
|---|------------------------------------------------------|
| 1 | AWS-format key → 400, `x-sentinel-rule: aws-access-token` |
| 2 | `support`: 200, `x-sentinel-guardrails` has `CREDIT_CARD=mask` and no EMAIL entry; `payments`: 400 CREDIT_CARD |
| 3 | `auto` short → `x-sentinel-model` ends `qwen2.5:1.5b`; long → `qwen2.5:3b` |
| 4 | run separately (needs a config change + restart), see the demo script |
| 5 | run by `make test-e2e` after it stops `ollama-primary`: `x-sentinel-fallback` present, served by `secondary/qwen2.5:0.5b` |
| 6 | `make eval` gate passes; `/metrics` has non-zero `sentinel_tokens_total` |

```make
test-e2e: ## Demo scenarios against real models (slow)
	docker compose --profile test run --rm -e SENTINEL_URL=http://gateway:8080 tester \
	  uv run pytest -m "e2e and not fallback"
	docker compose stop ollama-primary
	docker compose --profile test run --rm -e SENTINEL_URL=http://gateway:8080 tester \
	  uv run pytest -m "e2e and fallback" ; status=$$?; docker compose start ollama-primary; exit $$status
```

Register the `fallback` marker in `pyproject.toml` next to `integration` and `e2e`.

Model text is non-deterministic, so assertions use status codes and Sentinel headers. The
model's wording is printed for the human, never asserted.

## 6. README

Final README: one-paragraph pitch, architecture diagram (Mermaid), quick start, `make` targets,
test levels, decisions (link ADRs), known limits (single worker, no HA Redis, English only,
no output scanning).

## Done when

- [ ] `make scan` exits 0.
- [ ] `docker-compose.yml` and the Dockerfile reference images by digest.
- [ ] `make warm && make test-e2e` passes.
- [ ] `make check` and `make eval` still pass.
- [ ] Clean start works: `docker compose down && make up && make warm` (models stay in volumes;
      `make clean` would delete them).

## Pitfalls

- `read_only` breaks anything that writes to `/app` or `$HOME`: Python bytecode is already
  disabled; anything else goes to `/tmp`.
- Digests differ per platform; `imagetools inspect` returns the multi-arch index digest, which is
  the one to pin.
- Running e2e tests before warm-up times out on the first request; `make test-e2e` should call
  `make warm` first.
