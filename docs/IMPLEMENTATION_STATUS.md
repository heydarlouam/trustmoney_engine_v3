# Implementation status

## Built and tested in this package

- Domain primitives for instruments, quotes, accounts and orders.
- Decimal-only formulas and bid/ask execution-side helpers.
- Quote freshness and instrument size checks.
- BiQuote Price Worker WebSocket client with strict tick parsing, exact worker handshake identity, bounded reconnect backoff, and seven-symbol market readiness.
- Engine-local receive-time freshness tracking, separate from worker receivedAt ordering metadata.
- FastAPI-managed Price Feed start/stop lifecycle, bounded startup readiness wait, and HTTP /ready status reporting.
- SQLite WAL + FULL synchronous durability and immediate write transactions.
- Durable account snapshot with separate Supabase and local versions.
- Local order-intake queue with per-user FIFO, leases, retry and dead-letter state.
- Supabase outbox with exact-payload retention, per-user FIFO, leases, retry and dead-letter state.
- Atomic local result commit: account/order state + intake completion + outbox insertion.
- Supabase ACK handling: update confirmed account version and only then delete terminal local order rows.
- Persistent idempotency receipts/tombstones.
- RAM Runtime lazy loading and safe idle eviction.
- Conditional account bootstrap matching the requested rule.
- Worker-token protected FastAPI intake endpoint.
- Supabase RPC adapter matching the applied database contract.

## Not implemented yet — do not connect to live trading

1. Quote-driven account valuation loop and atomic multi-order SQLite tick commit (the feed is connected, but ticks are not yet applied to account/order valuation).
2. Atomic local liquidation decision and liquidation event creation.
4. Outbox dispatcher and ambiguous Supabase ACK recovery loop.
5. Financial-event application processor and local financial-event completion state transitions.
6. Startup recovery/reconciliation orchestration across SQLite and Supabase.
7. Multi-thread/process fencing and complete crash/concurrency integration suite.
8. Cloudflare Order Worker implementation and end-to-end authentication contract.

This package is the clean starting codebase for iterative development, not a production trading engine.

## Foundation quality gate — 2026-12-05

- GitHub Actions verified the existing test suite successfully.
- Ruff reported 50 safe autofixable findings; the fixes were applied and the subsequent Ruff check passed.
- Mypy strict check passed on `src`.
- The CI workflow was restored to read-only permissions and normal verification commands after applying the one-time formatting fixes.
- This records a quality-gate result only. It does not mark the trading processor, liquidation, financial-event processor, or recovery work as complete.


## Trading processor progress — Phase 2 (in progress)

Implemented as a deterministic decision layer in `trading/processor.py`:

- Market order entry uses ask for buy and bid for sell; commission and initial margin are calculated with Decimal arithmetic.
- Pending limit/stop trigger conditions use the configured bid/ask side; pending margin is released on fill or cancellation.
- Pending fills are rejected when the actual fill price no longer has sufficient free margin.
- Open-position floating PnL uses the close-side quote; account equity, free margin and margin level are recalculated.
- Stop Loss is evaluated before Take Profit.
- Manual close, pending cancellation and protection-level modification decisions are represented as version-incrementing order transitions.
- Every active order symbol requires a fresh quote before multi-symbol valuation.
- OrderIntakeWorker claims durable requests from intake_queue, applies place/modify/cancel/close decisions, and uses the existing bootstrap, Runtime, and MarketState interfaces.
- Each accepted intent commits its account snapshot, changed order, completed intake row, completed request receipt, and one sync_order Outbox row through the existing SQLite transaction.
- Runtime cache refresh occurs only after the SQLite commit. The worker retries transient failures without losing the accepted request.
- Bootstrap ignores only the currently claimed request when checking unresolved work; prior unresolved Outbox syncs continue to block later user requests.

The worker is currently an explicitly callable processing service; it is not yet started by the FastAPI application lifecycle. The Supabase Outbox dispatcher and its exact live RPC payload/ACK integration are not implemented or verified here. Quote-driven multi-order tick commits, liquidation, financial-event processing, startup recovery and process fencing remain outstanding. Do not enable trading based on this partial phase.

### Intake integration quality gate — 2026-12-05

- GitHub Actions run 47494306807 passed.
- pytest: 36 passed, 2 third-party deprecation warnings.
- Ruff: passed.
- Mypy: passed with no issues in 19 source files.
- No Supabase schema, Cloudflare Worker, or external account data was changed.


## Price Feed integration progress — Phase 3 (client and readiness implementation complete)

- Added an asynchronous WebSocket client for the configured Cloudflare Price Worker endpoint.
- Parses and retains the observed JSON tick contract (type, symbol, bid, ask, mid, timestamp, receivedAt, source) using Decimal JSON numbers; rejects unsupported symbols, invalid prices/timestamps, non-BiQuote sources, and malformed messages.
- Accepts only the exact connected handshake identity service=trustmoney-price-hub and provider=BiQuote. Durable snapshot entries are not treated as live quotes.
- Uses worker receivedAt only for out-of-order rejection. Freshness is measured from the Engine-local receive clock.
- Reconnects with bounded exponential backoff; a valid handshake resets the backoff. Socket-open, handshake-complete, and all-seven-symbol-ready are distinct states.
- FastAPI starts and stops the feed client, waits a bounded period for initial readiness without crashing on timeout, and exposes GET /ready with disconnected, awaiting_handshake, missing_symbols, stale_symbols, or ready.
- This phase does not yet apply ticks to account/order valuation, start the durable order-intake worker, or implement liquidation. Trading remains disabled/incomplete.

### Price Feed quality gate — 2026-12-05

- GitHub Actions run 47495110434 passed on commit bf0f6a95d8d29a4b660ee7d3f0fac6402e4ccce1.
- pytest: 47 passed, 2 third-party deprecation warnings.
- Ruff: passed.
- Mypy: passed with no issues in 21 source files.
- Automated tests cover the supplied tick shape, Decimal parsing, invalid-message rejection, exact handshake identity, worker receive-time ordering, Engine-local freshness, all-seven-symbol readiness, and degraded HTTP readiness.
- A live connection smoke test against the deployed Cloudflare Worker has not been performed. Quote-driven account valuation and order execution are still not wired to incoming ticks.
