"""Tries targets in order with first-token and total timeouts (Day 3, ADR 0004).

Falls back on connection errors, 5xx and first-token timeout, only before the first token is
sent to the client. All targets down -> `AllTargetsFailed` listing the targets tried.
"""
