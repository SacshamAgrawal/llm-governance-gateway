# 0004. Fallback only before the first token

Status: accepted · Date: 2026-12-23

## Context
An alias maps to ordered targets. Retrying after tokens were streamed would repeat output to the
caller.

## Decision
Try targets in order. Move to the next one on connection error, 5xx or `first_token_s` timeout,
only while nothing has been sent to the client. After the first token, errors are returned as-is.
If every target fails, return 503 listing the targets tried. Client errors (4xx) do not fall back.

## Consequences
- Stopping `ollama-primary` still returns an answer (Day 3 test, demo scenario 5).
- Cold model loads on CPU can exceed `first_token_s`; models are kept loaded
  (`OLLAMA_KEEP_ALIVE=-1`) and warmed up before the demo.
