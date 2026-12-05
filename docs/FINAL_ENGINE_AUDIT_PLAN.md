# Engine V3 completion audit and execution plan

Audit date: 2026-12-05  
Repository: `heydarlouam/trustmoney_engine_v3`  
Working branch: `work/supabase-schema-sync` (PR #4 open; not merged to `main`)  
Supabase project: `trustmoney_tm` (`jjzrgbbobhpjjduegeal`)

This document is the current release checklist. It separates completed work,
branch-only work, live integration evidence, and remaining deployment gates.

## 1. Completed in this execution pass

### Financial HTTP acceptance

- Added a real PostgREST HTTP integration suite using disposable authenticated
  user and admin identities.
- Verified deposit request, duplicate request idempotency, approval, rejection,
  withdrawal request/debit, approval, rejection, exact-once refund, admin balance
  adjustment, exhausted-event failure, admin retry, and completion replay.
- The first real run exposed two undeclared `v_request_id` references in
  `engine_complete_financial_event_v1`. Both were fixed by applied migrations
  22 and 23; the live HTTP suite then passed.
- The test avoids the global claim RPC because claiming an unfiltered production
  queue could lease unrelated real-user events. It isolates disposable event rows
  in processing state and exercises completion/failure/retry directly. Claim and
  lease-renewal remain separately to be tested in a safe isolated environment.
- Test cleanup is verified after the workflow completes: zero disposable profiles,
  accounts, orders, transactions, financial events, receipts, history, and wallets.

### Pending order modification

- Engine supports changing a pending order's entry price and/or size.
- Margin and pending-margin reservation are recalculated; size bounds/step,
  price precision, and available free margin are checked.
- Existing Stop Loss/Take Profit values are preserved unless explicitly supplied.
- Supabase sync persists the changed size and validates the pending size against
  instrument bounds. Open-order size remains immutable.
- Local-first transition guard continues to protect fill, cancel, reject, and close.
- Real PostgREST HTTP test verifies size/price update, margin recalculation, and
  idempotent replay.

### Engine-side market-state handling

- Market state is tracked per symbol as open/closed/unknown.
- A closed market retains its last valid quote, but that quote is not returned as
  a fresh execution quote.
- Pending triggers and SL/TP are deferred for closed symbols; open symbols continue
  processing independently.
- Pending orders may be registered while a market is closed without a live quote.
- Market orders and manual close requests are rejected for closed/unknown markets.
- Account-wide liquidation can use last-known closed-market quotes while open
  markets use fresh quotes. The durable liquidation payload includes quote
  provenance and timestamps.
- Engine unit/integration tests cover these behaviors.

**Important integration gate:** the Price Worker repository has not yet been
updated to send market-state events. The Engine branch requires
`market_state` messages and `marketState: "open"` on live ticks. Do not deploy
this Engine branch until the Worker contract is implemented and deployed.
See `docs/MARKET_STATE_CONTRACT.md`.

## 2. Verification evidence

- Latest Engine CI: run `47569172005` — 138 tests passed, Ruff passed, Mypy passed.
- Latest PostgREST HTTP integration: run `47569102742` — Supabase-owned financial
  apply, retry, idempotency, and cleanup passed.
- Supabase live migration count: 26.
- SQL migration files in repository: 11; exact original source files still missing: 16.
- Post-test disposable row counts: profiles 0, trading_accounts 0, orders 0,
  transactions 0, financial_events 0, order_events 0, liquidation_events 0,
  balance_history 0, wallets 0. Instruments remains at seven.
- Private schema Data API exposure was previously tested with a real PostgREST
  request and returned HTTP 406 / PGRST106.
- No new Supabase tables or columns were added in this execution pass.

The Engine branch has not been merged or deployed. These results are branch/CI
and live Supabase integration evidence, not production-readiness approval.

## 3. Remaining release gates

### A. Price Worker market-state contract

1. Update `heydarlouam/trustmoney-price-feed` to poll the BiQuote per-symbol
   market-state endpoint and retain the last valid quote while closed.
2. Send a per-symbol `market_state` event and include the seven-symbol state map
   in the downstream handshake.
3. Include `marketState: "open"` on live ticks and never broadcast a closed-market
   REST last-known quote as a new tick.
4. Typecheck, test open → closed → open transitions, deploy the Worker, and only
   then deploy the Engine branch.
5. Verify the first tradable quote after reopening triggers pending/SLTP at the
   current bid/ask, not the crossed target price.

### B. Financial balance ownership transfer — implemented

- Applied migrations `20261205205746_supabase_owned_financial_balance_apply_v1`, `20261205210421_supabase_financial_apply_transaction_guard_v1`, and `20261205211011_supabase_financial_apply_payload_validation_v1`.
- Added service_role-only `engine_apply_financial_event_v1`; Supabase now computes
  and atomically persists balance, account metrics, transaction state, balance
  history, event result, and account version.
- Engine sends only event ID, worker/lease identity, expected account version,
  and the local-first withdrawal-order rejection fact. It no longer sends a
  caller-computed financial delta or account snapshot.
- The current Engine worker remains as queue/lease orchestrator and local-first
  order gate. The legacy completion RPC remains for rollback compatibility.
- Real PostgREST HTTP lifecycle/replay tests passed (run 47569102742). Expanded
  race and insufficient-balance cases are being validated in the current run.
- No new tables or columns were added.

Remaining safeguard: after every deployed Engine instance is upgraded and the
new RPC path has completed its operational soak, remove the legacy completion
RPC in a separate reviewed migration.

### C. Remaining trading/order acceptance

- Full HTTP lifecycle coverage still needs protection modification, cancel,
  manual close, terminal history query/replay, and races against fill/SLTP.
- Instrument-specific boundary/precision and malformed payload decision tables
  need completion.
- Partial Close is explicitly deferred to a later phase.

### D. Network and operational resilience

- Supabase disconnect, latency, timeout, rate limit, and reconnect fault injection.
- Price Worker disconnect/reconnect, stale quote, and market-state status loss.
- Hard-kill/restart under concurrent order and financial activity.
- Sustained mixed load with order ingress, market ticks, financial events, and
  Outbox backlog.
- Multi-host fencing is not implemented; current process lock is same-host local
  filesystem only.
- Restore/reconcile drills for SQLite backup and Supabase state.
- Queue age, retry, dead-letter, lease expiry, and recovery monitoring/runbook.

### E. Security and migration reproducibility

- Full code-level review of authentication boundaries, service credentials,
  authorization checks, and all SECURITY DEFINER functions.
- The latest Supabase warning-threshold scan after migrations 26–28 returned no
  Warning-level issues; no Auth configuration was changed.
- Re-run Supabase security/performance/health advisors after migrations 22–27.
- Recover the 16 missing original SQL migration sources verbatim from the original
  development checkout, backups, Time Machine, archives, or authoritative CI
  artifacts. Do not invent historical SQL.
- If exact recovery is impossible, create a clearly labelled canonical schema
  baseline from the live database and rehearse a clean rebuild.

### F. Seven-symbol live price proof

The strict Saturday 180-second run on 2026-12-05 connected and handshook, but
received live ticks only for BTCUSD and ETHUSD. The other five symbols had no
ticks; all-seven readiness correctly failed. This is consistent with the closed
weekend CFD/forex session and does not prove a Worker defect.

The price smoke now preflights each symbol's upstream `marketState`, `stale`,
and `quoteAgeSeconds`, then requires all seven fresh simultaneously for 30
continuous seconds during a 180-second observation. A weekday run at 14:30 UTC
is scheduled; all-seven live coverage remains unverified.

## 4. Explicitly deferred

- Partial Close.
- Cloudflare Order Worker. It is an order-only gateway, not a financial gateway,
  and must wait until Engine release gates are closed.
- Supabase price persistence.
- New Supabase tables without a demonstrated contract need and explicit approval.

## 5. Execution order from here

1. Merge PR #4 after the latest Engine and PostgREST checks finish.
2. Add the GitHub repository secret `SUPABASE_DB_URL` and run the first full
   schema-only export; review the generated snapshot PR. Daily drift sync then
   runs at 03:17 UTC.
3. Obtain write access to `heydarlouam/trustmoney-price-feed`; implement and
   deploy the market-state protocol, then verify open/closed/reopen and gap
   execution end-to-end.
4. Complete remaining order HTTP/race/history tests.
5. Run network chaos, crash recovery, sustained load, and operational restore drills.
6. Recover the 16 original migration sources or establish a clearly labelled
   canonical baseline and prove a clean rebuild on an isolated database.
7. Complete the code-level security review and rerun Supabase advisors.
8. Run weekday seven-symbol live proof and the complete acceptance suite.
9. Only after all gates pass, approve Engine deployment and separately plan the
   Cloudflare Order Worker.
