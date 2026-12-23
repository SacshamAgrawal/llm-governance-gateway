"""Detector output shared by every guardrail layer."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Finding:
    """One detected span. The matched value is never logged or used as a metric label."""

    entity: str  # SECRET, EMAIL_ADDRESS, CREDIT_CARD, PERSON, ...
    message_index: int
    start: int
    end: int
    score: float
    layer: str  # "L1" or "L2"
    rule_id: str | None = None  # gitleaks rule for L1
