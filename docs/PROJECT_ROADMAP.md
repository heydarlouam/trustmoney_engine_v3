# TrustMoney Engine V3 — Project Goals & Live Progress

Last reviewed: 2026-12-06  
Repository: `heydarlouam/trustmoney_engine_v3`  
Mainline: `main` (unchanged by this work)  
Active work branch: `work/market-state-worker-compat`  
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
| Market open/closed protocol | Engine-side behavior exists; Worker contract is awaiting the user's implementation/review |

**Important boundary:** removing deposit/withdrawal processing from Engine must not remove the Engine's ability to obtain a current authoritative account snapshot. Before this change is complete, the account-version and balance-reconciliation path must be explicitly tested so a Flutter/Supabase deposit or withdrawal cannot leave an active Engine account using a stale balance.

## 3. Current verified baseline

The following values are the latest recorded evidence on mainline at the time of this review. They are baseline evidence, not a claim that the product is production-ready.

| Metric | Latest verified value |
|---|---:|
| Engine automated tests on mainline baseline | 138 passed |
| Mainline Ruff | Passed |
| Mainline Mypy | Passed |
| Real PostgREST integration | Passed for the covered order and financial lifecycle cases |
| Configured instruments | 7 |
| Registered Supabase migrations | 28 |
| Applied migration source files present in this repository | 12 |
| Original historical migration sources still missing | 16 |
| Disposable test rows after cleanup | 0 |
| New Supabase tables/columns in the completed verification work | 0 |

Evidence:
- Mainline Engine CI: run `47570828507` — 138 tests, Ruff, and Mypy passed.
- Current market-session work branch: run `47625100773` — 158 tests passed, Ruff passed, and Mypy passed at commit `405d4f37d3f20fc6d603aa01544d5e32c16b06d8`.
- Live Worker WebSocket smoke: run `47625100773` — passed against the deployed Worker for 190.1 seconds. Worker reported BTCUSD/ETHUSD open and XAUUSD/XAGUSD/UKOIL/USOIL/US30 closed; Engine finished with the same 2-open/5-closed state, no state mismatches, no missing live ticks, 276 BTCUSD ticks, 116 ETHUSD ticks, and 189.1 seconds continuous readiness.
- Final squashed-branch CI: run `47625304655` — 158 tests, Ruff, and Mypy passed; its repeat live smoke is still running.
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
| Market open/closed handling in Engine | Implemented on work branch; not merged | Current Worker handshake, timestamp-based state events, stale cache/sweep handling, per-symbol readiness, pending deferral, and reopen gap execution have deterministic coverage |
| Price Worker market-state protocol | Source reviewed; one outage-safety change pending | Current Worker does not broadcast upstream feed disconnects to existing clients; it can misclassify feed outage as market closed after the silence threshold. Engine accepts feed_status events; required Worker patch is documented in `docs/WORKER_FEED_STATUS_PATCH.md`, but Worker has not been changed or deployed |
| Deposit/withdrawal processing in Engine | **Removal requested; not yet removed** | Current code still contains a financial-event worker and related queue/receipt integration |
| Flutter/Supabase financial flow | Supabase-owned | Must remain independent of Engine availability |
| Partial Close | Deferred | Future feature; not a current release blocker |
| Multi-Engine / multi-host operation | Deferred | Current single-host process lock is intentional for this phase |
| Cloudflare Order Worker | Deferred | Start only after Single Engine release gates close |

## 5. Immediate work plan — Single Engine

### Phase A — Remove financial workflow from Engine

1. Remove the Engine financial-event polling/claim/lease/renew/fail/apply worker.
2. Remove financial-event orchestration from Engine startup and shutdown.
3. Remove withdrawal-specific local-first checks and financial-event blockers from order intake, where they are only needed by the removed Engine workflow.
4. Remove Engine-only financial receipt/queue persistence and obsolete adapter methods after confirming no non-financial behavior depends on them.
5. Keep Supabase as the sole authority for deposit, withdrawal, refund, approval/rejection, and administrative balance changes.
6. Keep the minimum account bootstrap/reconciliation path needed for trading. Ensure account-version conflicts and external balance changes are reconciled safely, including while local orders are active.
7. Update tests and docs; run the full suite, lint, type checks, and relevant real PostgREST integration tests.
8. Do not delete Supabase financial tables, RPCs, transaction history, or Flutter flows as part of this Engine cleanup.

**Completion criteria:** no financial-event worker is started by Engine; no Engine path claims or applies deposit/withdrawal events; Flutter/Supabase can complete financial operations while Engine is offline; and Engine cannot continue trading from a stale account balance after a financial account-version change.

### Phase B — Complete Single Engine trading acceptance

1. Engine compatibility with the deployed Worker message shapes is implemented on the work branch; review and merge only after the remaining Worker outage-safety event is deployed.
2. Add Worker feed_status broadcasts and suppress closed-state inference while the upstream SignalR feed is disconnected. The GitHub integration currently returns HTTP 403 for Worker-repository writes; access is required to apply this final Worker change.
3. Verify seven-symbol open/closed/unknown handling, cached quote provenance, per-symbol readiness, closed-market order behavior, and reopen gap execution.
4. Complete instrument-specific boundary/precision and malformed-payload decision tables.
5. Add a deterministic race test for pending fill versus SL/TP modification.
6. Run network failure, restart recovery, sustained mixed-load, and SQLite restore/reconciliation tests.
7. Complete security review and operational runbook.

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
- Closed/unknown markets do not accept normal market execution or manual close; pending triggers and SL/TP are deferred until the market reopens. Pending-only symbols without a usable quote must not block processing of the account's other open positions; an open position without a usable quote blocks that account atomically.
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
