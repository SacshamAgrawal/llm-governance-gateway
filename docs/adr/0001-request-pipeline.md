# 0001. Request pipeline of stages in one process

Status: accepted · Date: 2026-12-23

## Context
Six concerns (auth, guardrails, budget, routing, model call, usage) apply to every request. Mixing
them in one handler makes each one hard to test, trace and switch off.

## Decision
One FastAPI service runs an ordered list of stages. Each stage takes a request context and either
enriches it or raises a typed error that maps to an OpenAI-format response. Usage/settle runs in
`finally` so it executes on errors and client disconnects.

## Consequences
- Each stage is unit-tested in isolation and emits one trace span.
- New controls (L3 injection, output scanning) are new stages, not edits to existing ones.
- Single process: no service mesh or sidecars; horizontal scale relies on Redis for shared state.
