"""Guardrail evaluation harness (Day 7).

Loads `cases/*.yaml`, expands secret templates, runs L1 + L2 the same way the gateway does,
and writes a precision / recall / p95 table to `reports/`.
"""
