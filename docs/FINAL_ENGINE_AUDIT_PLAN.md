# Engine V3 completion audit and execution plan

Audit date: 2026-12-05  
Repository: `heydarlouam/trustmoney_engine_v3`, branch `main`  
Supabase project: `trustmoney_tm` (`jjzrgbbobhpjjduegeal`)

This audit distinguishes code implemented and unit-tested from full live-system acceptance. Passing unit tests does not by itself mean production readiness.

## 1. Trading Engine

**Status: Core implemented; final acceptance still open.**

Implemented and covered by tests:
- Market, Limit, and Stop order processing.
- Bid/ask opening and closing sides.
- Decimal commission, margin, realized/unrealized PnL, and account metrics.
- SL/TP evaluation with Stop Loss precedence.
- Pending triggers, fills, insufficient-margin rejection, and reservation release.
- Quote freshness checks and account-level atomic tick processing.
- Account-level liquidation when equity is non-positive and all seven symbols are fresh.

Remaining verification:
- Complete decision-table coverage for every order type × side × trigger direction × SL/TP interaction.
- Instrument-specific precision, min/max/step boundaries and malformed payload cases.
- Final end-to-end acceptance against live quotes and Supabase receipts.

## 2. Order lifecycle

**Status: Core lifecycle implemented; end-to-end acceptance incomplete.**

Implemented:
- Place, execute, modify protection, cancel, manual close, pending fill/rejection.
- Versioned transitions and FIFO Outbox synchronization.
- Supabase order receipts and terminal-order cleanup only after confirmed ACK.
- Tests for pending transitions, multiple transitions in one tick, exact-payload retry, and idempotent ACK.

Remaining:
- The current `close_order` closes the full position only; partial close is not implemented.
- The current `modify_order` intent changes Stop Loss/Take Profit only; changing a pending order's entry price or size is not implemented.
- Full live PostgREST tests for place/modify/cancel/close/fill and history persistence/replay.
- Explicit verification that terminal history remains queryable after local operational cleanup.
- Race matrix for cancel/modify/close versus pending fill and SL/TP.

## 3. Financial Engine — deposits and withdrawals

**Status: Engine processing implemented; live financial HTTP acceptance incomplete.**

Implemented:
- Deposit approval/rejection.
- Withdrawal request/approval/rejection.
- Admin balance adjustment.
- Claim, lease renewal, failure, retry, completion, idempotency receipts, and prepared-completion recovery.
- Withdrawal request rejects any existing Open or Pending order; Engine never closes orders for a withdrawal.
- The authenticated withdrawal RPC durably creates the request and financial event; the Engine worker then applies the debit before admin review. This is queue-driven (normally near-immediate while the Engine is online), not a balance mutation inside the user's request RPC. Admin review is blocked until Engine completion marks the transaction applied. Trading is allowed after the debit.
- Approval is status-only and balance-neutral.
- Rejection requires a flat account at the decision point, refunds exactly once, and preserves orders opened after the decision.
- The function-only migration `20261205115000_withdrawal_review_policy_v2.sql` is applied as live migration 21. It adds no tables or indexes.
- Withdrawal validation errors in the live RPC definitions are English.

Remaining:
- Real PostgREST HTTP integration for the entire deposit/withdrawal lifecycle, using real authenticated user and admin identities.
- Verify request-time Open/Pending rejection, insufficient balance, debit before review, approval while newer orders exist, rejection only while flat, exact-once refund, retry after a rejected attempt, and preservation of orders opened after the admin decision.
- Test duplicate request IDs and duplicate event delivery over HTTP, not only against fakes.

## 4. Durability, crash recovery, idempotency, and races

**Status: Strong local implementation; deployment-level recovery incomplete.**

Implemented and tested:
- SQLite WAL/FULL durability and transactional state changes.
- Durable account snapshots, active orders, intake queue, Outbox, financial receipts.
- Hard process-crash recovery and ambiguous remote-commit replay.
- Per-account mutation locks, serialized SQLite writes, same-host single-instance lock.
- Outbox and financial-event lease recovery, idempotent completion.

Remaining:
- Recovery drills against actual Supabase network interruption and delayed responses.
- Queue-age, dead-letter, retry, lease-expiry, and recovery metrics/alerts.
- Multi-host fencing is not implemented; current single-instance lock is local-filesystem/same-host only.
- Operational restore procedure for SQLite backup and Supabase reconciliation.

## 5. Load and financial correctness

**Status: Deterministic stress test passed; realistic fault-injection suite incomplete.**

Evidence:
- 32 accounts, 96 open orders, eight concurrent account worker threads.
- Account version/snapshot checks, SQLite integrity, and worker drain assertions.
- Latest Engine CI: 124 tests passed, Ruff passed, Mypy passed on 26 source files.

Remaining:
- Supabase latency, disconnect, reconnect, partial outage, and rate-limit fault injection.
- Sustained load with mixed market ticks, order ingress, financial events, and Outbox backlog.
- Repeated crash/restart under concurrent load and post-recovery financial reconciliation.

## 6. Security and final audit

**Status: Partial; not a final sign-off.**

Verified:
- Service-role-only Engine RPC privileges and authenticated user/admin wrappers.
- Private implementation functions remain SECURITY DEFINER with internal authorization checks.
- No Supabase rows were left by the latest smoke run; current disposable data counts are zero for accounts, orders, transactions, and financial events.
- Supabase issue scan returned no warning-or-higher issues after the withdrawal migration.

Remaining:
- The private-schema exposure check is complete: the real PostgREST smoke sent `Accept-Profile: private` and received HTTP 406 / PGRST106 (run 47519219909).
- Full code-level review of authentication boundaries, service credentials, request validation, and all SECURITY DEFINER functions remains open.
- Complete financial PostgREST test suite and live-price proof.
- Final runbook, deployment rollback, backup/restore, monitoring, and alerting review.

## 7. Seven-symbol live price proof

**Status: Pending sustained live evidence.**

- Engine requires fresh quotes for all seven symbols: XAUUSD, XAGUSD, BTCUSD, ETHUSD, UKOIL, USOIL, and US30.
- The strict 180-second live run on Saturday 2026-12-05 connected and completed the Worker handshake. Worker health reported seven cached symbols, but the Engine received only BTCUSD (1,006 ticks) and ETHUSD (316 ticks); XAUUSD, XAGUSD, UKOIL, USOIL, and US30 had no live ticks. All-symbol freshness was never achieved, so the gate correctly failed.
- BiQuote documentation states that forex/CFD markets close from Friday night to Sunday night and that a closed-market REST response contains the last known quote rather than a live tick. Because this run was on Saturday, the missing non-crypto symbols are consistent with a closed market session; this is not yet evidence of a Worker subscription defect.
- The smoke script now preflights each symbol's upstream `marketState`, `stale`, and `quoteAgeSeconds`, then observes for 180 seconds, requires all seven symbols fresh simultaneously for at least 30 continuous seconds, and requires the WebSocket to remain connected and handshaken at the final checkpoint.
- Live verification is now scheduled for weekdays at 14:30 UTC and remains available by manual workflow dispatch. The gate remains pending until a weekday run passes.

## 8. Supabase migration source recovery

**Status: Incomplete; exact original source recovery required.**

- Live Supabase has 21 registered migrations.
- The repository contains five applied SQL migration files.
- Therefore, 16 original applied migration SQL files are missing from the repository.
- The missing names are recorded in `docs/SUPABASE_APPLIED_STATE.md`.
- Current GitHub branches and the accessible V2 Engine repository do not contain the missing SQL files. Prior conversation/library search did not surface exact original SQL contents.
- Do not fabricate historical migrations or label reconstructed SQL as original source.

Recovery plan:
1. Search the original development Mac checkout, shell backups, Time Machine, archived project ZIPs, and any original Supabase migration folder.
2. Search prior CI artifacts and repository commits for the exact SQL blobs and compare file hashes against the live migration versions.
3. Recover each file verbatim and verify its version/name against `supabase_migrations.schema_migrations`.
4. If exact source cannot be recovered, produce a separately labelled canonical schema baseline from the live database (tables, constraints, indexes, policies, triggers, functions, grants, and extensions). Do not pretend that this baseline restores the original migration history.
5. Rehearse a clean project rebuild from the recovered source/baseline before declaring reproducible deployment complete.

## Execution order

1. Finish the seven-symbol live price smoke and fix any feed/worker issue it reveals.
2. Build and run the real PostgREST financial lifecycle suite for deposits, withdrawals, adjustments, retry, and idempotency.
3. Complete the order lifecycle live HTTP/race matrix and terminal-history verification.
4. Recover the 16 original migration files; if unavailable, prepare a clearly labelled canonical schema-baseline strategy.
5. Complete the remaining code-level security review; the Data API private-schema exposure check is already verified.
6. Run outage/latency/crash recovery drills and mixed-load stress tests.
7. Run the full acceptance suite and issue a final Engine readiness report.

Cloudflare Order Worker implementation remains deferred until all Engine release gates are closed and separately approved. No new Supabase tables are planned.
