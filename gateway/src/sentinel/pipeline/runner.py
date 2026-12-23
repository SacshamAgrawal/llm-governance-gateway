"""Runs stages in order: auth -> guardrails -> budget -> route -> model call -> usage.

Usage/settle runs in `finally`, so tokens are counted on errors and client disconnects.
Each stage becomes one trace span (Day 8).
"""
