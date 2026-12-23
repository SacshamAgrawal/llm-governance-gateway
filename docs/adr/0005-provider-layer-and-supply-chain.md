# 0005. Thin provider layer, pinned dependencies

Status: proposed · Date: 2026-12-23

## Context
The POC talks only to Ollama, which already serves an OpenAI-compatible API. litellm adds wire
formats for hosted providers that are out of scope, and a large dependency tree. In March 2026
litellm 1.82.7 and 1.82.8 on PyPI were published with credential-stealing code, through an
unpinned, compromised Trivy in its CI.

## Decision
- Model calls go through a `Provider` protocol in `providers/`. The first adapter is a plain
  OpenAI-compatible HTTP client. litellm can be added later as a second adapter.
- Python dependencies are pinned with hashes (lock file). Images are pinned by tag (digest when
  hardening on Day 9). The Trivy image is pinned to a verified version, never `latest`.

## Consequences
- Fewer dependencies in the image and a smaller Trivy report.
- Hosted providers later need an adapter, not changes to the pipeline.
