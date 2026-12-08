# TrustMoney Engine V3

TrustMoney Engine V3 is the Python authority for demo-trading decisions, account
calculations, order lifecycle transitions, and liquidation. Supabase owns users,
account snapshots, all financial balance mutations, and durable transaction
history. SQLite is the Engine's durable operational store for account snapshots,
active orders, order intake, and synchronization outbox records.

> **Status: in-progress demo engine. Not approved for live-money or public demo-user traffic.**
> Financial ownership has been cut over: Supabase performs financial mutations
> synchronously; the Engine has no financial-event consumer. The single source of
> truth for current status, branch integration, blockers, and final acceptance is
> [`PRODUCTION_MASTER_CHECKLIST.md`](PRODUCTION_MASTER_CHECKLIST.md). The Engine
> runtime has not been deployed.

## Project dashboard

See [`PRODUCTION_MASTER_CHECKLIST.md`](PRODUCTION_MASTER_CHECKLIST.md) for the
single current roadmap, branch-by-branch integration decisions, blockers, and
final test/production acceptance status. Older roadmaps are historical references.

## Development setup

See [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) for supported Python versions,
locked installation with uv, local environment configuration, API startup, tests,
and dependency vulnerability auditing.

## Architecture boundaries

```text
BiQuote -> Cloudflare Price Worker / Durable Object -> Python Engine
Flutter -> Supabase authenticated financial RPCs -> account/transaction state
Flutter -> Cloudflare Order Worker -> Python Engine API -> SQLite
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
- Cloudflare Order Worker is the order-only gateway. Its code exists, but
  Engine integration/E2E acceptance and deployment remain release gates. It must
  never process deposits or withdrawals.
- One active Engine process uses one durable SQLite database. Multi-Engine,
  horizontal scaling, and distributed multi-host fencing are deferred.

## Implemented capabilities (final integration tests pending)

- **Trading calculations:** Decimal-only commission, margin, realized/unrealized
  PnL, account metrics, bid/ask execution sides, instrument precision, and
  quote freshness validation.
- **Order lifecycle:** Market, limit, and stop placement; pending triggers/fills;
  insufficient-margin rejection; SL/TP evaluation with SL precedence; manual
  close/cancel; protection modification; pending entry-price/size modification.
- **Market processing:** BiQuote Worker WebSocket client, strict handshake/tick
  validation, out-of-order protection, Engine-local quote freshness, a durable
  SQLite per-symbol Tick journal, independent sequential symbol consumers,
  restart recovery, and bounded account processing. Each committed Tick stores
  its arrival-time market state; per-symbol cursors enforce contiguous local
  processing. Failed events remain pending and retry, while same-symbol Intake
  waits for earlier journaled Ticks to drain. Normal backlog is observable and
  does not trigger an arbitrary low capacity stop. Healthy symbol lanes
  continue independently; account-wide liquidation waits for a coherent quote
  cut. The Engine-side Price Worker protocol v1 now persists source cursors and
  exact Decimal ticks atomically, and sends ACK only after durable append. Replay
  completion is the only normal recovery-clear handoff. See the
  [Tick Queue Backpressure contract](docs/TICK_QUEUE_BACKPRESSURE.md) and
  [Price Feed Protocol v1](docs/ENGINE_PRICE_FEED_PROTOCOL_V1.md).
- **Market-state behavior:** The Price Worker now emits upstream
  `feed_status` transitions and gates market-state refreshes on a healthy
  SignalR session. Engine phase-3 consumes those events, invalidates market
  sessions on feed loss, and allows unrelated fresh symbols to continue.
  Closed-market Pending triggers and SL/TP are deferred; the first fresh tick
  after reopen is the first tradable price. Market orders and manual closes are
  rejected for closed/unknown markets; pending orders may be registered while
  closed.
- **Liquidation:** Account-level liquidation when equity is non-positive. Every
  open position symbol must have a fresh live quote or a retained last quote with
  an explicit closed-market state. A stale/unknown open symbol blocks the entire
  atomic liquidation; partial liquidation and guessed prices are prohibited.
  The durable liquidation Outbox payload records per-symbol quote provenance
  and timestamps. Worker market-state events are implemented; end-to-end Tick
  ACK/Replay remains a separate release gate.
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
  PostgREST acceptance both passed; PR #12 is merged into `main`.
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

## Historical verification snapshots

The run IDs and inventory counts in this section are dated evidence from earlier
mainline and financial-cutover checkpoints; they are not a claim about the
current `production-readiness` HEAD. The root
[`PRODUCTION_ROADMAP.md`](PRODUCTION_ROADMAP.md) is authoritative for current
branch status, current migration inventory, and the latest integrated CI.

Mainline baseline before the financial-removal branch:
- Engine CI run `47570828507`: 138 tests passed, Ruff passed, Mypy passed.
- Supabase PostgREST integration run `47571238085`: covered order and financial
  lifecycle, retries, idempotency, payload guards, history query, and cleanup.
- Live Supabase project `trustmoney_tm`: **32 registered migrations**.
- `main` contains **16** tracked migration source files, including the exact
  applied cutover sources `20261206112321` and `20261206112802` merged by PR #12.
- The live Supabase project has **32 registered migrations**. **16 historical
  source files remain absent** and have not been reconstructed or invented.
  See `docs/SUPABASE_APPLIED_STATE.md`.

Financial-removal branch acceptance:
- Engine CI run `47643406550`: 122 tests passed, Ruff passed, Mypy passed.
- Supabase PostgREST run `47644175627`: bootstrap, order/pending-fill/liquidation sync,
  direct financial RPCs, Admin/Deputy/User authorization, idempotency, exact-once
  balance changes, legacy Engine financial RPC revocation, and cleanup all passed.
- Post-test disposable row counts are zero; seven instruments remain.
- The two financial cutover migrations are applied to live Supabase and their
  original SQL sources are now present in `main` after PR #12. The database has
  32 registered migrations; `main` tracks 16 source files.
- PR #12 is merged and its PostgREST run passed; the new Engine runtime is not
  deployed.

Do not copy mainline baseline counts forward as branch results.

## Release gates still open

1. Confirm Flutter handles synchronous financial RPC responses; PR #12 is
   merged, PostgREST acceptance and legacy Engine RPC revocation are verified.
   Flutter repository/consumer code is not currently available through the
   connected GitHub repositories, so this remains an external confirmation.
2. Complete reliable Worker/Engine Tick delivery: the Engine-local durable
   per-symbol journal is integrated into `production-readiness` (PR #29 was the
   historical implementation PR), and the Price Worker `main` now implements the
   matching protocol v1 — durable per-symbol journal, source event IDs, sequences
   and stream epochs, contiguous ACK, replay/high-watermark handoff and
   retention-gap recovery (`src/protocol.ts`, `src/journal.ts`). The Engine half
   is now covered by `tests/test_price_feed_conformance.py` and
   `conformance/check_engine.py`, which run the Worker's real frames through the
   real client. What remains is live acceptance: deploy the Worker with
   `PRICE_FEED_TOKEN`, run the disconnect/reconnect and open/closed/reopen
   scenarios, and record the results in
   [`docs/INTEGRATION_CONTRACT_V1.md`](docs/INTEGRATION_CONTRACT_V1.md).
3. Complete instrument boundary/precision cases and a true concurrent race between
   pending fill and SL/TP modification.
4. Run network chaos, crash/recovery, sustained mixed load, and SQLite restore drills.
5. Complete the code-level security review and operational runbook.
6. Recover the 16 missing original migration sources or establish a clearly
   labelled canonical schema baseline. Do not invent historical migration SQL.

Partial Close is explicitly deferred. Cloudflare Order Worker remains deferred
until Engine release gates are closed. No new Supabase tables without a
demonstrated need and explicit approval.


## Runflare deployment preparation

The repository includes a Docker runtime and Runflare deployment guide: [docs/DEPLOY_RUNFLARE.md](docs/DEPLOY_RUNFLARE.md). The image listens on container port 3000 and stores its SQLite operational database under the persistent disk mount at `/data`. This is deployment preparation only; it does not mean the Engine has been deployed or passed live readiness acceptance.
