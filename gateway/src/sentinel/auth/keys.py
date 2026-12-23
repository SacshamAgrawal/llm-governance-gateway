"""API key -> team (Day 3).

Keys are stored as HMAC-SHA256 hashes in `config/teams.yaml`. A fast keyed hash, not bcrypt:
keys are long random values, and the check runs on every request.
"""
