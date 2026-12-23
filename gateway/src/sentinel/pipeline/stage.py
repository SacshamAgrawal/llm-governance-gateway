"""Stage contract shared by every step of the request pipeline (ADR 0001)."""

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class RequestContext:
    """State carried through the pipeline for one request."""

    request_id: str
    api_key: str
    body: dict[str, Any]
    team: str | None = None
    findings: list[Any] = field(default_factory=list)
    reservation: Any = None
    targets: list[str] = field(default_factory=list)
    served_by: str | None = None
    usage: dict[str, int] = field(default_factory=dict)
    degraded: bool = False


class Stage(Protocol):
    """One pipeline step. Enriches the context or raises a `SentinelError`."""

    name: str

    async def __call__(self, ctx: RequestContext) -> None: ...
