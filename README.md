# TrustMoney Engine V3

TrustMoney Engine V3 is the Python authority for demo-trading decisions, account calculations, order lifecycle transitions and liquidation. Supabase owns users, account snapshots, instruments, all financial balance mutations and durable transaction/order history. SQLite is the Engine's durable operational store for account snapshots, active orders, order intake and synchronization Outbox records.

> **Status: in-progress demo engine. Not approved for live-money or public demo-user traffic.**  
> Main: \`d321dfff\`. PR #12 (financial workflow cutover) and PR #21 (market-state integration) are merged. Engine runtime deployment and Flutter financial-response confirmation are not verified.

## Architecture boundaries

\`\`\`text
BiQuote -> Cloudflare Price Worker / Durable Object -> Python Engine
Flutter -> Supabase authenticated financial RPCs -> account/transaction state
Flutter -> future Cloudflare Order Worker -> Python Engine API -> SQLite
Python Engine -> Supabase order / pending-fill / liquidation synchronization
Python Engine -> Supabase account bootstrap and balance/version reconciliation
\`\`\`

- Python Engine alone makes trading calculations and execution decisions.
- Supabase does not receive prices and is not the order execution engine.
- Flutter submits deposits, withdrawals, Admin reviews and balance adjustments directly to Supabase. These operations must complete while Engine is offline.
- Engine does not claim, lease, retry, approve, reject or apply financial events.
- \`financial_events\` remains an internal Supabase audit/idempotency/result ledger, not an Engine queue.
- \`order_events\` stores pending local-first place-order reservations and completed synchronization receipts; it is not a general queue polled by Engine.
- Engine retains account bootstrap and account-version reconciliation so trading uses the latest authoritative balance.
- Cloudflare Order Worker is a future order-only gateway. It must not process deposits or withdrawals.
- One active Engine process uses one durable SQLite database. Multi-Engine, horizontal scaling and distributed multi-host fencing are deferred.

## Implemented and tested

- **Trading calculations:** Decimal-only commission, margin, realized/unrealized PnL, account metrics, bid/ask execution sides, instrument precision and quote freshness validation.
- **Order lifecycle:** Market, limit and stop placement; pending triggers/fills; insufficient-margin rejection; SL/TP evaluation with SL precedence; manual close/cancel; protection modification; pending entry-price/size modification.
- **Market state:** Worker feed-status and per-symbol market-state protocol; seven-symbol handshake; upstream disconnect invalidation; mixed open/closed markets; pending and SL/TP deferral; first-fresh-price execution after reopen.
- **Liquidation:** Account-level liquidation when equity is non-positive. Every open position symbol must have a fresh live quote or a retained quote with explicit closed-market state. A stale/unknown open symbol blocks the entire atomic liquidation; partial liquidation and guessed prices are prohibited. Durable Outbox records per-symbol quote provenance.
- **Durable local state:** SQLite WAL + FULL synchronous mode, immediate transactions, durable account snapshots, active orders, intake queue, synchronization Outbox, idempotency receipts, lease recovery and terminal-order cleanup only after confirmed Supabase acknowledgement.
- **Supabase integration:** Atomic account bootstrap; local-first order-intent reservation; order, pending-fill and liquidation sync; periodic reconciliation of authoritative account balance/version while active positions exist.
- **Financial workflow removal (PR #12):** Engine financial worker and financial receipt orchestration are removed. Supabase directly handles financial requests/reviews/adjustments and retry. The legacy Engine financial RPC definitions remain but API-role execution is revoked.
- **Admin / Deputy:** Active Admin can invoke authorized financial mutation RPCs. Deputy has global management read access but is read-only. Authenticated table DML grants are absent.

## Supabase financial RPC contract

- Users call \`request_deposit_v1\` and \`request_withdrawal_v1\` directly.
- Deposit request creates a pending transaction; Admin approval later credits balance.
- Withdrawal request validates account flatness and registered pending order intents, then debits synchronously in Supabase.
- Active Admin alone can review transactions, adjust balances and retry eligible failed legacy events. Deputy cannot mutate or trade.
- Supabase computes balance/equity/free margin/margin level and updates transaction status/history in one transaction.
- Engine service_role access is limited to bootstrap, order-intent register/reject and order/pending-fill/liquidation synchronization.
- No new Supabase tables are added. Existing financial history and Flutter financial RPCs remain.

See \`docs/SUPABASE_CONTRACT.md\`, \`docs/SUPABASE_APPLIED_STATE.md\` and \`docs/FINANCIAL_WORKFLOW_CUTOVER.md\` for the live contract.

## Current verification

- Main Engine CI run \`47676310913\`: success.
- Main Supabase PostgREST + Admin/Deputy/User JWT RLS integration run \`47676310905\`: success.
- PR #21 Engine CI run \`47675679534\`: 149 tests passed, Ruff passed, Mypy passed.
- Live Worker/Engine mixed-market smoke run \`47675679527\`; controlled local disconnect/reconnect run \`47675679509\`.
- Live Supabase: 33 registered migrations; repository tracks 17 applied migration SQL sources; 16 original historical sources remain missing.
- Live Supabase has 10 application tables, all with RLS enabled; seven instrument rows match Engine static definitions.
- No production schema or data was changed during the latest read-only audit.

## Release gates still open

1. Confirm Flutter consumes synchronous financial RPC responses and does not wait for Engine financial-event processing.
2. Add deterministic recovery for an external financial balance/version change racing an unresolved Engine Outbox event. Current Outbox retries the exact stale payload; the account reconciler skips accounts with unresolved Outbox work.
3. Complete instrument-specific min/max/step/precision and malformed-payload decision tables across all seven instruments.
4. Add a deterministic concurrent race test for pending fill versus SL/TP modification.
5. Run Supabase network chaos, sustained mixed-load/soak, and SQLite backup/restore reconciliation drills.
6. Make Worker disconnect/reconnect repeatable in GitHub Actions by configuring \`PRICE_WORKER_TEST_TOKEN\`; the controlled local test already passed.
7. The Engine market tick queue is currently **unbounded**. \`max_queue_size\` is a warning threshold, not an enforced capacity; implement/test backpressure before production use.
8. Complete security review, operational monitoring and runbook.
9. Recover the 16 missing original migration sources or establish a clearly labelled canonical schema baseline and verify a clean isolated rebuild.
10. Review PR #10 schema snapshot before merging; it is not yet part of main. PR #22 is a separate open read-only audit/documentation PR.

Partial Close, Cloudflare Order Worker, multi-Engine operation and distributed multi-host fencing remain deferred. No new Supabase tables without demonstrated need and explicit approval.
