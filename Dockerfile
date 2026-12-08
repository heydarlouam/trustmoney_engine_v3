# TrustMoney Engine V3 — Runflare production container
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    TM_ENV=production \
    TM_DATABASE_PATH=/data/trustmoney-engine.sqlite3 \
    TM_HTTP_HOST=0.0.0.0 \
    TM_HTTP_PORT=3000

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock ./
COPY src ./src

RUN uv sync --locked --no-dev \
    && groupadd --system engine \
    && useradd --system --gid engine --home-dir /app --no-create-home engine \
    && mkdir -p /data \
    && chown engine:engine /data

COPY deploy/runflare-entrypoint.sh /usr/local/bin/runflare-entrypoint
RUN chmod 0755 /usr/local/bin/runflare-entrypoint

EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:3000/health', timeout=3).read()" || exit 1

ENTRYPOINT ["/usr/local/bin/runflare-entrypoint"]
CMD ["/app/.venv/bin/uvicorn", "trustmoney_engine.main:app", "--host", "0.0.0.0", "--port", "3000"]
