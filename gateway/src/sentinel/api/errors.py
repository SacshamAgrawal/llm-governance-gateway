"""Typed gateway errors, rendered in the OpenAI error format.

Every stage raises one of these; a single exception handler (Day 2) maps it to
`{"error": {"message", "type", "code"}}` with the HTTP status below.
"""


class SentinelError(Exception):
    status: int = 500
    code: str = "internal_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class AuthenticationError(SentinelError):
    status, code = 401, "invalid_api_key"


class PolicyViolation(SentinelError):
    status, code = 400, "policy_violation"


class UnknownModel(SentinelError):
    status, code = 400, "model_not_found"


class BudgetExceeded(SentinelError):
    status, code = 429, "budget_exceeded"


class RateLimited(SentinelError):
    status, code = 429, "rate_limited"


class AllTargetsFailed(SentinelError):
    status, code = 503, "all_targets_failed"
