#!/usr/bin/env bash
# Day 1 "done when": every service healthy and every model present.
set -euo pipefail

: "${PRIMARY_MODELS:=qwen2.5:1.5b qwen2.5:3b}"
: "${SECONDARY_MODELS:=qwen2.5:0.5b}"
SERVICES=(redis presidio-analyzer ollama-primary ollama-secondary)

fail=0
for svc in "${SERVICES[@]}"; do
  id=$(docker compose ps -q "$svc" 2>/dev/null || true)
  state=$([ -n "$id" ] && docker inspect -f '{{.State.Health.Status}}' "$id" 2>/dev/null || echo "not running")
  printf '%-20s %s\n' "$svc" "$state"
  [ "$state" = "healthy" ] || fail=1
done

check_models() {
  local svc=$1; shift
  local have
  have=$(docker compose exec -T "$svc" ollama list 2>/dev/null | awk 'NR>1 {print $1}') || { fail=1; return; }
  for m in "$@"; do
    if grep -qx "$m" <<<"$have"; then printf '  %-18s %s\n' "$m" "present"
    else printf '  %-18s %s\n' "$m" "MISSING (run: make models)"; fail=1; fi
  done
}

if [ "${SKIP_MODELS:-0}" = "1" ]; then
  echo "models: skipped (SKIP_MODELS=1)"
else
  echo "models on ollama-primary:";   check_models ollama-primary   $PRIMARY_MODELS
  echo "models on ollama-secondary:"; check_models ollama-secondary $SECONDARY_MODELS
fi

[ "$fail" -eq 0 ] && echo "OK: Day 1 stack healthy" || { echo "NOT READY"; exit 1; }
