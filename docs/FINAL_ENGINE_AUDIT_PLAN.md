# Engine V3 completion audit and execution plan

Audit date: 2026-12-05  
Repository: `heydarlouam/trustmoney_engine_v3`  
Working branch: `work/financial-http-acceptance` (not merged to `main`)  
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

- Latest Engine CI: run `47566423222` — 141 tests passed, Ruff passed, Mypy passed.
- Latest PostgREST HTTP integration: run `47566423225` — bootstrap, order,
  pending fill, pending modification, liquidation, financial lifecycle, retry,
  idempotency, and cleanup passed.
- Supabase live migration count: 25.
- SQL migration files in repository: 9; exact original source files still missing: 16.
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

### B. Financial balance ownership transfer

The current architecture still has the Engine processing `financial_events` and
applying deposit/withdrawal/adjustment balance deltas. The user has decided the
target should move financial balance mutation to secure Supabase RPCs while the
Engine remains authoritative for trading calculations.

Required before removing the current Engine financial worker:

- Design atomic Supabase RPCs for deposit, withdrawal debit/refund, approval,
  rejection, and balance adjustment.
- Preserve exact-once request/event idempotency and transaction/balance-history
  atomicity.
- Serialize safely against order intake, order synchronization, and liquidation.
- Preserve withdrawal invariants: no Open/Pending orders at request; no Engine
  auto-close; debit before admin review; approval is balance-neutral; rejection
  only while flat; refund exactly once; preserve newer orders.
- Add real HTTP tests for duplicate requests, concurrency/races, retries,
  crash/recovery, and ambiguous network responses.
- Keep the existing Engine worker until the new path passes the complete suite.

No new tables should be added unless the design proves an existing structure
cannot satisfy these requirements and the user approves the change.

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
- A fresh Supabase warning-threshold scan found one warning:
  Auth leaked-password protection is disabled. Review the impact and obtain
  approval before changing this Auth setting.
- Re-run Supabase security/performance/health advisors after migrations 22–25.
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

1. Complete Price Worker market-state contract and end-to-end market-state tests.
2. Complete Supabase financial balance-ownership design and implementation.
3. Complete remaining order HTTP/race/history tests.
4. Run network chaos, crash recovery, sustained load, and operational restore drills.
5. Recover the 16 original migration sources or establish a clearly labelled
   canonical baseline.
6. Complete security review and rerun Supabase advisors.
7. Run weekday seven-symbol live proof and the complete acceptance suite.
8. Only after all gates pass, review/merge Engine and separately plan the
   Cloudflare Order Worker.
