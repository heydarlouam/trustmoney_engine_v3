# TrustMoney Engine V3

TrustMoney Engine V3 is the Python authority for demo-trading decisions, account calculations, order lifecycle transitions, liquidation, and application of queued financial events. SQLite is the Engine's durable operational store; Supabase is the bootstrap/synchronization target and the source of queued user/admin financial events.

> **Status: in-progress demo engine. Not approved for live-money or public demo-user traffic.** The trading, liquidation, financial-event, SQLite durability, outbox, recovery, and bounded-concurrency components are implemented and covered by automated tests. Full production readiness, multi-host fencing, complete live price coverage, and end-to-end financial HTTP lifecycle verification remain open.

## Implemented and tested

- **Trading calculations:** Decimal-only commission, margin, realized/unrealized PnL, account metrics, bid/ask execution sides, instrument size/price precision, and quote freshness validation.
- **Order lifecycle:** Market, limit, and stop order placement; pending triggers/fills; insufficient-margin pending rejection; SL/TP evaluation (SL precedence); manual close/cancel; protection modification; versioned transitions.
- **Market processing:** BiQuote Worker WebSocket client with strict handshake and tick validation, out-of-order protection, Engine-local quote freshness, bounded tick queue, seven-symbol readiness, account-level quote gating, and atomic SQLite updates.
- **Liquidation:** Equity <= 0 triggers account-level liquidation only when all seven symbols have fresh quotes. Open orders close at correct bid/ask, pending orders cancel, margins release, and one account-level sync event commits atomically.
- **Financial events:** Supabase financial-event claim/lease/renew/fail/complete flow; deposit approval/rejection, withdrawal request/approval/rejection, and balance adjustment application. A withdrawal request is accepted only when no Open or Pending order exists at registration; the Engine never closes orders for withdrawal. The Engine debits the amount before admin review, after which trading is allowed. Approval changes transaction status without another balance delta. Rejection is allowed only when the account has no Open or Pending orders at the admin decision; the exact amount is refunded once, and orders opened after that decision are preserved. Local-first intake timestamps and account locks protect request/review ordering. Prepared completion recovery handles lost remote responses.
- **Durable local state:** SQLite WAL + FULL synchronous mode, immediate transactions, durable account snapshots, active orders, intake queue, Outbox, financial receipts, idempotency receipts, lease recovery, and terminal-order cleanup only after confirmed Supabase acknowledgement.
- **Supabase integration:** Atomic bootstrap; order, pending-fill, and liquidation sync RPCs; financial-event RPC adapter; Decimal-preserving JSON serialization/deserialization. GitHub Actions exercises the PostgREST HTTP bootstrap/order/pending-fill/liquidation success paths and idempotent replay.
- **Lifecycle and concurrency:** FastAPI-managed startup/shutdown; same-host single-instance SQLite process lock; bounded independent-account intake, financial, outbox and market processing; per-account mutation locks; worker-thread market evaluation; shutdown waits for in-flight account work.
- **Capacity verification:** Deterministic stress test with 32 accounts and 96 open orders, proving a configured eight-account parallel execution cohort, snapshot/version correctness, SQLite integrity, and worker drain.

## Architecture boundaries

```text
BiQuote -> Cloudflare Price Worker / Durable Object -> Python Engine
Flutter -> Cloudflare Order Worker (not implemented) -> Python Engine API
Python Engine -> SQLite durable state -> Supabase synchronization
Supabase financial_events -> Python Engine financial-event worker
```

- Python Engine alone makes trading and financial calculations.
- Supabase does not receive prices and is not the order-ingress queue.
- Cloudflare Order Worker is a future order-only gateway. It must not process deposits or withdrawals.
- `order_events` and `liquidation_events` are completed synchronization receipts, not inbound work queues.
- `financial_events` is the Supabase-to-Engine financial work queue.
- SQLite account snapshots remain durable even when RAM Runtime is evicted. Terminal local order rows are removed only after matching Supabase acknowledgement.
- One Engine process per SQLite database is enforced on the same host/local filesystem. This is not distributed multi-host fencing; do not run multiple Engine replicas against independent local databases as if they were coordinated.
- SQLite WAL permits concurrent readers; SQLite write transactions remain serialized.

## Current release gates

1. Complete deterministic and integration coverage for every financial event type, including valid PostgREST HTTP success-path and idempotency tests for the full financial lifecycle.
2. Restore the 16 missing SQL migration source files: 21 migrations are registered in the live project, and five applied SQL migration files are currently in this repository. Recover the exact applied sources; do not reconstruct them by guessing. Recover the exact applied sources; do not reconstruct them by guessing.
3. Applied and verified the function-only withdrawal-policy migration `20261205115000_withdrawal_review_policy_v2.sql`. It adds no tables, checks request-time flatness and admin-rejection flatness under the account lock, allows trading after debit, and uses English validation errors.
4. Verify Supabase Data API exposed schemas and effective privileges, especially that `private` is not exposed. The private schema currently contains SECURITY DEFINER implementations invoked by authenticated invoker wrappers; keep their internal authorization checks and schema exposure restrictions intact.
5. Verify the live Price Worker produces fresh ticks for all seven required symbols for a sustained observation. A strict Saturday 180-second run confirmed the Engine handshake but received live ticks only for BTCUSD and ETHUSD; the other five were not live and global readiness correctly remained false. The smoke now checks upstream market state and is scheduled for weekdays at 14:30 UTC; the gate remains open until an all-seven-symbol run passes.
6. Add deployment-level recovery drills, metrics/alerting, queue-age visibility, resource limits, and documented operational procedures.
7. Re-run the complete CI, Supabase HTTP smoke, and capacity/recovery suite before considering the Engine complete.

Do not begin Cloudflare Order Worker implementation until these Engine release gates are closed and the user explicitly approves the next phase.

## Authentication and secrets

The internal FastAPI order-intent endpoint uses `X-Worker-Token` with constant-time comparison. This is a shared service-to-service credential, **not end-user authentication**; the future Order Worker must authenticate/authorize users before forwarding intents. The Engine's `TM_SUPABASE_SERVICE_ROLE_KEY` is server-only and must never be embedded in Flutter, browser code, or a Cloudflare Worker bundle.

Required settings are documented in [.env.example](.env.example). Never commit `.env` or real credentials.

## Development

Python >=3.11,<3.14.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
cp .env.example .env
pytest
ruff check .
mypy src
```

Start with `uvicorn trustmoney_engine.main:app --host 127.0.0.1 --port 8080` after configuring required settings.

- `GET /health` reports process liveness.
- `GET /ready` reports market-data readiness and is HTTP 200 only after the Worker handshake and fresh quotes for all seven symbols.
- `POST /internal/v1/order-intents` is a shared-worker-token-protected durable intake endpoint. It returns 202 only when the Supabase-backed intake worker is running and the request has been committed to SQLite; otherwise it returns 503. A temporary Supabase outage with the worker still running is handled through the durable retry queue.

See [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) for phase history, [docs/FINAL_ENGINE_AUDIT_PLAN.md](docs/FINAL_ENGINE_AUDIT_PLAN.md) for the completion matrix and remaining phases, [docs/SUPABASE_CONTRACT.md](docs/SUPABASE_CONTRACT.md) for the RPC contract, and [docs/SUPABASE_APPLIED_STATE.md](docs/SUPABASE_APPLIED_STATE.md) for the live database audit.