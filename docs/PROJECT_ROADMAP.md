# TrustMoney Engine V3 — Project Goals & Live Progress

Last reviewed: 2026-12-07  
Repository: `heydarlouam/trustmoney_engine_v3`  
Active review branch: `fix/tick-queue-backpressure-engine` (Draft PR #29; based on Draft PR #28)  
Operating target: **Single Engine instance**

This document is the current project dashboard. Update the status and evidence here whenever a meaningful implementation phase is completed. Historical implementation details remain in `docs/IMPLEMENTATION_STATUS.md` and the focused design documents.

## 1. Product goal

Build a reliable Python engine for TrustMoney demo trading. The Engine is responsible for market-driven trading behavior and durable order state, while Supabase remains the system of record for users, accounts, instruments, financial transactions, and synchronized order history.

The immediate goal is to finish and verify one Engine instance before considering horizontal scaling or additional gateways.

## 2. Scope decisions

| Area | Current decision |
|---|---|
| Engine deployment | One active Engine process using one durable SQLite database |
| Multi-Engine / horizontal scaling | Deferred; do not design or implement now |
| Multi-host distributed fencing | Deferred with multi-host deployment |
| Trading calculations and order lifecycle | Owned by Python Engine |
| Market prices | BiQuote → Cloudflare Price Worker / Durable Object → Engine; never stored in Supabase as a price feed |
| Order persistence and history | Engine calculates; durable results synchronize to Supabase |
| Deposits and withdrawals | Flutter ↔ Supabase directly; remove their processing workflow from Engine |
| Admin financial balance changes | Supabase-owned; not an Engine responsibility |
| Account balance used by trading | Engine reads/reconciles the authoritative Supabase account snapshot; it must not calculate deposit/withdrawal deltas |
| Cloudflare Order Worker | Deferred until the Single Engine acceptance gates are complete |
| Partial Close | Deferred; not part of the current delivery scope |
| Market open/closed protocol | Worker feed-status safety patch merged; Engine market-state behavior implemented; durable Tick queue is under review in Draft PR #29; Worker ACK/Replay remains open |

**Important boundary:** removing deposit/withdrawal processing from Engine must not remove the Engine's ability to obtain a current authoritative account snapshot. Before this change is complete, the account-version and balance-reconciliation path must be explicitly tested so a Flutter/Supabase deposit or withdrawal cannot leave an active Engine account using a stale balance.

## 3. Current verified baseline

The following values are the latest recorded evidence on mainline at the time of this review. They are baseline evidence, not a claim that the product is production-ready.

| Metric | Latest verified value |
|---|---:|
| Engine automated tests | 138 passed |
| Ruff | Passed |
| Mypy | Passed |
| Real PostgREST integration | Passed for the covered order and financial lifecycle cases |
| Configured instruments | 7 |
| Registered Supabase migrations | 33 |
| Applied migration source files present in this repository | 17 |
| Original historical migration sources still missing | 16 |
| Disposable test rows after cleanup | 0 |
| New Supabase tables/columns in the completed verification work | 0 |

Evidence:
- Engine CI: run `47570828507` — 138 tests, Ruff, and Mypy passed.
- Supabase PostgREST HTTP integration: run `47571238085` — covered order and financial lifecycle, retries, idempotency, invalid payload guards, history query, and cleanup.
- Live Supabase inventory and migration-source gap: `docs/SUPABASE_APPLIED_STATE.md`.
- Detailed implementation/release status: `docs/IMPLEMENTATION_STATUS.md`.

## 4. Capability status

| Capability | Status | Notes |
|---|---|---|
| Decimal trading calculations | Implemented and tested | PnL, commission, margin, equity, free margin, margin level |
| Market and pending orders | Implemented and tested | Market, limit, stop, fill, insufficient-margin rejection |
| Order modification | Implemented and tested | Pending entry price/size and open-order SL/TP |
| Manual close and cancel | Implemented and tested | Durable request intake and Supabase sync |
| Order history synchronization | Implemented and tested | Terminal history retained in Supabase |
| Account-level liquidation | Implemented and tested | Account-level operation and idempotent Supabase receipt |
| SQLite durability and crash recovery | Implemented and tested | WAL, durable intake/Outbox, lease recovery, single-process lock |
| Market open/closed handling in Engine | Implemented and unit-tested | Per-symbol durable valuation marks; stale/unknown symbols are valuation-only; fresh symbols continue; account liquidation remains atomic |
| Tick queue durability/backpressure | Implemented on Draft PR #29; CI verified | SQLite per-symbol journal, independent consumers, local cursors, restart recovery; no arbitrary backlog threshold; Worker ACK/Replay still pending |
| Price Worker market-state protocol | Feed-status patch merged to Worker main; live protocol smoke passed | Disconnect/reconnect acceptance is gated by missing `PRICE_WORKER_TEST_TOKEN` secret |
| Deposit/withdrawal processing in Engine | **Removed and merged via PR #12** | Supabase migrations applied; PostgREST and legacy RPC revocation verified. Flutter response-contract confirmation and Engine deployment remain |
| Flutter/Supabase financial flow | Supabase-owned | Must remain independent of Engine availability |
| Partial Close | Deferred | Future feature; not a current release blocker |
| Multi-Engine / multi-host operation | Deferred | Current single-host process lock is intentional for this phase |
| Cloudflare Order Worker | Deferred | Start only after Single Engine release gates close |

## 5. Immediate work plan — Single Engine

### Phase A — Remove financial workflow from Engine

**Completed in main via PR #12.** The Engine financial worker and receipt orchestration are removed; synchronous financial RPCs and privilege revocation are applied and tested. Flutter consumer confirmation and Engine deployment cutover remain.

1. Remove the Engine financial-event polling/claim/lease/renew/fail/apply worker and its startup/shutdown lifecycle.
2. Remove financial-event receipts and financial-specific blockers from Engine SQLite and order intake.
3. Keep Supabase as the sole authority for deposit, withdrawal debit/refund, approval/rejection, and Admin balance adjustment.
4. Move withdrawal request debit, Admin review, balance adjustment, and failed-event retry into synchronous Supabase RPC transactions.
5. Revoke `service_role` execution of the legacy Engine financial claim/complete/fail/renew/apply RPCs. Keep their definitions for controlled rollback/history; they are not an Engine API after cutover.
6. Reuse the existing `order_events` table to reserve local-first `place_order` intents. Serialize intent registration, withdrawal requests, and withdrawal rejection with the account row lock.
7. Keep account bootstrap and periodic balance/version reconciliation. Preserve local active orders and live floating PnL; fail closed on account/order identity or terms mismatches.
8. Keep Supabase financial tables, transaction history, and Flutter financial RPCs. No new Supabase tables are added.
9. Verify direct Supabase RPCs, role restrictions, idempotency, exact-once balance history, order-intent/withdrawal races, and cleanup with real PostgREST integration tests.

**Verified evidence:** PR #12 is merged. Migrations `20261206112321_supabase_direct_financial_and_order_intents` and `20261206112802_fix_order_intent_client_request_type` are applied to live Supabase. `scripts/engine_financial_removal_audit.sql` returned `PASS` post-apply. Real PostgREST integration run `47644175627` passed bootstrap, order/pending-fill/liquidation sync, direct financial flows, role enforcement, idempotency, exact-once balance changes, and cleanup. Runtime deployment and Flutter response-contract confirmation remain.

**Completion criteria:** no financial-event worker or financial queue dependency is started by Engine; legacy financial RPCs are not executable by `service_role`; Flutter/Supabase can complete financial operations while Engine is offline; order placement and withdrawal/rejection races are serialized; and Engine reconciles authoritative balance/version changes without replacing local active orders or live PnL. Engine CI, post-apply audit, and real PostgREST integration are green. Remaining gates are Flutter response-contract confirmation, PR review/merge, and Engine deployment cutover.

### Phase B — Complete Single Engine trading acceptance

1. Integrate and verify Worker feed-status events and per-symbol market states.
2. Verify seven-symbol state handling, stale/missing quotes, closed-market behavior, and reopen gap execution.
3. Complete instrument-specific boundary/precision and malformed-payload decision tables.
4. Add a deterministic race test for pending fill versus SL/TP modification.
5. Run network failure, restart recovery, sustained mixed-load, and SQLite restore/reconciliation tests.
6. Complete security review and operational runbook.



**Phase B progress — 2026-12-06:** Worker PR #2 and PR #3 are merged to Worker main. Current Worker main commit is `094df6f871ba5f8cb3149b3dbb171cdc0cb75e1a`; it broadcasts upstream feed transitions, invalidates market state on upstream loss, refreshes authoritative market state immediately after subscription, and accepts SignalR ticks only for symbols BiQuote REST reports open. Engine PR #21 remains open. It adds durable per-symbol valuation marks in SQLite, valuation-only handling for stale/unknown symbols, independent processing of fresh symbols, atomic liquidation gating, feed-status invalidation, mixed-market readiness, and exact first-live-price execution tests. Engine CI run `47675679534` passed 149 tests, Ruff, and Mypy. Supabase PostgREST bootstrap/order/pending-fill/liquidation/financial integration run `47675684507` passed. Live production Worker + Engine smoke run `47675679527` passed with 120 BTCUSD and 48 ETHUSD ticks over 60 seconds, five closed symbols, no Worker/Engine/BiQuote state mismatches, and 58.6 seconds of readiness. Local Worker + Engine disconnect/reconnect run `47675679509` passed: all seven symbols became unknown on disconnect, no market-state events were emitted while unhealthy, reconnect restored all seven states, and only open symbols received new ticks. No Supabase schema changes were made in this phase.

### Explicitly out of scope for this phase

- Multiple active Engine instances or horizontal scaling.
- Distributed multi-host fencing.
- Partial Close.
- Cloudflare Order Worker.
- Removal of Supabase financial tables or financial RPCs.
- Any live Supabase data reset or migration-history rewrite.

## 6. Trading invariants to preserve

- Decimal-only financial calculations; do not route trading values through binary floating point.
- Leverage is taken from the account snapshot (default configured leverage: 300).
- `equity = balance + floating_pnl`.
- `free_margin = equity - used_margin - pending_margin`.
- `margin_level = equity / used_margin * 100`, or NULL when used margin is zero.
- Market buy executes at ask; market sell at bid. Closing a buy uses bid; closing a sell uses ask.
- Stop Loss is evaluated before Take Profit.
- Closed/unknown markets do not accept normal market execution or manual close; pending triggers and SL/TP are deferred until the market reopens.
- If the market reopens beyond an SL/TP target, execute at the first tradable market price, not the historical target price.
- Account liquidation is account-wide and idempotent; closed-market positions use the explicitly recorded last-known quote provenance according to the agreed liquidation rule.
- Terminal order history remains durable in Supabase; local operational rows are cleaned only after confirmed synchronization.

## 7. Progress update rules

For each completed phase, update this file with:
- what changed and what intentionally did not change;
- exact commit/PR and mainline SHA;
- exact test counts and CI run links/IDs;
- Supabase integration evidence and cleanup result, if applicable;
- remaining blockers and the next concrete phase.

Never mark a task complete based only on code presence. Require passing tests and verified integration evidence appropriate to the task.


### Phase B progress — Tick Queue Backpressure (Engine side, 2026-12-07)

**Engine implementation complete; CI verified; awaiting phase sign-off.** Draft PR #29 (`fix/tick-queue-backpressure-engine`) replaces the in-memory full-snapshot queue with a durable SQLite per-symbol journal and seven independent sequential consumers. Each event stores the exact Decimal quote and arrival-time market state; local per-symbol ingested/processed cursors enforce contiguous processing. Pending events survive restart, failed events retry without cursor advancement, healthy symbol lanes continue independently, same-symbol Intake waits for prior events to drain, and account-wide liquidation uses the coherent quote-cut coordinator. Normal backlog is observable, not an arbitrary capacity stop.

Detailed schema, state machine, ordering, retry/crash semantics, operator guidance, test coverage, and release gates: [`TICK_QUEUE_BACKPRESSURE.md`](TICK_QUEUE_BACKPRESSURE.md).

Final implementation head `b1fefa117e5ad2a7ccc8e05fa30b257ddc8ebfc0`: PR CI run [47730611352](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47730611352) passed **197 tests**, Ruff, and Mypy (26 source files). One non-blocking Starlette/httpx TestClient deprecation warning remains.

PR #29 remains Draft/open/unmerged/undeployed. This provides Engine-local durability only, not end-to-end Worker delivery. The next separate phase is the Price Worker source event identity/sequence/epoch, durable retention, contiguous ACK, replay/live handoff, and retention-gap recovery. No Supabase, Worker, Production, or multi-Engine changes were made. Sustained capacity testing remains deferred until near Production.


### Engine stack update — 2026-12-07

PR #26 now includes the same-ID concurrency protection from the overlapping PR #27. Per-request locks serialize receipt creation and Supabase reservation only for the same idempotency key; distinct request IDs remain independent. Integrated CI on `020f977a9f13b483359679fdb5bc269cdb76c80e`: 168 tests, Ruff, and Mypy passed (push `47732599507`, PR `47732608313`).

### Feed interruption safety update — 2026-12-07

Engine PR #29 now fails closed after an upstream disconnect/unknown state when the affected symbol has prior local Tick history or active/pending orders. That symbol enters durable `RECOVERY_REQUIRED`; a reconnect, open-state update, or latest quote cannot resume it. A first-use symbol with no prior operational state remains `FEED_UNAVAILABLE` until a first durable Tick. The future Price Worker ACK/Replay phase must provide the continuity proof that clears recovery.


### Closed-market order intake clarification — 2026-12-07

All new order types (Market, Limit, Stop) are rejected at API ingress when the symbol is confirmed closed or its market state is unknown. A request accepted while open but reaching Intake after closure remains queued and is deferred without consuming an attempt until the market reopens. Existing pending orders retain their pending-margin reservation. Regression tests cover closed-market pending-order rejection and accepted-before-close deferral/reopen.
