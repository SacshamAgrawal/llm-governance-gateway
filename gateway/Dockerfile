# syntax=docker/dockerfile:1
# Sentinel gateway image. Stages: base -> deps -> test (CI gate) -> runtime.

ARG PYTHON_VERSION=3.15.3

FROM python:${PYTHON_VERSION}-slim-trixie AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
WORKDIR /app

FROM base AS deps
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

FROM deps AS test
RUN uv sync --frozen
COPY src ./src
COPY tests ./tests
RUN uv run --frozen ruff check src tests \
 && uv run --frozen ruff format --check src tests \
 && uv run --frozen mypy src \
 && uv run --frozen pytest -q -m "not integration"

FROM python:${PYTHON_VERSION}-slim-trixie AS runtime
RUN useradd --system --uid 10001 --no-create-home sentinel
WORKDIR /app
COPY --from=deps /app/.venv /app/.venv
COPY src ./src
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONPATH=/app/src \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8080/healthz', timeout=2)"]
CMD ["uvicorn", "sentinel.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080"]
