# TrustMoney Engine V3

TrustMoney Engine V3 is the Python authority for demo-trading decisions, account
calculations, order lifecycle transitions, and liquidation. Supabase owns
financial balance mutation; the Engine currently orchestrates the durable event
queue and local-first withdrawal-order checks. SQLite is the Engine's durable operational
store; Supabase is the bootstrap/synchronization target and source of queued
user/admin financial events.

> **Status: in-progress demo engine. Not approved for live-money or public demo-user traffic.**
> The current mainline has 138 passing tests and successful real PostgREST
> HTTP integration. Market-state handling is implemented in the Engine but is
> not deployable until the Price Worker emits the new market-state contract.

## Project dashboard

See [`docs/PROJECT_ROADMAP.md`](docs/PROJECT_ROADMAP.md) for the current Single Engine goal, scope decisions, verified progress metrics, and remaining work. This is the live project dashboard and should be updated at each completed phase.

## Implemented and tested

- **Trading calculations:** Decimal-only commission, margin, realized/unrealized
  PnL, account metrics, bid/ask execution sides, instrument precision, and
  quote freshness validation.
- **Order lifecycle:** Market, limit, and stop placement; pending triggers/fills;
  insufficient-margin rejection; SL/TP evaluation with SL precedence; manual
  close/cancel; protection modification; pending entry-price/size modification.
- **Pending modification:** Margin reservation is recalculated when size or entry
  price changes. Engine validates size bounds/step, price precision, and free
  margin. Supabase persists the new size and prevents size changes on open orders.
- **Market processing:** BiQuote Worker WebSocket client, strict handshake/tick
  validation, out-of-order protection, Engine-local quote freshness, bounded tick
  queue, immutable quote/status snapshots, and bounded account processing.
- **Engine market-state behavior (Worker integration pending):** Closed markets
  retain the last valid quote; Pending triggers and SL/TP are deferred; open
  symbols continue processing; market orders and manual closes are rejected for
  closed/unknown markets; pending orders may be registered while closed.
- **Liquidation:** Account-level liquidation when equity is non-positive. Open
  symbols use fresh quotes; closed symbols use their retained last quote. The
  durable liquidation Outbox payload records per-symbol quote provenance and
  timestamps. The Worker must emit market-state events before this can be deployed.
- **Financial events:** Supabase computes and atomically applies deposit,
  withdrawal debit/refund, approval/rejection, and admin adjustments. Engine
  handles queue claim/lease, local-first withdrawal-order gating, and SQLite
  reconciliation; exact-once replay is stored by Supabase.
- **Order HTTP verification:** Real PostgREST tests cover pending fill and
  modification, open-order SL/TP changes, stale-version rejection, manual close,
  pending cancel, liquidation, exact replay, and terminal history query.
- **Financial HTTP verification:** Real authenticated PostgREST tests cover
  deposit/withdrawal request and review, debit/refund, adjustment, failed-event
  retry, duplicate request idempotency, local-first/insufficient-balance rejection,
  tampered payload and orphan-transaction guards, replay, and cleanup.
- **Durable local state:** SQLite WAL + FULL synchronous mode, immediate
  transactions, durable account snapshots, active orders, intake queue, Outbox,
  financial receipts, idempotency receipts, lease recovery, and terminal-order
  cleanup only after confirmed Supabase acknowledgement.
- **Supabase integration:** Atomic bootstrap; order, pending-fill, and liquidation
  sync RPCs; financial-event adapter; Decimal-preserving JSON serialization.
- **Capacity verification:** Deterministic stress test with 32 accounts, 96 open
  orders, and eight concurrent account worker threads.

## Architecture boundaries

```text
BiQuote -> Cloudflare Price Worker / Durable Object -> Python Engine
Flutter -> future Cloudflare Order Worker -> Python Engine API -> SQLite
Python Engine -> Supabase synchronization
Supabase financial_events -> Engine queue/lease orchestrator ->
Supabase engine_apply_financial_event_v1 -> SQLite authoritative snapshot
```

- Python Engine alone makes trading calculations and execution decisions.
- Supabase does not receive prices and is not the order-ingress queue.
- Cloudflare Order Worker is a future order-only gateway. It must not process
  deposits or withdrawals.
- `order_events` and `liquidation_events` are completed synchronization receipts,
  not inbound work queues.
- `financial_events` is the current Supabase-to-Engine financial work queue.
- Supabase is the sole authority for financial balance mutation. The legacy
  completion RPC remains temporarily for rollback compatibility; remove it only
  after all Engine instances are upgraded and the new path completes an operational soak.
- SQLite account snapshots remain durable after RAM Runtime eviction. Terminal
  order rows are removed only after matching Supabase acknowledgement.
- One Engine process per SQLite database is enforced on the same host/local
  filesystem. This is not distributed multi-host fencing.

## Current verification

- Engine CI run `47570828507`: 138 tests passed, Ruff passed, Mypy passed.
- PostgREST HTTP integration run `47570828448`: order and financial lifecycle,
  protection modification, manual close, cancel, liquidation, history query,
  retries, payload validation, idempotency, and cleanup passed.
- Supabase live project `trustmoney_tm`: 28 registered migrations.
- Repository contains 12 applied migration source files; 16 original sources
  remain missing. See `docs/SUPABASE_APPLIED_STATE.md`.
- Post-test disposable row counts are zero; instruments remains at seven.

## Supabase ↔ GitHub synchronization

The live project migration inventory, installed extensions, and generated public
database types are committed under `supabase/snapshots/`. The scheduled
schema-only export workflow is documented in
[`docs/SUPABASE_GITHUB_SYNC.md`](docs/SUPABASE_GITHUB_SYNC.md). Add the GitHub
repository secret `SUPABASE_DB_URL` to enable the first full schema dump and
daily drift pull request. The workflow never exports application table rows or
secrets and never writes to the live database.

## Release gates still open

1. Add the GitHub repository secret `SUPABASE_DB_URL` and run the first full
   schema-only snapshot; the workflow then opens daily drift-review PRs.
2. Update and deploy the Price Worker market-state contract described in
   `docs/MARKET_STATE_CONTRACT.md`; test open/closed/reopen, stale suppression,
   pending/SLTP deferral, gap execution, and liquidation provenance end-to-end.
3. Complete instrument boundary/precision cases and a true concurrent race between
   pending fill and SL/TP modification; stale-version rejection is already tested.
4. Run network chaos, crash/recovery, sustained mixed load, and restore drills.
5. Recover the 16 missing original migration sources or establish a clearly
   labelled canonical schema baseline. Do not invent historical migration SQL.
6. Complete the code-level security review and operational runbook; the latest
   warning-threshold Supabase scan returned no Warning-level issues.
7. Verify all seven live symbols simultaneously during a weekday observation.

Partial Close is explicitly deferred. Cloudflare Order Worker remains deferred
until Engine release gates are closed. No new Supabase tables without a
demonstrated need and explicit approval.
