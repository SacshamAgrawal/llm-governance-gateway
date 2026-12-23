"""Provider contract: how the gateway talks to a model server (ADR 0005)."""

from collections.abc import AsyncIterator
from typing import Any, Protocol


class Provider(Protocol):
    name: str

    async def complete(self, model: str, body: dict[str, Any]) -> dict[str, Any]: ...

    def stream(self, model: str, body: dict[str, Any]) -> AsyncIterator[dict[str, Any]]: ...
