#!/usr/bin/env bash
# Load every model into memory before the demo, so the first request does not hit a cold
# start that exceeds first_token_s (Day 9).
set -euo pipefail
