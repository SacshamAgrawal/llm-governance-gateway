"""Application factory: wires settings, routes and lifespan resources.

Day 2 adds the OpenAI routes; Day 3-4 load config, Redis and the Lua scripts in `lifespan`.
"""

from fastapi import FastAPI


def create_app() -> FastAPI:
    app = FastAPI(title="Sentinel", version="0.1.0")

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app
