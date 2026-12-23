"""Replaces masked spans with typed placeholders such as `<EMAIL_ADDRESS_1>` (Day 6).

One replacer per request: overlapping L1/L2 spans are merged first, and the same value gets the
same placeholder in every message.
"""
