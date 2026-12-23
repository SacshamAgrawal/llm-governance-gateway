"""Prometheus metrics on `/metrics` (Day 8). Labels are bounded; prompt text is never recorded.

sentinel_requests_total{team,alias,model,status}   sentinel_tokens_total{team,model,direction}
sentinel_cost_total{team,model}                    sentinel_request_seconds{alias,model}
sentinel_guard_seconds{layer}                      sentinel_guard_actions_total{entity,action,team}
sentinel_fallbacks_total{from,to}
"""
