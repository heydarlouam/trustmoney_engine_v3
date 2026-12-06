# TrustMoney Engine V3

TrustMoney Engine V3 is the Python authority for demo-trading decisions, account
calculations, order lifecycle transitions, and liquidation. Supabase owns users,
account snapshots, all financial balance mutations, and durable transaction
history. SQLite is the Engine's durable operational store for account snapshots,
active orders, order intake, and synchronization outbox records.

> **Status: in-progress demo engine. Not approved for live-money or public demo-user traffic.**
> Phase 2 (remove Engine-side financial workflows) is implemented and its live
> Supabase/PostgREST acceptance passed on PR #12. PR review/merge and Flutter
> consumer confirmation remain; the Engine runtime has not been deployed.

## Project dashboard

See [`docs/PROJECT_ROADMAP.md`](docs/PROJECT_ROADMAP.md) for the Single Engine goal,
scope decisions, verified progress metrics, and remaining work.

## Architecture boundaries

```text
BiQuote -> Cloudflare Price Worker / Durable Object -> Python Engine
Flutter -> Supabase authenticated financial RPCs -> account/transaction state
Flutter -> future Cloudflare Order Worker -> Python Engine API -> SQLite
Python Engine -> Supabase order / pending-fill / liquidation synchronization
Python Engine -> Supabase account bootstrap and balance/version reconciliation
```

- Python Engine alone makes trading calculations and execution decisions.
- Supabase does not receive prices and is not the order-ingress queue.
- Flutter submits deposits, withdrawals, admin reviews, and balance adjustments
  directly to Supabase. These operations must complete while Engine is offline.
- The Engine does not claim, lease, retry, approve, reject, or apply financial events.
- Supabase is the sole authority for balance changes. Financial transaction
  records and the `financial_events` audit/result table remain in Supabase.
- The Engine retains the minimum account bootstrap and account-version
  reconciliation needed to trade safely after an external balance change.
- Cloudflare Order Worker is a future order-only gateway. It must not process
  deposits or withdrawals.
- One active Engine process uses one durable SQLite database. Multi-Engine,
  horizontal scaling, and distributed multi-host fencing are deferred.

## Implemented and tested

- **Trading calculations:** Decimal-only commission, margin, realized/unrealized
  PnL, account metrics, bid/ask execution sides, instrument precision, and
  quote freshness validation.
- **Order lifecycle:** Market, limit, and stop placement; pending triggers/fills;
  insufficient-margin rejection; SL/TP evaluation with SL precedence; manual
  close/cancel; protection modification; pending entry-price/size modification.
- **Market processing:** BiQuote Worker WebSocket client, strict handshake/tick
  validation, out-of-order protection, Engine-local quote freshness, bounded tick
  queue, immutable quote/status snapshots, and bounded account processing.
- **Market-state behavior (Worker integration pending):** Closed markets retain
  the last valid quote; Pending triggers and SL/TP are deferred; open symbols
  continue processing; market orders and manual closes are rejected for
  closed/unknown markets; pending orders may be registered while closed.
- **Liquidation:** Account-level liquidation when equity is non-positive. Open
  symbols use fresh quotes; closed symbols use their retained last quote. The
  durable liquidation Outbox payload records per-symbol quote provenance and
  timestamps. The Worker must emit market-state events before this can be deployed.
- **Durable local state:** SQLite WAL + FULL synchronous mode, immediate
  transactions, durable account snapshots, active orders, order-intake queue,
  synchronization Outbox, idempotency receipts, lease recovery, and terminal-order
  cleanup only after confirmed Supabase acknowledgement.
- **Supabase integration:** Atomic account bootstrap; order, pending-fill, and
  liquidation sync RPCs; durable local-first order-intent reservation; periodic
  reconciliation of authoritative account balance/version while positions are open.
- **Financial workflow removal (PR #12):** Engine financial worker and financial
  receipt orchestration are removed. Migration
  `20261206112321_supabase_direct_financial_and_order_intents` moves withdrawal
  debits, Admin reviews, balance adjustments, and failed-event retries into
  synchronous Supabase RPC transactions. Corrective migration
  `20261206112802_fix_order_intent_client_request_type` fixes the UUID/text
  request-id comparison in order sync. Legacy Engine financial queue/apply RPC
  execution is revoked from API roles. The post-apply SQL audit and real
  PostgREST acceptance both passed; PR #12 is ready to merge.
- **Account reconciliation:** External balance/version changes are merged into
  SQLite without replacing local active orders or live floating PnL. Active-order
  identity/terms mismatches fail closed.

## Supabase financial RPC contract after cutover

- Users call `request_deposit_v1` and `request_withdrawal_v1` directly.
- Withdrawal balance debit is synchronous in Supabase. A withdrawal cannot be
  submitted while open positions, pending orders, or pending local-first order
  intents exist. The request returns `engine_processing_required=false`.
- Active Admin alone can approve/reject transactions, adjust balances, and retry
  failed financial events. Deputy remains read-only.
- Supabase locks the account and relevant transaction/event rows, computes the
  balance and account metrics, updates transaction status/history, and records
  the idempotent result in one database transaction.
- Engine retains service-role access only to bootstrap and trading synchronization
  plus order-intent registration/rejection. It no longer has execute permission
  on legacy financial claim/complete/fail/renew/apply RPCs.
- No new Supabase tables are created. Existing financial history and Flutter
  financial RPCs remain.

See [`docs/FINANCIAL_WORKFLOW_CUTOVER.md`](docs/FINANCIAL_WORKFLOW_CUTOVER.md)
for the migration, concurrency contract, verification scripts, and cutover steps.

## Current verification

Mainline baseline before the financial-removal branch:
- Engine CI run `47570828507`: 138 tests passed, Ruff passed, Mypy passed.
- Supabase PostgREST integration run `47571238085`: covered order and financial
  lifecycle, retries, idempotency, payload guards, history query, and cleanup.
- Live Supabase project `trustmoney_tm`: **32 registered migrations**.
- `main` currently contains **14** migration source files and does not yet
  contain the two applied cutover sources below; the live database is therefore
  **two migrations ahead of main**.
- PR #12 adds the exact source files for applied migrations
  `20261206112321` and `20261206112802`; its branch contains **16** migration
  source files. **16 historical source files remain absent** and have not been
  reconstructed or invented. See `docs/SUPABASE_APPLIED_STATE.md`.

Financial-removal branch acceptance:
- Engine CI run `47643406550`: 122 tests passed, Ruff passed, Mypy passed.
- Supabase PostgREST run `47644175627`: bootstrap, order/pending-fill/liquidation sync,
  direct financial RPCs, Admin/Deputy/User authorization, idempotency, exact-once
  balance changes, legacy Engine financial RPC revocation, and cleanup all passed.
- Post-test disposable row counts are zero; seven instruments remain.
- The two financial cutover migrations are applied to live Supabase and their
  original SQL sources are present in PR #12. The database has 32 registered
  migrations; main has 14 tracked sources and is two applied migrations behind.
- PR #12 is out of Draft and its PostgREST run passed; the new Engine runtime
  is not deployed.

Do not copy mainline baseline counts forward as branch results.

## Release gates still open

1. Merge PR #12 after review and confirm Flutter handles synchronous RPC
   responses; PostgREST acceptance and legacy Engine RPC revocation are verified.
2. Update and deploy the Price Worker market-state contract described in
   `docs/MARKET_STATE_CONTRACT.md`; test open/closed/reopen, stale suppression,
   pending/SLTP deferral, gap execution, and liquidation provenance end-to-end.
3. Complete instrument boundary/precision cases and a true concurrent race between
   pending fill and SL/TP modification.
4. Run network chaos, crash/recovery, sustained mixed load, and SQLite restore drills.
5. Complete the code-level security review and operational runbook.
6. Recover the 16 missing original migration sources or establish a clearly
   labelled canonical schema baseline. Do not invent historical migration SQL.

Partial Close is explicitly deferred. Cloudflare Order Worker remains deferred
until Engine release gates are closed. No new Supabase tables without a
demonstrated need and explicit approval.
