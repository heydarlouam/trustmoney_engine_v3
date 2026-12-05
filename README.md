# TrustMoney Engine V3

TrustMoney Engine V3 is an **in-progress Python demo-trading engine foundation**. The intended boundary is that the Engine owns trading decisions and financial calculations, while the backend provides account/bootstrap data and receives durable result synchronization.

> **Status: foundation only — not ready for live or demo-user trading.** The repository contains persistence, intake, bootstrap, API, market-state, calculation, a partial order decision processor, and a callable durable-intake worker. The application lifecycle, price-feed connection, synchronization dispatcher, financial-event processor, and recovery/fencing work are not complete.

## Implemented foundation

The following is present in the current source tree:

- **Domain model:** instrument, quote, account snapshot, order, and lifecycle status types in `src/trustmoney_engine/domain.py`.
- **Financial calculations:** Decimal-based commission, margin, realized/unrealized PnL, bid/ask execution-side helpers, account metrics, size checks, and quote freshness checks in `trading/calculations.py`.
- **Trading decision layer (partial):** deterministic Market/Pending order decisions, quote-driven valuation, SL/TP ordering, and manual order mutation decisions in `trading/processor.py`.
- **Durable intake worker (callable, not auto-started):** claims accepted requests, applies place/modify/cancel/close decisions, and atomically commits the local account snapshot, changed order, request completion, and Supabase Outbox intent in `trading/intake.py`.
- **SQLite durability:** WAL journal mode, FULL synchronous setting, immediate write transactions, account snapshots, local orders, request receipts, intake queue, outbox, financial-event receipts, and engine metadata in `storage/sqlite_store.py`.
- **Request intake API:** FastAPI health endpoint and worker-token-protected order-intent intake endpoint in `api/app.py`. Accepted requests are durably recorded in SQLite; this endpoint does not itself execute trades.
- **Runtime cache:** lazy account runtime loading and guarded idle eviction in `runtime/manager.py`.
- **Conditional account bootstrap:** local active-order check, unresolved-work checks, Supabase bootstrap call, and basic trading-eligibility checks in `runtime/bootstrap.py`.
- **Supabase RPC adapter:** server-side HTTP RPC methods for bootstrap, order/pending-fill/liquidation sync, and financial-event operations in `integrations/supabase.py`.
- **Market state:** in-memory quote storage, receive-time ordering, freshness checks, and required-symbol readiness evaluation in `marketdata/state.py`.

The implementation status checklist is maintained in [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md). That file is the source of truth for completed versus outstanding engine work.

## Current architecture boundary

The intended flow is:

```text
BiQuote
  -> Cloudflare Price Worker / Durable Object
  -> Python Engine

Flutter
  -> Cloudflare Order Worker
  -> Python Engine intake API
  -> SQLite durable state
  -> Supabase synchronization

Supabase financial events
  -> Python Engine financial-event processing
```

This diagram describes the target architecture, **not a claim that every arrow is implemented**. In particular, the Price Worker WebSocket client, Cloudflare Order Worker, FastAPI-managed worker lifecycle, quote-driven multi-order tick commits, outbox dispatcher, and financial-event application processor remain outstanding.

SQLite is designed to preserve local account snapshots and operational work across runtime-cache eviction. Supabase integration is represented by an RPC adapter and bootstrap contract; end-to-end synchronization and recovery still require implementation and integration testing.

## Authentication and secrets

### Implemented request gate

The current FastAPI order-intent endpoint checks the `X-Worker-Token` header using constant-time comparison against the configured `TM_ENGINE_WORKER_TOKEN` value. The token must be at least 32 characters long.

This is a **shared worker-to-engine credential check**, not end-user authentication. The current API code does not validate user JWTs, identity-provider claims, or user roles. Do not expose this internal endpoint directly to untrusted clients.

### Supabase credentials

The configuration model includes:

- `TM_SUPABASE_URL`
- `TM_SUPABASE_SERVICE_ROLE_KEY`

The Supabase adapter uses the configured service-role key for server-side RPC requests. Keep it exclusively in a trusted server environment. Never place it in Flutter, a browser, a Cloudflare Worker bundle, source control, or logs.

### Configuration

Settings are loaded through Pydantic Settings with the `TM_` prefix and optional local `.env` loading. The sanitized variable template is [.env.example](.env.example). Never commit real credentials.

Other current settings include:

- `TM_ENV`
- `TM_DATABASE_PATH`
- `TM_PRICE_FEED_WS_URL`
- `TM_PRICE_STALENESS_SECONDS`
- `TM_PRICE_STARTUP_TIMEOUT_SECONDS`
- `TM_HTTP_HOST`
- `TM_HTTP_PORT`

A configured price-feed URL does not mean the WebSocket client is implemented; see the outstanding-work list.

## Development

### Requirements

- Python `>=3.11,<3.14`

### Install

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

### Configure

```bash
cp .env.example .env
```

Set a strong `TM_ENGINE_WORKER_TOKEN` and the required deployment-specific values in the local environment. Do not commit `.env`.

### Run tests and quality checks

```bash
pytest
ruff check .
mypy src
```

### Start the API

After configuring the required environment variables:

```bash
uvicorn trustmoney_engine.main:app --host 127.0.0.1 --port 8080
```

The API currently exposes:

- `GET /health` — basic process health response; it is not a full dependency/readiness check.
- `POST /internal/v1/order-intents` — worker-token-protected durable order-intent intake; responds with HTTP 202 when accepted.

## Not implemented — do not treat as production-ready

As tracked in [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md), outstanding work includes:

1. FastAPI-managed startup/shutdown lifecycle for the callable order-intake worker.
2. Quote-driven multi-order account valuation loop and atomic SQLite tick commits.
3. Atomic local liquidation decisions and liquidation event creation.
4. Price Worker WebSocket client, handshake, reconnect, and seven-symbol readiness integration.
5. Outbox dispatcher and safe recovery from ambiguous Supabase acknowledgements.
6. Financial-event application and local completion state transitions.
7. Startup recovery and reconciliation orchestration.
8. Multi-thread/process fencing and complete crash/concurrency integration tests.
9. Cloudflare Order Worker and end-to-end authentication/authorization contract.

Do not connect this foundation to real-money trading or present it as a complete trading engine.

## Documentation maintenance

Update this README and the implementation status document whenever implementation changes. Security and architecture claims must be supported by the actual source code and tests; planned components must remain clearly labeled as planned until implemented and verified.
