# syntax=docker/dockerfile:1.7
#
# One multi-stage Dockerfile, one lean image per delivery layer:
#   docker build --target api       -t finanllm-api .        (extras: api, pdf, ofx)
#   docker build --target dashboard -t finanllm-dashboard .  (extras: ui, pdf, ofx)
#   docker build --target mcp       -t finanllm-mcp .        (extras: mcp, ofx)
#
# Each runtime stage copies only the virtualenv, the sample data and dashboard.toml:
# no uv, no compiler, no source tree, no tests, no docs (the manual travels inside the wheel).
# The virtualenv stays root-owned: the runtime user can read it but not patch the installed
# code; only /app/.cache (the prediction cache) is writable.

ARG PYTHON_VERSION=3.12

# ---------------------------------------------------------------- build base
FROM python:${PYTHON_VERSION}-slim AS build-base
COPY --from=ghcr.io/astral-sh/uv:0.11.29 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
# The uv cache mount keeps repeated builds fast; the lockfile pins every version (--frozen).
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
# The wheel force-includes the manual (package data), so GET /manual works in the api image.
COPY docs/manual ./docs/manual

# ------------------------------------------------------------------ builders
FROM build-base AS build-api
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --extra api --extra pdf --extra ofx

FROM build-base AS build-dashboard
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --extra ui --extra pdf --extra ofx

FROM build-base AS build-mcp
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --extra mcp --extra ofx

# ------------------------------------------------------------------- runtime
FROM python:${PYTHON_VERSION}-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    FINANLLM_LLM_PROVIDER=fake \
    FINANLLM_CSV_PATH=/app/data/sample/transactions_sample.csv \
    FINANLLM_GOLDEN_PATH=/app/data/sample/golden_labels.csv
# Non-root user; /app/.cache holds the classifier's prediction cache.
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin app \
    && mkdir -p /app/.cache \
    && chown app:app /app /app/.cache
WORKDIR /app
COPY --chown=app:app data/sample ./data/sample
COPY --chown=app:app dashboard.toml ./dashboard.toml
USER app
ENTRYPOINT ["finanllm"]

# ----------------------------------------------------------------------- api
FROM runtime AS api
COPY --from=build-api /app/.venv /app/.venv
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=3)"]
CMD ["api", "--host", "0.0.0.0", "--port", "8000"]

# ----------------------------------------------------------------- dashboard
FROM runtime AS dashboard
COPY --from=build-dashboard /app/.venv /app/.venv
EXPOSE 8050
# `finanllm dashboard` serves with waitress (production WSGI server), never the Dash dev server.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8050/', timeout=3)"]
CMD ["dashboard", "--host", "0.0.0.0", "--port", "8050"]

# ----------------------------------------------------------------------- mcp
# stdio transport: run with `docker run -i --rm finanllm-mcp` from the MCP client.
FROM runtime AS mcp
COPY --from=build-mcp /app/.venv /app/.venv
CMD ["mcp"]
