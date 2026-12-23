"""L2 personal data: async client for presidio-analyzer `/analyze` (Day 6).

Runs in parallel with L1, target < 80 ms. On error or timeout the request continues with L1
only and is marked degraded (ADR 0003).
"""
