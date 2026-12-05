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

1. Atomic local liquidation decision and liquidation event creation.
2. Outbox dispatcher and ambiguous Supabase ACK recovery loop.
3. Financial-event application processor and local financial-event completion state transitions.
4. Startup recovery/reconciliation orchestration across SQLite and Supabase.
5. Multi-thread/process fencing and complete crash/concurrency integration suite.
6. Cloudflare Order Worker implementation and end-to-end authentication contract.
7. Automatic startup/lifecycle integration for the durable order-intake worker and Supabase bootstrap service.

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
- Latest live Engine-client smoke test run 47496154406 passed using the actual `PriceFeedClient.start()` loop: `/health` reported `feed=live`, the WebSocket opened, the exact Worker handshake completed, and the Engine callback accepted 109 BTCUSD ticks and 31 ETHUSD ticks in the 30-second observation. XAUUSD, XAGUSD, UKOIL, USOIL, and US30 did not emit fresh ticks during that window. The Worker had seven persisted snapshots, which are not treated as live quotes.
- The live stream is confirmed, but global seven-symbol market readiness was not achieved during the observation. `GET /ready` must remain unavailable until all seven symbols have fresh live ticks.


## Quote-driven account processing — Phase 4 (local processing implemented; integration in progress)

- Every accepted Worker tick is published to the account market processor only after validation and MarketState acceptance.
- MarketQuote retains the Engine-local receive timestamp separately from Worker receivedAt. Freshness checks use the Engine-local clock; Worker receivedAt is only the out-of-order key.
- A bounded FIFO tick queue preserves tick order and captures immutable quote snapshots. Queue overflow or an unexpected processing exception marks the processor degraded and makes /ready return HTTP 503 rather than silently dropping execution-relevant ticks.
- AccountMarketProcessor evaluates each account's complete active-order symbol set. If any required quote is missing or stale, the entire account is skipped for that tick; no partial account valuation is committed.
- Intake mutations and market-tick mutations share a per-user async lock.
- Each account tick uses the existing OrderProcessor for floating PnL, pending fills, SL/TP and account metrics. SQLite commits the account snapshot, changed orders, and transition outbox events in one BEGIN IMMEDIATE transaction. Terminal orders remain local until a future Supabase ACK deletes them.
- Floating-PnL-only ticks update SQLite only; they do not create Supabase writes. Outbox version expectations are chained behind existing unresolved events.
- Local tests cover multi-symbol quote gating, Engine-local staleness, account metrics, pending fills, SL/TP transitions, multi-order atomic commits, outbox version chaining, queue overflow, and transaction rollback.
- This phase does not implement liquidation. The Outbox dispatcher and live Supabase RPC payload/ACK contract are still not implemented or verified; transition events are durably queued but not synchronized yet. The durable order-intake worker is still not started by the app lifecycle.

### Live Worker smoke and Phase 4 quality gate — 2026-12-05

- Live Engine-client smoke workflow: [run 47496154406](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47496154406) — passed.
- Engine CI on latest code: [run 47496154409](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47496154409) — passed.
- pytest: 57 passed, 2 third-party deprecation warnings.
- Ruff: passed.
- Mypy: no issues in 23 source files.
- No Supabase schema, Supabase data, or Cloudflare Worker was changed.
