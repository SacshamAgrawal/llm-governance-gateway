# 0003. Layered guardrails with explicit failure modes

Status: accepted · Date: 2026-12-23

## Context
Secrets have fixed formats; personal data needs context and NER. One detector cannot do both
well, and each can fail.

## Decision
- **L1 secrets**: gitleaks rules ported to YAML plus an entropy check, in process. Fails closed.
- **L2 personal data**: Presidio analyzer over HTTP. If it is down, only L1 runs and the response
  carries a degraded header and metric.
- L1 and L2 run in parallel. All findings go through one policy engine
  (`entity + score + team → block | mask | flag | allow`) and one replacer that writes typed
  placeholders (`<EMAIL_ADDRESS_1>`).
- Thresholds are set from the evaluation run, not guessed.

## Consequences
- Per-team policy without code changes (support may see emails; payments never sends cards).
- Not covered: model output, obfuscated secrets (base64), prompt injection (Phase 2).
- Matched values are never logged or used as metric labels.
