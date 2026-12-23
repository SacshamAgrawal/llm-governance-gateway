"""Budget and rate-limit client over the Lua scripts in `lua/` (Day 4, ADR 0002).

Scripts are loaded once at start-up (`SCRIPT LOAD`) and called with `EVALSHA`.
"""
