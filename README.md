# TrustMoney Engine V3

TrustMoney Engine V3 is the Python authority for demo-trading decisions, account calculations, order lifecycle transitions, liquidation, and application of queued financial events. SQLite is the Engine's durable operational store; Supabase is the bootstrap/synchronization target and the source of queued user/admin financial events.

> **Status: in-progress demo engine. Not approved for live-money or public demo-user traffic.** Engine CI (140 tests, Ruff, Mypy) and the real Supabase PostgREST HTTP suites for order/liquidation and the current financial-event lifecycle have passed. Pending-order entry-price/size modification and Engine-side market-state handling are implemented on the active work branch. Supabase-owned financial balance mutation, the matching Price Worker contract, sustained all-seven-symbol live quotes, full race coverage, multi-host fencing, and operational release gates remain open.

## Implemented and tested

- **Trading calculations:** Decimal-only commission, margin, realized/unrealized PnL, account metrics, bid/ask execution sides, instrument size/price precision, and quote freshness validation.
- **Order lifecycle:** Market, limit, and stop order placement; pending triggers/fills; insufficient-margin pending rejection; pending-order entry-price and size modification with margin recalculation; SL/TP evaluation (SL precedence); manual close/cancel; protection modification; versioned transitions.
- **Market processing:** BiQuote Worker WebSocket client with strict handshake and tick validation, out-of-order protection, Engine-local quote freshness, bounded tick queue, seven-symbol readiness, per-symbol open/closed state, retained last-known quotes for closed markets, deferred SL/TP and pending triggers, and atomic SQLite updates. The matching Worker-side status polling/broadcast contract is not yet implemented or deployed.
- **Liquidation:** Equity <= 0 triggers account-level liquidation only when all seven symbols have fresh quotes. Open orders close at correct bid/ask, pending orders cancel, margins release, and one account-level sync event commits atomically.
- **Financial events:** Supabase financial-event claim/lease/renew/fail/complete flow; deposit approval/rejection, withdrawal request/approval/rejection, and balance adjustment application. A withdrawal request is accepted only when no Open or Pending order exists at registration; the Engine never closes orders for withdrawal. The Engine debits the amount before admin review, after which trading is allowed. Approval changes transaction status without another balance delta. Rejection is allowed only when the account has no Open or Pending orders at the admin decision; the exact amount is refunded once, and orders opened after that decision are preserved. Local-first intake timestamps and account locks protect request/review ordering. Prepared completion recovery handles lost remote responses.
- **Durable local state:** SQLite WAL + FULL synchronous mode, immediate transactions, durable account snapshots, active orders, intake queue, Outbox, financial receipts, idempotency receipts, lease recovery, and terminal-order cleanup only after confirmed Supabase acknowledgement.
- **Supabase integration:** Atomic bootstrap; order, pending-fill, and liquidation sync RPCs; financial-event RPC adapter; Decimal-preserving JSON serialization/deserialization. GitHub Actions exercises authenticated PostgREST HTTP bootstrap/order/pending-fill/liquidation and deposit/withdrawal/adjustment/retry flows, including idempotent replay and disposable-data cleanup. This verifies the current Engine-driven financial completion model; it does not yet move balance mutation ownership to Supabase.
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

1. **Move financial balance mutation ownership to Supabase.** Implement atomic RPCs for account balance, transaction status, and balance-history changes while preserving the currently verified withdrawal/deposit semantics. Keep Engine trading calculations authoritative and retain the existing financial worker until replacement reconciliation is proven.
2. **Complete financial race/security HTTP coverage.** Add insufficient-balance, active-order withdrawal, admin rejection while active orders exist, withdrawal/order-intake race, concurrent admin review, retry-after-ambiguous-response, and exact-once refund tests.
3. **Implement and deploy the Price Worker market-state contract.** The Engine branch expects marketStates in the handshake, market_state events, and marketState=open on live ticks. Do not deploy the Engine changes against the old Worker.
4. **Prove sustained live prices for all seven symbols.** The strict Saturday run received live ticks only for BTCUSD and ETHUSD; the other five symbols were not live. The weekday smoke remains required.
5. **Recover the 16 missing SQL migration source files.** The live project now has 25 registered migrations and this repository branch has nine SQL source files. Recover the exact historical sources; do not reconstruct them by guessing.
6. **Complete the remaining code-level security review** of SECURITY DEFINER functions, request authorization, service credentials, RLS/grants, and operational secret handling. The private-schema exposure check is verified by HTTP 406 / PGRST106; preserve internal authorization checks.
7. **Add deployment-level recovery drills, metrics/alerting, queue-age visibility, resource limits, backup/restore and rollback procedures.**
8. **Run final acceptance.** Current work-branch evidence: Engine CI run 47566339517 passed with 140 tests, Ruff, and Mypy; Supabase PostgREST run 47566339546 passed, including financial HTTP lifecycle, order modification, liquidation, idempotency, and cleanup. Repeat after all remaining changes.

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