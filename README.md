# TrustMoney Engine V3

TrustMoney Engine V3 is an **in-progress Python demo-trading engine foundation**. The intended boundary is that the Engine owns trading decisions and financial calculations, while the backend provides account/bootstrap data and receives durable result synchronization.

> **Status: in-progress demo engine — not ready for live or demo-user trading.** The current branch implements quote-driven account valuation, account-level atomic liquidation, a durable Supabase Outbox Dispatcher, and FastAPI-managed Order Intake startup/recovery. Financial-event application, successful PostgREST service-role round trips, process fencing, and the Cloudflare Order Worker remain incomplete.

## Implemented foundation

The following is present in the current source tree:

- **Domain model:** instrument, quote, account snapshot, order, and lifecycle status types in `src/trustmoney_engine/domain.py`.
- **Financial calculations:** Decimal-based commission, margin, realized/unrealized PnL, bid/ask execution-side helpers, account metrics, size checks, and quote freshness checks in `trading/calculations.py`.
- **Trading decision layer (partial):** deterministic Market/Pending order decisions, quote-driven valuation, SL/TP ordering, and manual order mutation decisions in `trading/processor.py`.
- **Durable intake worker:** claims accepted requests, applies place/modify/cancel/close decisions, and atomically commits the local account snapshot, changed order, request completion, and Supabase Outbox intent. FastAPI starts and stops it when Supabase server credentials are configured.
- **SQLite durability:** WAL journal mode, FULL synchronous setting, immediate write transactions, account snapshots, local orders, request receipts, intake queue, outbox, financial-event receipts, and engine metadata in `storage/sqlite_store.py`.
- **Request intake API:** FastAPI health endpoint and worker-token-protected order-intent intake endpoint in `api/app.py`. Accepted requests are durably recorded in SQLite; this endpoint does not itself execute trades.
- **Runtime cache:** lazy account runtime loading and guarded idle eviction in `runtime/manager.py`.
- **Conditional account bootstrap:** local active-order check, unresolved-work checks, Supabase bootstrap call, and basic trading-eligibility checks in `runtime/bootstrap.py`.
- **Supabase RPC adapter:** server-side HTTP RPC methods for bootstrap, order/pending-fill/liquidation sync, and financial-event operations in `integrations/supabase.py`.
- **Market data integration:** reconnecting BiQuote WebSocket client, strict JSON tick parsing, worker handshake validation, Engine-local freshness, out-of-order protection, and seven-symbol readiness in `marketdata/price_feed.py`, `marketdata/state.py`, and `marketdata/readiness.py`.
- **Live Worker verification:** deployed Worker health and the actual Engine PriceFeedClient WebSocket handshake verified; 109 BTCUSD and 31 ETHUSD ticks accepted in the 30-second observation. Five symbols had no fresh tick, so global seven-symbol readiness remains false.
- **Quote-driven account processing:** ordered bounded tick queue, per-account fresh-symbol gating, shared account mutation locks, and atomic SQLite account/order/outbox commits in `trading/market_loop.py`. Floating-PnL-only ticks do not create Supabase writes.
- **Atomic liquidation:** Equity <= 0 triggers one account-level close/cancel decision after all seven instrument quotes are fresh. All order states, final account metrics, and one liquidation Outbox event commit in one SQLite transaction.
- **Outbox Dispatcher:** `trading/outbox.py` routes order, pending-fill, and liquidation events to the matching Supabase RPC; it validates ACK identity/version/state and retries ambiguous responses with the exact original payload.
- **Startup recovery:** FastAPI restores Runtime for active/unresolved accounts, starts Outbox delivery before Order Intake, and reclaims expired durable leases after restart.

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

This diagram describes the target architecture, **not a claim that every arrow is implemented**. Quote-driven multi-order tick commits, account-level atomic liquidation, the SQLite Outbox Dispatcher, and FastAPI-managed Order Intake/restart recovery are implemented in this repository. The Cloudflare Order Worker, financial-event application processor, multi-process fencing, and production deployment controls remain outstanding.

SQLite preserves account snapshots and operational work across Runtime eviction. Bootstrap hydration is committed atomically with its active orders and unresolved financial-event receipts. The Supabase adapter preserves PostgreSQL numeric values as Decimal on both request and response paths. A valid HTTP success-path test against PostgREST using the deployment's service-role key remains a release gate.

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

`TM_PRICE_FEED_WS_URL` configures the WebSocket endpoint. The client is started by FastAPI when this value is non-empty. Startup waits up to `TM_PRICE_STARTUP_TIMEOUT_SECONDS` for all seven symbols; timeout leaves the service running but not market-ready. The optional feed token is not used because the Worker authentication header contract has not been verified.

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

- `GET /health` — basic process health response.
- `GET /ready` — market-feed readiness; returns HTTP 200 only after a valid Worker handshake and fresh quotes for all seven supported symbols, otherwise HTTP 503.
- `POST /internal/v1/order-intents` — worker-token-protected durable order-intent intake; responds with HTTP 202 when accepted.

## Remaining work — do not treat as production-ready

As tracked in [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md), outstanding work includes:

1. Financial-event application and local completion state transitions.
2. Valid PostgREST HTTP success-path tests using the deployment service-role key.
3. Multi-thread/process fencing and complete crash/concurrency integration tests.
4. Cloudflare Order Worker and end-to-end authentication/authorization contract.

Do not connect this foundation to real-money trading or present it as a complete trading engine.

## Documentation maintenance

Update this README and the implementation status document whenever implementation changes. Security and architecture claims must be supported by the actual source code and tests; planned components must remain clearly labeled as planned until implemented and verified.


Latest verification (2026-12-05): Main CI run 47500399887 passed with 69 tests, Ruff, and strict Mypy (24 source files), after PR #2 was merged. The earlier live Engine PriceFeedClient smoke also passed. See [implementation status](docs/IMPLEMENTATION_STATUS.md) for the observed per-symbol live feed state and remaining integration gates.
