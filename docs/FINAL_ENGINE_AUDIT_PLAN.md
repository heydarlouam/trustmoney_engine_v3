# TrustMoney Engine V3 — historical completion/release audit (superseded)

> **Historical snapshot — not the current release checklist.** This document
> preserves an earlier audit assembled on 2026-12-07 around the
> `fix/order-idempotency-replay` review branch and its then-open stacked PRs.
> Its branch names, PR states, CI runs, migration counts, and remaining-gate
> descriptions are historical and must not be used to determine current status.
> The authoritative current status, branch, acceptance evidence, and next
> actions are maintained in the root
> [`PRODUCTION_MASTER_CHECKLIST.md`](../PRODUCTION_MASTER_CHECKLIST.md). The chronological
> implementation record is in [`IMPLEMENTATION_STATUS.md`](IMPLEMENTATION_STATUS.md).

Audit snapshot date: 2026-12-07  
Repository: `heydarlouam/trustmoney_engine_v3`  
Historical review branch: `fix/order-idempotency-replay`  
Supabase project reference: `jjzrgbbobhpjjduegeal`

## 1. Completed and verified

### Financial ownership — current contract reference

This archived audit originally mixed the pre-cutover Engine financial queue
model with the later Supabase-owned execution model. The current contract is
maintained in [`SUPABASE_CONTRACT.md`](SUPABASE_CONTRACT.md), not in the
historical notes below this heading.

Current ownership is synchronous and Supabase-owned: authenticated financial
RPCs create/reuse `financial_events` audit/idempotency/result records and
apply the financial operation within the same Supabase transaction. The Engine
does not poll, claim, lease, retry, or consume `financial_events`. The legacy
Engine-facing financial claim/complete/fail/renew/apply RPCs have their API-role
EXECUTE grants revoked. The private Supabase helper performs the internal
application; no financial worker or Engine-side financial receipt flow exists.

The cutover and local-first order-intent registration were introduced by
`20261206112321_supabase_direct_financial_and_order_intents`, followed by
`20261206112802_fix_order_intent_client_request_type`. The read-only audit
script is `scripts/engine_financial_removal_audit.sql`. Refer to the current
Supabase contract for the complete lifecycle and invariants.

### Order lifecycle HTTP coverage

Real PostgREST HTTP integration verifies:
- Market and pending placement.
- Pending fill and idempotent replay.
- Pending entry-price/size modification and margin recalculation.
- Open-order SL/TP modification.
- Stale order-version protection update is rejected without mutation.
- Manual close and exact replay.
- Pending cancellation and exact replay.
- Account-wide liquidation and exact replay.
- Durable query of closed/cancelled order history.

### Market-state behavior in Engine

- Per-symbol open/closed/unknown state.
- Last valid quote retained for closed markets but not used for normal execution.
- Pending triggers and SL/TP deferred while closed.
- Open symbols continue independently.
- New pending placement is rejected while closed. A request accepted while open
  but reaching Intake after close is deferred without consuming an attempt until reopen.
- Market orders and manual close are rejected for closed/unknown markets.
- Account liquidation can use last-known closed-market prices; Outbox records
  price provenance and timestamps.

### Supabase ↔ GitHub snapshot setup

- CLI project config, seven-symbol static instrument seed, live migration history,
  installed extension inventory, and generated public database types committed.
- Scheduled/manual schema-only export workflow committed to `main`.
- The first complete DDL snapshot still requires the repository secret
  `SUPABASE_DB_URL`; see `docs/SUPABASE_GITHUB_SYNC.md`.

## 2. Verification evidence

- Engine CI run `47570828507`: 138 tests passed; Ruff and Mypy passed.
- PostgREST HTTP integration run `47570828448`: order and financial lifecycle,
  invalid payload guards, replay, and cleanup passed.
- Live Supabase: 28 registered migrations.
- Repository: 12 applied SQL migration files; 16 original historical SQL sources
  remain missing.
- Post-test row counts: profiles 0, trading_accounts 0, orders 0, transactions 0,
  financial_events 0, order_events 0, liquidation_events 0, balance_history 0,
  wallets 0; instruments remains 7.
- Latest Supabase warning-threshold scan reports one warning: Auth leaked-password protection is disabled (`auth_leaked_password_protection`). No Auth configuration was changed.
- Private schema Data API exposure previously returned HTTP 406 / PGRST106.
- No new Supabase tables or columns were added.

These results prove the current automated acceptance paths, not production
readiness or live-money suitability.

## 3. Remaining release gates

### A. Price Worker market-state contract — blocked by repository write access

1. Update `heydarlouam/trustmoney-price-feed` to poll the BiQuote per-symbol
   market-state endpoint and retain the last valid quote while closed.
2. Send per-symbol `market_state` events and include the seven-symbol state map
   in the downstream handshake.
3. Include `marketState: "open"` on live ticks; never broadcast a closed-market
   REST last-known quote as a new tick.
4. Typecheck and test open → closed → open transitions.
5. Deploy Worker, then Engine, and verify pending/SLTP gap execution at the first
   tradable bid/ask and liquidation provenance end-to-end.

The GitHub integration currently returns 403 when creating a branch in the
Price Worker repository. Grant write access to the repository integration before
attempting code changes.

### B. Financial balance ownership — implemented

The replacement RPC and HTTP acceptance are complete. Keep the legacy
`engine_complete_financial_event_v1` until every deployed Engine instance uses
the new adapter and the new path completes an operational soak. Remove the old
RPC only in a separate reviewed migration.

### C. Remaining order acceptance

- Instrument-specific boundary/precision and malformed-payload decision tables.
- A true concurrent race between pending fill and SL/TP modification. Stale
  order-version rejection is already covered.
- Partial Close is explicitly deferred.

### D. Network and operational resilience

- Account-version conflict recovery is implemented on the unmerged branch
  `fix/outbox-account-version-recovery`. It handles only explicit PostgreSQL
  version-conflict responses, bootstraps the authoritative remote account,
  validates/replays the unresolved FIFO order transitions, and atomically
  rebases SQLite snapshots and Outbox payload versions.
- Recovery fails closed on order/margin/version mismatches, malformed state,
  non-liquidation negative balances, and external balance changes racing a
  queued liquidation. It does not change order request IDs or Supabase schema.
- Final reviewed recovery comparator checks every persisted `Order` dataclass field, including realized PnL, exit price, terminal reasons, and fill/close timestamps. Seven regression cases prove mismatches fail closed.
- Latest Engine CI on head `1f7a96b294b02e13fd7d3b7a56428c42e806d211` passed **165 tests**, Ruff, and Mypy (run `47735987788`).
- Dedicated GitHub Actions live integration run `47703335738` passed against
  `trustmoney_tm`. It used the real PostgREST HTTP API, production
  `SupabaseEngineClient`, production `OutboxDispatcher`, and a real temporary
  SQLite database. The Action induced a remote account-version conflict after
  local order commit, verified fresh HTTP bootstrap and atomic SQLite/payload
  rebase, retried the unchanged request ID, synchronized exactly one order,
  and verified final Supabase version 3 and balance 10099.60.
- The disposable Auth user and all scoped fixture rows were deleted and
  verified. No pre-existing user/account/order data, schema, migration, Worker,
  or deployment was changed.
- The live Action covers the end-to-end single market-placement conflict path.
  Multi-event FIFO replay and fail-closed edge cases remain covered by automated
  unit tests; they were not all replayed against the live project.
- PR #24 remains draft, unmerged, and undeployed. No schema, Worker, or
  pre-existing Supabase production data was changed.

- Account snapshot reconciliation is hardened on the unmerged branch
  fix/account-snapshot-reconciliation: active-order accounts reconcile every
  2 seconds; flat/idle snapshots reconcile every 30 seconds.
- The per-account lock is acquired before the remote bootstrap request, and
  accounts with unresolved Intake or Outbox work are skipped. Active local
  orders and local floating PnL are preserved; remote active orders missing
  from local operational state are atomically hydrated.
- Bootstrap validation checks account identity/version, account formulas, and
  used/pending margin against active-order margins. Unsafe or malformed state
  fails closed. Decimal account metrics use ROUND_HALF_UP.
- Engine CI run 47704771555 on commit
  3c6e26146f59017d28ac6b571ff779a8219d9835 passed 164 tests, Ruff, and Mypy.
  This phase did not run a live mutating Supabase test; the bootstrap function
  contract was inspected read-only and tests used real SQLite with a fake
  bootstrap client.
- No Supabase schema/data, SQLite schema, Cloudflare Worker, or deployment was
  changed. Draft PR #25 is stacked on Draft PR #24; both remain unmerged.

- Order request idempotency replay is hardened on the unmerged branch
  fix/order-idempotency-replay. Existing request receipts are replayed before
  current market/worker checks; duplicate place-order requests call the
  Supabase intent RPC only when local registration is still unconfirmed.
- A previously rejected/failed local intent is not resurrected by an ordinary
  client replay. Ambiguous registration timeouts remain retryable with the
  same request ID. A per-request-ID async lock now serializes receipt creation and Supabase reservation for concurrent identical deliveries without blocking distinct IDs. Ambiguous registration failure remains retryable; different payload reuse remains a 409 conflict.
- Engine CI push run 47732599507 and PR run 47732608313 on integrated code commit
  020f977a9f13b483359679fdb5bc269cdb76c80e passed 168 tests, Ruff, and Mypy.
  The tests also prove a completed Intake request replay cannot reapply its
  account/order transition or create a second Outbox event.
- Existing live PostgREST run 47644175627 covers exact order-intent and order
  sync RPC replay. No new live Supabase mutation test was run in this phase.
- No Supabase schema/data, SQLite schema, Cloudflare Worker, or deployment
  changed. Draft PR #26 is stacked on #25 and #24; all remain unmerged.

- Supabase disconnect, latency, timeout, rate limit, and reconnect fault injection.
- Price Worker disconnect/reconnect, stale quote, and market-state loss.
- Hard-kill/restart under concurrent order and financial activity.
- Sustained mixed load with order ingress, market ticks, financial events, and
  Outbox backlog.
- Multi-host fencing is not implemented; current process lock is same-host local
  filesystem only.
- SQLite backup/restore drills and post-restore cross-system reconciliation (separate from the periodic account snapshot reconciler now covered by PR #25).
- Queue age, retry, dead-letter, lease expiry, and recovery monitoring/runbook.
- Test claim/lease-renewal RPCs in a safe isolated environment. The live smoke
  intentionally does not claim the global queue because it could lease real-user
  events.

### E. Security and migration reproducibility

- Full code-level review of authentication boundaries, service credentials,
  authorization checks, and all SECURITY DEFINER functions.
- Recover 16 missing original SQL migration sources verbatim from original
  checkout, backups, Time Machine, archives, or authoritative CI artifacts.
- If exact recovery is impossible, generate a clearly labelled canonical
  baseline from the live schema dump and prove a clean rebuild on an isolated
  database. Do not invent historical SQL or reset live migration history.
- Re-run security/performance/health advisors after any further schema changes.

### F. Seven-symbol live price proof

The previous Saturday 180-second run connected and handshook, but received live
ticks only for BTCUSD and ETHUSD. All-seven readiness correctly failed. This is
consistent with closed weekend CFD/forex markets and does not prove a Worker
subscription defect. A weekday run must observe all seven symbols fresh
simultaneously for 30 continuous seconds.

## 4. Execution order from here

1. Add GitHub secret `SUPABASE_DB_URL` and run the first full schema-only export;
   review the generated snapshot PR. Daily drift sync then runs at 03:17 UTC.
2. Grant write access to the Price Worker repository integration and implement
   the market-state protocol end-to-end.
3. Complete remaining order boundary/malformed-payload tests and true fill/SLTP
   concurrency race coverage.
4. Run network chaos, crash recovery, sustained mixed load, and restore drills.
5. Recover the 16 missing migration sources or establish and verify a canonical
   baseline on an isolated database.
6. Complete the code-level security review and operational runbook.
7. Run weekday seven-symbol live proof and the complete acceptance suite.
8. Only after all gates pass, approve Engine deployment and separately plan the
   Cloudflare Order Worker.

Partial Close, Cloudflare Order Worker, and any new Supabase tables remain
deferred unless explicitly approved.


### Closed-market margin and liquidation — implemented on review branch

- Closed-market open positions retain used margin; pending orders retain pending
  margin; last-valid marks remain in floating PnL/equity; other open symbols
  continue processing.
- Ordinary cancel/close/modify requests are rejected while closed and safely
  deferred without consuming retry attempts if the market closes after request
  acceptance but before local processing.
- Account-wide liquidation is the explicit exception: it closes every open
  position using live quotes for open markets and retained last-valid Bid/Ask
  for closed markets, cancels pending orders, and records price provenance.
- SQLite-backed tests cover closed-market reservations and mixed open/closed
  account liquidation. Final branch head 1adbcb7029843cd58f4d91bc96e6606eb7f8a3c7
  passed Engine CI push run 47712260204 and PR run 47712254289: 170 tests,
  Ruff, and Mypy (26 source files). One Starlette/httpx deprecation warning
  remains. No production, Supabase, or Worker changes were made.


## Phase closure and next phase — 2026-12-07

- Closed-market margin and liquidation phase: **CLOSED — user approved**.
  Final verification: 170 tests, Ruff, Mypy (26 source files), Push CI
  `47712364401`, and PR CI `47712368697`, all successful. The sole warning
  is a non-blocking Starlette/httpx TestClient deprecation notice.
- PR #28 remains Draft/open/unmerged in the stacked chain; this phase closure
  does not authorize merge or deployment.
- Tick Queue Backpressure: **Engine-local implementation completed and
  documented** in [`TICK_QUEUE_BACKPRESSURE.md`](TICK_QUEUE_BACKPRESSURE.md).
  The current implementation uses a durable SQLite per-symbol journal and
  sequential consumers. Worker-originated event identity/sequence/epoch,
  durable retention, ACK, replay/high-watermark handoff, and retention-gap
  recovery remain separate integration gates; local journaling alone does not
  prove end-to-end no-loss delivery.


### Feed interruption continuity — Engine Tick phase hardening

- A feed disconnect/unknown state on a symbol with prior local Tick history or an active/pending order now durably sets `RECOVERY_REQUIRED`.
- A socket reconnect, open-state refresh, or latest quote cannot clear this marker. Only verified upstream continuity/replay may invoke the explicit recovery handoff.
- `FEED_UNAVAILABLE` is limited to a first-use symbol with no local Tick history and no active order; the first durable live Tick may establish that initial baseline.
- Healthy symbols remain independent. This is a fail-closed Engine guard until the Price Worker durable ACK/Replay protocol is delivered.
