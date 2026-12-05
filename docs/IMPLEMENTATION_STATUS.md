# Implementation status

## Built and tested in this package

- Domain primitives for instruments, quotes, accounts and orders.
- Decimal-only formulas and bid/ask execution-side helpers.
- Quote freshness and instrument size checks.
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

1. Full trading processor and account valuation loop.
2. Pending order trigger engine, SL/TP ordering and execution-price handling.
3. Atomic local liquidation decision and liquidation event creation.
4. Price Worker WebSocket client, handshake, reconnect and seven-symbol readiness.
5. Outbox dispatcher and ambiguous Supabase ACK recovery loop.
6. Financial-event application processor and local financial-event completion state transitions.
7. Startup recovery/reconciliation orchestration across SQLite and Supabase.
8. Multi-thread/process fencing and complete crash/concurrency integration suite.
9. Cloudflare Order Worker implementation and end-to-end authentication contract.

This package is the clean starting codebase for iterative development, not a production trading engine.

## Foundation quality gate — 2026-12-05

- GitHub Actions verified the existing test suite successfully.
- Ruff reported 50 safe autofixable findings; the fixes were applied and the subsequent Ruff check passed.
- Mypy strict check passed on `src`.
- The CI workflow was restored to read-only permissions and normal verification commands after applying the one-time formatting fixes.
- This records a quality-gate result only. It does not mark the trading processor, liquidation, market-data client, financial-event processor, or recovery work as complete.


## Trading processor progress — Phase 2 (in progress)

Implemented as a deterministic decision layer in `trading/processor.py`:

- Market order entry uses ask for buy and bid for sell; commission and initial margin are calculated with Decimal arithmetic.
- Pending limit/stop trigger conditions use the configured bid/ask side; pending margin is released on fill or cancellation.
- Pending fills are rejected when the actual fill price no longer has sufficient free margin.
- Open-position floating PnL uses the close-side quote; account equity, free margin and margin level are recalculated.
- Stop Loss is evaluated before Take Profit.
- Manual close, pending cancellation and protection-level modification decisions are represented as version-incrementing order transitions.
- Every active order symbol requires a fresh quote before multi-symbol valuation.

Tests cover the above decision paths. This is **not yet the complete processing pipeline**: the decision layer is not wired to the intake worker or an atomic multi-order SQLite tick commit. Durable application of a batch of order transitions, request-to-order mutation orchestration, integration with Runtime/API, liquidation, and recovery remain outstanding. Do not enable trading based on this partial phase.
