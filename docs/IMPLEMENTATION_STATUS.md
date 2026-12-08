# Implementation status — TrustMoney Engine V3

Last historical log update: 2026-12-07  
Repository: `heydarlouam/trustmoney_engine_v3`  
Current integration branch: `production-readiness` (see [`PRODUCTION_ROADMAP.md`](../PRODUCTION_ROADMAP.md) for the authoritative current status).  

> **Reading note:** this file is a chronological implementation log. Older dated sections below intentionally preserve the state and branch names at the time they were written; they are not the current branch/status. Do not use historical PR/branch statements as current release status.



## Current workstream — Tick Queue Backpressure (Engine side, 2026-12-07)

**Implementation status: integrated into `production-readiness`; CI verified.** Detailed operational and technical contract: [`docs/TICK_QUEUE_BACKPRESSURE.md`](TICK_QUEUE_BACKPRESSURE.md).

- Replaced the unbounded in-memory full-snapshot Tick queue with the durable SQLite `market_tick_events` journal, per-symbol `market_tick_cursors`, and seven independent sequential symbol consumers.
- A committed event contains the exact Decimal quote, Worker timestamps, Engine receive timestamp, and market state captured at arrival. Its local per-symbol sequence and ingested cursor are committed together before the symbol wake-up is signalled.
- The in-memory `asyncio.Event` is only a wake-up; it contains no Tick payload. SQLite writes and active-account reads run via `asyncio.to_thread`. Account work remains protected by per-account locks and bounded account concurrency.
- Consumers process only the next contiguous sequence. Failed processing retains the journal event and retries without advancing the cursor. Stop/restart resumes pending journal rows from the durable cursor.
- A valid pre-close Tick is evaluated using its arrival-time open state even if a later close/disconnect update arrives while it waits.
- Healthy symbol lanes continue independently. Account-wide valuation/liquidation is coordinated separately and deferred for an account whose required open-symbol quote cut is incoherent because of pending events, stale/unavailable data, or recovery-required state.
- Same-symbol Intake waits for earlier durable Ticks to drain. Normal backlog depth is observable but does not itself activate backpressure; the configured threshold is warning-only. Transient processing/storage failures use `BACKPRESSURED`; continuity gaps or unprovable durable ingest use `RECOVERY_REQUIRED`; upstream unknown/disconnect uses `RECOVERY_REQUIRED` for symbols with prior local Tick history or active orders; `FEED_UNAVAILABLE` is reserved for first-use symbols with no prior operational state.
- Local event processing is at-least-once across a crash between account commit and processed-cursor advance; this phase does not claim exactly-once delivery. Local sequences are not Worker source sequences.
- CI on final implementation head `b1fefa117e5ad2a7ccc8e05fa30b257ddc8ebfc0`: PR run [47730611352](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47730611352) passed **197 tests**, Ruff, and Mypy (26 source files). One non-blocking Starlette/httpx TestClient deprecation warning remains.
- CI workflow now runs for Pull Requests, pushes to `main`, and manual dispatch, avoiding duplicate branch-push CI on PR branches.
- Draft PR #29 was the historical implementation vehicle; its Engine changes are now included in `production-readiness`. This does not imply Price Worker ACK/Replay completion or authorize deployment.
- **Remaining integration gate:** Price Worker source sequence/event ID/epoch, durable retention, contiguous ACK, replay/live high-watermark handoff, and retention-gap recovery are not implemented yet. Sustained capacity testing remains deferred until near Production; no capacity number is claimed.

## Current status — financial cutover review branch (2026-12-06)

- PR #12 is a draft implementation to remove Engine-side financial event polling, leasing, retries, application, and SQLite receipt orchestration.
- Engine retains Supabase account bootstrap, active-account balance/version reconciliation, order intake, order-intent reservation, order synchronization, pending-fill synchronization, and liquidation synchronization.
- The migration moves withdrawal debit, Admin review, balance adjustment, and failed-event retry into synchronous Supabase RPC transactions. Existing financial tables and history remain; no new Supabase tables are added.
- The migration revokes service_role execution of the five legacy Engine financial claim/complete/fail/renew/apply RPCs. Their definitions remain for controlled rollback/history.
- The migration was first dry-run inside a rolled-back transaction, then applied to live Supabase as `20261206112321_supabase_direct_financial_and_order_intents`.
- Post-apply `scripts/engine_financial_removal_audit.sql` returned **PASS**: five legacy financial RPCs have no API-role execute access, the internal apply helper is not externally executable, required Engine trading/bootstrap RPCs remain executable, 10 public tables remain, and the pending place-order intent index/status contract is installed.
- First live PostgREST run found a `text = uuid` comparison in the modified order-sync RPC (`orders.client_request_id` is text). Corrective migration `20261206112802_fix_order_intent_client_request_type` was applied; both comparisons now cast the UUID to text, and the SQL audit checks this. Full PostgREST rerun is pending.
- Latest Engine CI on the review branch passed **122 tests**, Ruff, and Mypy (run `47643406550`).
- PostgREST integration run `47644175627` passed all steps: bootstrap, order/pending-fill/liquidation sync and idempotency, direct financial request/review/adjustment/retry, Deputy restrictions, legacy Engine financial RPC revocation, tampered/orphan event guards, exact-once balance changes, and cleanup.
- After the run, all disposable rows were confirmed at zero; seven instruments remain.
- PR #12 is ready for review but not merged. The new Engine has **not** been deployed. Flutter's consumer handling of synchronous RPC response fields still needs confirmation before runtime cutover.

## Current workstream — Outbox account-version conflict recovery (2026-12-07)

- Confirmed failure mode: a Supabase order-sync RPC can reject a queued payload with the explicit PostgreSQL `P0001` message `Account version conflict:`; the previous dispatcher retried the same stale payload, while active-account reconciliation intentionally skipped accounts with unresolved Outbox work.
- Added explicit classification of only that version-conflict response. Ambiguous timeouts and all other failures continue to replay the exact original request ID and payload; they are not treated as version conflicts.
- On a confirmed conflict, the dispatcher takes the per-account lock, fetches a fresh Engine bootstrap snapshot, and asks SQLite to atomically validate and rebase the complete unresolved per-user FIFO Outbox sequence.
- Recovery replays each queued order transition against Supabase's active-order snapshot, verifies the final result against local active orders, checks account/order identities and contiguous account versions, and reconciles the balance, used-margin, and pending-margin deltas.
- A verified external balance delta is applied consistently to each queued financial snapshot; expected account versions are rebased from the fresh remote version. Request IDs, order transitions, idempotency identity, and event order are preserved.
- Every event snapshot is checked against the exact equity, free-margin, and margin-level formulas before rewrite. Margin-level rounding matches Engine `ROUND_HALF_UP` behavior.
- Fail-closed cases include order-state/version mismatch, margin mismatch, malformed payloads, inactive/non-tradable accounts, non-liquidation negative balances, and any external balance change racing a queued liquidation. Liquidation remains blocked for manual review in that last case rather than being applied using a stale balance decision.
- Added coverage for market placement, pending fill, close, liquidation, unsafe liquidation races, margin mismatch, order replay mismatch, and version-sequence mismatch, plus dispatcher recovery and exact rebased payload delivery. Final replay comparison checks every persisted `Order` dataclass field, including realized PnL, exit price, terminal reasons, and fill/close timestamps; seven regression cases verify mismatches fail closed.
- Latest Engine CI on commit `1f7a96b294b02e13fd7d3b7a56428c42e806d211` passed: **165 tests**, Ruff, and Mypy (run `47735987788`).
- Added dedicated GitHub Actions workflow `.github/workflows/outbox-account-version-recovery-live.yml` and HTTP integration runner `scripts/outbox_account_version_recovery_postgrest_smoke.py`. Live run `47703335738` passed against the configured `trustmoney_tm` Supabase project.
- The Action created one disposable Auth user/account, registered a real order intent, simulated an external +100 balance mutation and version bump through PostgREST, then ran the production `OutboxDispatcher` with the real `SupabaseEngineClient` and a real SQLite database. It observed the explicit HTTP `P0001 Account version conflict:`, fetched a fresh bootstrap over HTTP, atomically rebased SQLite and the queued payload, retried the same request ID, synchronized exactly one open order, and verified final Supabase account version 3 and balance 10099.60.
- The Action confirmed deletion of the disposable user's rows from `order_events`, `liquidation_events`, `balance_history`, `orders`, `trading_accounts`, `profiles`, and deletion of the Auth user. No pre-existing user/account/order data was targeted.
- The earlier direct-SQL probe also passed. No HTTP or live Engine/SQLite dispatcher integration gap remains for the tested single-order market-placement conflict/recovery path. Multi-event FIFO rebase and fail-closed edge cases remain covered by unit tests, not by this one live Action scenario.
- No Supabase migration/schema change, pre-existing production-row change, Cloudflare Worker change, or deployment was performed.
- Draft PR #24 is open for review. It is not merged and is not deployed; no merge or production change has been made.


## Current workstream — Account snapshot reconciliation hardening (2026-12-07)

- Completed the existing reconciliation path rather than introducing a second account-sync mechanism.
- Periodic reconciliation now covers every durable SQLite account snapshot: accounts with active local orders are checked every 2 seconds; flat/idle accounts are checked every 30 seconds. The first idle pass runs during reconciler startup.
- Reconciliation acquires the per-account Runtime lock before requesting the Supabase bootstrap. It skips accounts with unresolved Intake or Outbox work, preventing an in-flight local order transition from racing the snapshot.
- For accounts with local active orders, the Engine verifies the exact remote/local active-order identity, status, version, terms, and margin state. It updates only the authoritative remote balance/account version and account eligibility metadata while retaining local active orders and local floating PnL.
- For flat local accounts, the Engine still refreshes the durable balance/version snapshot. If Supabase reports active orders absent from local operational state, the Engine atomically hydrates the remote active orders and snapshot into SQLite instead of silently ignoring the account.
- Bootstrap validation now checks account identity/version, account formulas, used/pending margin against the sum of active order margins, and the zero-floating-PnL invariant when there are no active orders. Malformed or inconsistent state fails closed.
- SQLite reconciliation recalculates equity, free margin, and margin level using Decimal and ROUND_HALF_UP, matching the Engine calculation contract. It never replaces local floating PnL when active positions exist.
- Added tests for idle-account refresh, remote-active-order recovery, unresolved Intake blocking, lock-before-bootstrap ordering, account formula/margin mismatch, and local floating-PnL/order preservation.
- GitHub Actions Engine CI on commit 3c6e26146f59017d28ac6b571ff779a8219d9835 passed **164 tests**, Ruff, and Mypy (run 47704771555).
- The Supabase engine_bootstrap_account_v1 definition was inspected read-only to confirm its account and active-order fields satisfy the validation contract. No live reconciliation mutation test was run in this phase; automated tests use the real SQLite store and a deterministic bootstrap client.
- No Supabase schema, migration, production row, SQLite schema, Cloudflare Worker, or deployment was changed.
- Draft PR #25 is prepared on fix/account-snapshot-reconciliation, stacked on Draft PR #24. Neither PR is merged; no deployment or Production change was made.


## Current workstream — Order request idempotency replay hardening (2026-12-07)

- Audited the existing request-receipt, Intake, Outbox, Supabase order-intent, and order-sync idempotency paths. The existing durable request_id uniqueness and exact-payload conflict checks remain authoritative; no replacement idempotency mechanism or schema change was introduced.
- Fixed API replay ordering: an already accepted request is recognized before current market-state/worker-readiness checks, then the original stored acceptance response is replayed. The existing `accept_request` transaction still rejects a reused request ID with a different user, operation, or payload.
- Fixed duplicate place-order registration: the API now reads the durable local `order_intent_state` and calls `engine_register_order_intent_v1` only while registration is unconfirmed (state 0). Registered (state 1) and rejected (state 2) requests are not registered again by an ordinary client replay.
- A failed registration whose result was ambiguous remains state 0, so a client retry safely repeats the same Supabase RPC. The RPC itself is already idempotent for the same request/payload. Explicit failed-intake retry resets the local registration state to 0 and retains the intended retry path.
- Added SQLiteStore read-only accessors for durable receipt existence and order-intent registration state. No table or column was added.
- Added API regression coverage for replay after market closure, no duplicate registration after a successful reservation, no resurrection of a locally rejected/failed intent, request-ID payload mismatch rejection, and retry after an ambiguous registration timeout. The Intake worker test also replays an already committed request and proves it does not apply the account/order transition or create another Outbox row.
- GitHub Actions Engine CI on final code commit `09e3d741ee22aedf9d1f1e3aedbecd46c2199aab` passed **168 tests**, Ruff, and Mypy (push run `47732599507`; PR run `47732608313`) on integrated commit `020f977a9f13b483359679fdb5bc269cdb76c80e`.
- Existing live PostgREST integration run `47644175627` verified exact replay of `engine_register_order_intent_v1` and `sync_engine_order_result_v1`; this phase did not repeat a live mutating Supabase test because no Supabase RPC/schema code changed.
- No Supabase schema, migration, production row, SQLite schema, Cloudflare Worker, or deployment was changed.
- Draft PR #26 is stacked on Draft PR #25, which is stacked on Draft PR #24. All remain unmerged and undeployed.

The historical implementation notes below describe the system at their recorded checkpoints. They are retained for audit history and are not the current financial architecture.

## Mainline baseline before PR #12

- Supabase owns financial balance mutation through service_role-only
  `engine_apply_financial_event_v1` (migrations 26–28). The Engine no longer
  submits calculated balance deltas or account snapshots; Supabase computes and
  atomically persists balance, account metrics, transaction state, history, and
  event result.
- Financial HTTP coverage verifies deposit and withdrawal flows, approvals and
  rejections, exact-once refund, balance adjustment, retry, idempotent replay,
  local-first withdrawal rejection, insufficient balance after queueing, invalid
  transaction linkage, and tampered amount rejection.
- Pending order entry-price/size modification is implemented in Engine and
  Supabase. Margin reservation is recalculated; instrument size/step, price
  precision, and free margin are checked; open-order size remains immutable.
- Real PostgREST order HTTP coverage verifies market/pending placement, pending
  fill, pending size/price modification, open-order SL/TP modification, stale
  order-version rejection, manual close, pending cancellation, account-wide
  liquidation, exact replay, and terminal order history query.
- Engine-side market-state handling is implemented: closed quote retention,
  pending/SLTP deferral, independent processing of open symbols, pending
  placement while closed, manual-close/market-order rejection, and closed-price
  liquidation provenance.
- Supabase schema inventory, migration history, extension inventory, generated
  public database types, CLI config, and static instrument seed are committed.
  A scheduled/manual schema-only snapshot workflow is on `main`.

## Mainline baseline verification evidence

- Engine CI run `47570828507`: **138 tests passed**; Ruff and Mypy passed.
- Real PostgREST HTTP integration run `47570828448`: order lifecycle, financial
  lifecycle, retry, idempotency, invalid payload guards, and cleanup passed.
- Live Supabase project `trustmoney_tm`: **28 registered migrations**.
- Repository contains **12 applied SQL migration files**; 16 original historical
  migration SQL sources are still missing.
- Post-test read-only counts: profiles 0, trading_accounts 0, orders 0,
  transactions 0, financial_events 0, order_events 0, liquidation_events 0,
  balance_history 0, wallets 0; instruments remains 7.
- Latest Supabase warning-threshold scan reports one warning: Auth leaked-password protection is disabled (`auth_leaked_password_protection`). No Auth configuration was changed.
- No new Supabase tables or columns were added in this work.

## Remaining work / release gates

- Price Worker market-state protocol is not implemented yet. The Engine branch
  must not be deployed until the Worker sends per-symbol `market_state`, a
  seven-symbol handshake state map, and `marketState: "open"` on live ticks.
- The GitHub schema snapshot workflow is committed, but its first full DDL export
  requires the repository secret `SUPABASE_DB_URL`. The workflow is pull-only:
  it opens a review PR and never writes to the live database.
- Full schema rebuild remains blocked by 16 missing original migration sources.
  Recover them verbatim or create a clearly labelled canonical baseline from a
  live schema dump and prove a clean rebuild on an isolated database.
- Remaining order tests: instrument boundary/precision decision tables and a
  true concurrent race between pending fill and SL/TP update. Stale-version
  rejection is already covered.
- Remaining operational tests: Supabase network chaos/latency, Worker
  disconnect/reconnect, hard-kill recovery under mixed activity, sustained load,
  restore drills, and multi-host fencing. Current process lock is same-host only.
- Claim/lease-renewal RPCs still need safe isolated-environment tests; the live
  smoke deliberately avoids claiming the global queue so it cannot lease
  unrelated user events.
- Full code-level security review and operational monitoring/runbook remain.
- Seven-symbol live-price proof remains unverified; the previous Saturday run
  correctly failed all-seven readiness because only BTCUSD and ETHUSD had live
  ticks. A weekday observation is required.

Partial Close remains deferred. Cloudflare Order Worker remains deferred until
Engine release gates are closed. No new Supabase tables without explicit approval.

---

## Historical audit checkpoint — 2026-12-05 (before this execution pass)

This section supersedes earlier phase-era statements in the historical log below. The earlier sections intentionally preserve what was true at each checkpoint; do not read their old 'remaining work' bullets as the current status.

### Implemented in source and covered by current automated tests

- Decimal-only trading calculations and Market/Limit/Stop order lifecycle, including Stop Loss/Take Profit modification, full manual close/cancel, pending fills/rejections, SL-before-TP, quote freshness, and account metrics. Partial close and pending entry-price/size modification are not implemented.
- Quote-driven multi-order account processing, atomic account-level liquidation, durable SQLite account/order state, Outbox sync, exact-payload retry/idempotency, and terminal-order deletion only after confirmed ACK.
- Supabase bootstrap and financial-event delivery/application, including all six supported event types in the implementation: deposit approval/rejection, withdrawal request/approval/rejection, and balance adjustment.
- Withdrawal request processing never closes orders. The authenticated request RPC rejects any existing Open/Pending order while holding the account row lock; the Engine additionally checks local-first order-intent timestamps so pre-request orders that have not synced cannot race the request. The RPC durably queues the request and financial event; the Engine worker then applies the debit before admin review. This is queue-driven rather than a synchronous balance update inside the user RPC, and admin review is blocked until Engine completion records the debit. Trading is not frozen after debit. Approval is status-only/balance-neutral. Admin rejection requires zero Open/Pending orders at decision time under the same account lock used by order synchronization; the exact refund is applied once, and orders opened after that decision are preserved.
- Crash recovery for intake, Outbox, SQLite transactions, and prepared financial completions; same-host single-instance process lock; bounded multi-account concurrency.
- Current mainline CI after withdrawal-policy Engine changes: 124 tests passed, Ruff passed, Mypy passed on 26 source files (Engine CI run 47519561933). Supabase PostgREST HTTP smoke passed (run 47519561941), including private-schema non-exposure and disposable user/account cleanup.
- Capacity test at the same checkpoint: 32 accounts, 96 open orders, eight concurrent account worker threads, all account snapshots/version checks and SQLite integrity assertions passed.

### Findings from this audit

- README and earlier status bullets were stale and contradicted current code; README has now been rewritten and this section is the current checklist.
- The order-intent endpoint returns HTTP 503 `order_intake_unavailable` when no Supabase-backed OrderIntakeWorker exists or its task is not running, and it does not persist/acknowledge the request. With a running worker, SQLite durability precedes HTTP 202; a temporary Supabase outage leaves accepted work in the durable retry queue. Regression coverage verifies unavailable and active-worker paths.
- Migration `20261205115000_withdrawal_review_policy_v2.sql` has been applied as migration 21 and verified live. It updates `request_withdrawal_v1`, `admin_review_transaction_v1`, `admin_retry_failed_financial_event_v1`, and `engine_complete_financial_event_v1`: request-time flatness and admin-rejection flatness are checked under the account lock; approval has no balance delta; rejection refunds once; completion preserves current margins and does not require the account to remain flat after the admin decision. No tables or indexes were added. Live function definitions now contain English validation errors. Engine code never auto-closes withdrawal orders or holds trading during review. Local-first order timestamps protect against orders accepted before the request/rejection but not yet synchronized. A full real-HTTP financial lifecycle test is still outstanding.
- Live Supabase project `trustmoney_tm` (`jjzrgbbobhpjjduegeal`) is `ACTIVE_HEALTHY`, Postgres 17.12, with 21 registered migrations (7 core + 14 Engine/contract migrations).
- Read-only row-count verification returned zero rows in profiles, trading_accounts, orders, order_events, liquidation_events, financial_events, transactions, balance_history, and wallets; instruments contains seven rows. No data was modified by this audit.
- Supabase issue scan returned no issues at warning-or-higher threshold; security, performance, and health checks were marked complete.
- Public Engine RPCs were verified service_role-executable and authenticated-inaccessible; public user/admin financial wrappers were authenticated-executable. Private financial implementation functions are SECURITY DEFINER and are invoked by authenticated SECURITY INVOKER wrappers, so their internal authorization checks and private-schema non-exposure remain important. A new real PostgREST HTTP probe using `Accept-Profile: private` returned PGRST106, confirming that the private schema is not exposed through the Data API (run 47519219909).

### Remaining Engine release gates (before Cloudflare Order Worker)

1. Expand deterministic financial-event unit/integration coverage across every event type, malformed payloads, duplicate delivery, insufficient funds, withdrawal wait/retry, and crash/lease recovery.
2. Add real PostgREST HTTP success-path and idempotency coverage for the complete financial lifecycle (deposit request/review, withdrawal request/review, admin adjustment/retry, Engine claim/renew/complete). Existing HTTP smoke covers bootstrap, order, pending-fill, and liquidation—not the complete financial lifecycle.
3. Restore the 16 missing SQL migration source files: the live project has 21 registered migrations, and the repository currently contains five applied SQL migration files. Do not invent replacements; recover the exact applied SQL from the original migration sources or an authoritative schema export before claiming reproducible deployment.
4. Add and run full PostgREST HTTP integration coverage for the newly applied withdrawal policy: request-time rejection for Open/Pending orders, debit before review, approval with new orders present, rejection only while flat, exact-once refund, and preservation of orders opened after the rejection decision.
5. Complete the remaining code-level security review of every SECURITY DEFINER function, request authorization boundary, and service credential path. The private-schema Data API exposure check is now verified.
6. Obtain sustained live Price Worker evidence that all seven supported instruments emit fresh ticks. The Saturday 180-second run connected/handshook but received only BTCUSD (1,006 ticks) and ETHUSD (316 ticks); the other five had no live ticks and all-symbol readiness remained false. This is consistent with BiQuote's documented weekend market closure, not yet proof of a subscription bug. The smoke now checks each upstream marketState/staleness first and is scheduled weekdays at 14:30 UTC; the gate remains pending until a weekday run passes.
7. Complete deployment-level recovery drills, metrics/alerts, queue-age visibility, resource limits, operational runbooks, and a final end-to-end Engine acceptance test.
8. Re-run all CI, Supabase HTTP smoke, and capacity/recovery checks after the above changes.

Cloudflare Order Worker work remains explicitly deferred until these Engine gates are closed and separately approved.

### API intake readiness correction — 2026-12-05

- `POST /internal/v1/order-intents` now checks that the Supabase-backed OrderIntakeWorker exists before accepting work. A valid worker token without configured Supabase processing receives HTTP 503; no request receipt or intake row is written. When configured, the request remains durably accepted in SQLite before HTTP 202.

---
# Implementation status

## Built and tested in this package

- Domain primitives for instruments, quotes, accounts and orders.
- Decimal-only formulas and bid/ask execution-side helpers.
- Quote freshness and instrument size checks.
- BiQuote Price Worker WebSocket client with strict tick parsing, exact worker handshake identity, bounded reconnect backoff, and seven-symbol market readiness.
- Engine-local receive-time freshness tracking, separate from worker receivedAt ordering metadata.
- FastAPI-managed Price Feed start/stop lifecycle, bounded startup readiness wait, and HTTP /ready status reporting.
- SQLite WAL + FULL synchronous durability and immediate write transactions.
- Durable account snapshot with separate Supabase and local versions.
- Local order-intake queue with per-user FIFO, leases, retry and dead-letter state.
- Supabase outbox with exact-payload retention, per-user FIFO, leases, retry and dead-letter state.
- Atomic local result commit: account/order state + intake completion + outbox insertion.
- Supabase ACK handling: update confirmed account version and only then delete terminal local order rows.
- Persistent idempotency receipts/tombstones.
- RAM Runtime lazy loading and safe idle eviction.
- Conditional account bootstrap matching the requested rule.
- Worker-token protected FastAPI intake endpoint.
- Supabase RPC adapter matching the applied database contract.

## Remaining work — do not connect to live trading

1. Financial-event application processor and durable local completion transitions.
2. Successful PostgREST HTTP integration using the deployment's service-role secret, including valid success-path payloads for every sync RPC. The secret is intentionally not stored in this repository or this chat.
3. Multi-thread/process fencing and full crash/concurrency integration suite.
4. Cloudflare Order Worker implementation and end-to-end authentication/authorization contract.
5. Production deployment controls, observability, and recovery drills.

This package remains an in-progress demo engine, not a production trading system.

## Foundation quality gate — 2026-12-05

- GitHub Actions verified the existing test suite successfully.
- Ruff reported 50 safe autofixable findings; the fixes were applied and the subsequent Ruff check passed.
- Mypy strict check passed on `src`.
- The CI workflow was restored to read-only permissions and normal verification commands after applying the one-time formatting fixes.
- This records a quality-gate result only. It does not mark the trading processor, liquidation, financial-event processor, or recovery work as complete.


## Trading processor progress — Phase 2 (in progress)

Implemented as a deterministic decision layer in `trading/processor.py`:

- Market order entry uses ask for buy and bid for sell; commission and initial margin are calculated with Decimal arithmetic.
- Pending limit/stop trigger conditions use the configured bid/ask side; pending margin is released on fill or cancellation.
- Pending fills are rejected when the actual fill price no longer has sufficient free margin.
- Open-position floating PnL uses the close-side quote; account equity, free margin and margin level are recalculated.
- Stop Loss is evaluated before Take Profit.
- Manual close, pending cancellation and protection-level modification decisions are represented as version-incrementing order transitions.
- Every active order symbol requires a fresh quote before multi-symbol valuation.
- OrderIntakeWorker claims durable requests from intake_queue, applies place/modify/cancel/close decisions, and uses the existing bootstrap, Runtime, and MarketState interfaces.
- Each accepted intent commits its account snapshot, changed order, completed intake row, completed request receipt, and one sync_order Outbox row through the existing SQLite transaction.
- Runtime cache refresh occurs only after the SQLite commit. The worker retries transient failures without losing the accepted request.
- Bootstrap ignores only the currently claimed request when checking unresolved work; prior unresolved Outbox syncs continue to block later user requests.

At the Phase 2 checkpoint, the intake worker was explicitly callable and not yet started by FastAPI. This was superseded by Phase 5 below: the FastAPI lifespan now manages Intake and Outbox startup/shutdown, and quote-driven processing and atomic liquidation are implemented. Financial-event application and process fencing remain outstanding. Do not enable trading based on this partial phase.

### Intake integration quality gate — 2026-12-05

- GitHub Actions run 47494306807 passed.
- pytest: 36 passed, 2 third-party deprecation warnings.
- Ruff: passed.
- Mypy: passed with no issues in 19 source files.
- No Supabase schema, Cloudflare Worker, or external account data was changed.


## Price Feed integration progress — Phase 3 (client and readiness implementation complete)

- Added an asynchronous WebSocket client for the configured Cloudflare Price Worker endpoint.
- Parses and retains the observed JSON tick contract (type, symbol, bid, ask, mid, timestamp, receivedAt, source) using Decimal JSON numbers; rejects unsupported symbols, invalid prices/timestamps, non-BiQuote sources, and malformed messages.
- Accepts only the exact connected handshake identity service=trustmoney-price-hub and provider=BiQuote. Durable snapshot entries are not treated as live quotes.
- Uses worker receivedAt only for out-of-order rejection. Freshness is measured from the Engine-local receive clock.
- Reconnects with bounded exponential backoff; a valid handshake resets the backoff. Socket-open, handshake-complete, and all-seven-symbol-ready are distinct states.
- FastAPI starts and stops the feed client, waits a bounded period for initial readiness without crashing on timeout, and exposes GET /ready with disconnected, awaiting_handshake, missing_symbols, stale_symbols, or ready.
- This phase does not yet apply ticks to account/order valuation, start the durable order-intake worker, or implement liquidation. Trading remains disabled/incomplete.

### Price Feed quality gate — 2026-12-05

- GitHub Actions run 47495110434 passed on commit bf0f6a95d8d29a4b660ee7d3f0fac6402e4ccce1.
- pytest: 47 passed, 2 third-party deprecation warnings.
- Ruff: passed.
- Mypy: passed with no issues in 21 source files.
- Automated tests cover the supplied tick shape, Decimal parsing, invalid-message rejection, exact handshake identity, worker receive-time ordering, Engine-local freshness, all-seven-symbol readiness, and degraded HTTP readiness.
- Latest live Engine-client smoke test run 47496154406 passed using the actual `PriceFeedClient.start()` loop: `/health` reported `feed=live`, the WebSocket opened, the exact Worker handshake completed, and the Engine callback accepted 109 BTCUSD ticks and 31 ETHUSD ticks in the 30-second observation. XAUUSD, XAGUSD, UKOIL, USOIL, and US30 did not emit fresh ticks during that window. The Worker had seven persisted snapshots, which are not treated as live quotes.
- The live stream is confirmed, but global seven-symbol market readiness was not achieved during the observation. `GET /ready` must remain unavailable until all seven symbols have fresh live ticks.


## Quote-driven account processing — Phase 4 (local processing implemented; integration in progress)

- Every accepted Worker tick is published to the account market processor only after validation and MarketState acceptance.
- MarketQuote retains the Engine-local receive timestamp separately from Worker receivedAt. Freshness checks use the Engine-local clock; Worker receivedAt is only the out-of-order key.
- A bounded FIFO tick queue preserves tick order and captures immutable quote snapshots. Queue overflow or an unexpected processing exception marks the processor degraded and makes /ready return HTTP 503 rather than silently dropping execution-relevant ticks.
- AccountMarketProcessor evaluates each account's complete active-order symbol set. If any required quote is missing or stale, the entire account is skipped for that tick; no partial account valuation is committed.
- Intake mutations and market-tick mutations share a per-user async lock.
- Each account tick uses the existing OrderProcessor for floating PnL, pending fills, SL/TP and account metrics. SQLite commits the account snapshot, changed orders, and transition outbox events in one BEGIN IMMEDIATE transaction. Terminal orders remain local until a future Supabase ACK deletes them.
- Floating-PnL-only ticks update SQLite only; they do not create Supabase writes. Outbox version expectations are chained behind existing unresolved events.
- Local tests cover multi-symbol quote gating, Engine-local staleness, account metrics, pending fills, SL/TP transitions, multi-order atomic commits, outbox version chaining, queue overflow, and transaction rollback.
- At the Phase 4 checkpoint, liquidation, Outbox delivery, and automatic Intake startup were still outstanding. Those items are implemented in Phase 5 below; valid PostgREST HTTP success-path verification remains outstanding.

### Live Worker smoke and Phase 4 quality gate — 2026-12-05

- Live Engine-client smoke workflow: [run 47496154406](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47496154406) — passed.
- Engine CI on latest code: [run 47496154409](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47496154409) — passed.
- pytest: 69 passed, 2 third-party deprecation warnings.
- Ruff: passed.
- Mypy: no issues in 24 source files.
- Main CI run: https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47500399887 (69 tests, Ruff, Mypy 24 source files; merge commit bb242dfecc9c224850a944d6e4d45e6fa8d3589a). PR #2 merged.
- Ruff: passed.
- Mypy: no issues in 23 source files.
- No Supabase schema, Supabase data, or Cloudflare Worker was changed.


## Account liquidation, synchronization dispatch, and startup recovery — Phase 5 (implemented; external HTTP verification pending)

### Atomic account liquidation

- AccountMarketProcessor calculates mark-to-market equity from the latest accepted quotes before normal SL/TP and pending-fill processing.
- Equity at or below zero triggers liquidation. The Engine requires fresh quotes for all seven configured instruments before any liquidation mutation; if one is missing or stale, the whole account is skipped without partial changes.
- Every open order closes using the correct close-side bid/ask quote and records realized PnL, close_reason=liquidation, closed_at, and a shared liquidation UUID. Every pending order is cancelled with cancel_reason=liquidation.
- Historical order margin and original order terms are preserved; account used and pending margin are released to zero. A negative resulting balance is permitted only in this liquidation path.
- SQLite commits the final account snapshot, all terminal order states, and exactly one sync_liquidation Outbox event in one BEGIN IMMEDIATE transaction. No ordinary per-order sync events are emitted for liquidation.
- Terminal local order rows are retained until the liquidation RPC returns a matching account-level ACK; only then are all rows carrying that liquidation UUID deleted. Account snapshot and idempotency metadata remain durable.

### Outbox Dispatcher

- trading/outbox.py claims SQLite Outbox work in per-user FIFO order and dispatches sync_order, sync_pending_fill, and sync_liquidation through the existing server-side Supabase RPC adapter.
- ACK validation checks request ID, exact next account version, RPC event type, order/account identity, and expected terminal state before calling SQLite acknowledgement.
- The dispatcher shares the per-account Runtime lock for local ACK application, refreshes the runtime after commit, and evicts it when no active orders or unresolved work remain.
- Network timeout or ambiguous response retries the exact stored request ID and payload. The Supabase receipt functions provide idempotency for an RPC that committed but whose response was lost.
- Decimal account snapshot fields are encoded as exact JSON numeric tokens, parsed back as Decimal from SQLite, and sent as exact JSON numeric bytes to PostgREST; they are not quoted strings and are not routed through binary float conversion.
- Dead-letter events remain FIFO barriers until explicit retry; they are not silently skipped.

### Automatic intake and restart recovery

- FastAPI creates the Supabase client, bootstrap service, Outbox Dispatcher, and OrderIntakeWorker only when both TM_SUPABASE_URL and TM_SUPABASE_SERVICE_ROLE_KEY are configured.
- Startup warms Runtime only for accounts with active local orders or unresolved durable work. Idle account snapshots remain in SQLite and are not eagerly loaded into RAM.
- Startup starts Outbox dispatch before order intake, so unresolved sync work is drained before later requests can mutate that account.
- The durable intake worker is now started and stopped by the FastAPI lifespan. Expired intake and Outbox leases are reclaimed by their existing claim transactions after restart.
- A request whose prior Outbox event is unresolved remains blocked; the Engine does not bootstrap over locally active positions or discard an ambiguous sync.


### Phase 5 hardening review — 2026-12-05

- The Supabase RPC adapter now decodes JSON numeric values directly as Python Decimal. Previously, PostgREST response numbers were decoded as binary floats, while the trading domain deliberately rejects floats; this could prevent a freshly bootstrapped account from being used for order placement.
- SQLite account snapshots and hydrated active orders preserve Decimal JSON numbers when stored and reloaded.
- Supabase bootstrap hydration now writes the account snapshot, every active order, and unresolved financial-event receipts in one SQLite transaction. A malformed later order or receipt rolls the entire hydration back.
- A claimed FIFO intake request is no longer blocked by later queued requests belonging to the same user. Earlier work, unresolved Outbox events, and unresolved financial receipts remain barriers.
- The automatic Intake loop now checks full market readiness before claiming any durable request. Missing/stale price data therefore leaves requests accepted in SQLite without consuming retry attempts or dead-lettering them. FastAPI starts the price feed and market processor before the Intake loop, and startup cleanup covers partial startup failures.
- The Outbox ACK validator now requires the liquidation RPC's documented event_type=liquidation in addition to request, account, liquidation identity, status, and next account version.
- Added regression coverage for exact PostgREST numeric decoding, atomic bootstrap rollback, later-request FIFO behavior, expired intake lease recovery, and malformed liquidation ACK rejection.
- This hardening does not provide process fencing. Only one Engine process may run against a given SQLite database.
- A rollback-only Supabase database smoke executed the real engine_bootstrap_account_v1, engine_claim_financial_events_v1, sync_engine_order_result_v1 (market open and pending acceptance), sync_engine_pending_fill_v1, and sync_engine_liquidation_result_v1 functions. It verified successful results, account-version progression, all three sync idempotency replays, terminal order/account state, and then confirmed all temporary auth/profile/account/order/receipt rows were absent after ROLLBACK.
- This is direct database-function execution, not an HTTP PostgREST request. PostgREST HTTP success-path verification using the deployment service-role credential remains a separate release gate.

### Supabase contract update and database verification

- Applied migrations support_rejected_pending_order_sync_v1, support_pending_order_rejection_transition_v1, and allow_rejected_pending_order_receipt_v1. Together they extend sync_engine_order_result_v1, the local-first transition trigger, and the order_events receipt constraint to support reject_pending_order; no new table was created.
- Verified all eight Engine RPC signatures exist and grant EXECUTE to service_role while denying it to authenticated.
- Executed rollback-only success-path SQL tests against the actual database functions: market order placement and manual close; pending placement and fill; pending rejection for insufficient margin; and an account liquidation containing one open and one pending order, including a negative post-liquidation balance. Every RPC returned the expected state/version and the enclosing transaction was rolled back.
- Also executed bootstrap for a nonexistent UUID, empty financial-event claim, malformed sync-payload rejection, and unknown financial-event renew/fail/complete rejection. All produced the expected outcomes.
- Verified business tables remained empty after the smoke calls: profiles, trading_accounts, orders, order_events, liquidation_events, financial_events, and transactions each contain zero rows.
- This was database-side function execution and ACL validation, not a successful PostgREST HTTP round trip with the service-role key. That final valid HTTP success-path test remains a release gate.


### PostgREST HTTP integration smoke workflow — 2026-12-05

- The manually dispatched workflow `.github/workflows/supabase-postgrest-smoke.yml` now exercises the actual mutating RPC success paths over PostgREST HTTP, not only bootstrap reachability.
- It uses only the existing repository secrets `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`. Credentials and response bodies are never printed.
- The integration script creates a uniquely named disposable Auth user through the Auth Admin HTTP API. The existing Auth trigger creates its profile and trading account; the script seeds only that disposable account's starting balance through the service-role Data API.
- It calls `engine_bootstrap_account_v1`, `sync_engine_order_result_v1` for market and pending order creation, `sync_engine_pending_fill_v1`, and `sync_engine_liquidation_result_v1` for a multi-order account liquidation (two open orders closed and one pending order cancelled).
- Exact-payload idempotency replays are checked for order placement, pending fill, and liquidation. ACK request identity, event type, account/order identity, status, and account-version progression are validated.
- A `finally` cleanup explicitly deletes the disposable user's order receipts, liquidation receipts, balance-history rows, orders, account, and profile through the service-role Data API, then deletes the Auth user and verifies each public-table cleanup. This is deliberate because the current schema does not declare public-table foreign keys to `auth.users`; the test does not assume cascading deletes. The workflow fails if cleanup cannot be confirmed.
- No schema/migration changes or permanent user fixtures are required. The test intentionally mutates only its isolated disposable account and deletes it at completion.
- Run it from GitHub Actions → Supabase PostgREST HTTP Integration Smoke Test → Run workflow. A green run proves these selected RPC success paths and replay semantics through the real HTTP gateway. It does not replace the broader Engine tests, production crash/fencing tests, or financial-event processing work.


## Outbox recovery and ACK durability hardening — 2026-12-05

- Review identified a post-ACK failure boundary: after the SQLite transaction had durably marked an Outbox event delivered and applied terminal-order cleanup, a Runtime refresh exception could fall into the generic delivery retry handler. That could incorrectly attempt to fail an already-delivered row and surface an avoidable dispatcher failure.
- The durable SQLite ACK is now treated as the commit point. If subsequent Runtime refresh/idle eviction fails, the affected RAM Runtime is invalidated; the next access reloads the authoritative snapshot and active orders from SQLite. The event remains delivered and is never resent merely because cache maintenance failed.
- Added RuntimeManager.invalidate(user_id); this only removes the RAM object and never deletes the durable account snapshot.
- Added deterministic tests for per-user FIFO while allowing independent users to progress, expired processing-lease reclaim with the exact original payload, dead-letter FIFO blocking until explicit retry, simulated remote commit followed by a lost response (same request ID/payload replay), terminal-order retention until confirmed ACK, and Runtime refresh failure after durable ACK.
- The Supabase HTTP integration workflow now runs automatically on every push to main, alongside Engine CI. No manual workflow dispatch is required for normal mainline changes.
- This hardening does not add database tables or alter Supabase schema/data. It does not claim multi-process safety; process fencing remains a separate release gate.


## Hard process-crash recovery verification — 2026-12-05

- Added subprocess-level crash tests that terminate a real child Python process with `os._exit` while it owns SQLite work; this bypasses Python cleanup/finally handlers and exercises process-death recovery rather than only exception handling.
- Intake recovery: the child claims a durable order intent and exits before processing. A newly opened SQLiteStore reclaims the expired lease, returns the same request ID and payload, increments attempts, and RuntimeManager restores the user's runtime from the durable account plus unresolved queue.
- Outbox recovery: the child claims a terminal-order sync, a persistent test remote ledger records the remote commit, and the process exits before local ACK persistence. A fresh process/store restores the unresolved user's Runtime, reclaims the expired lease, replays the exact request ID and payload, receives an idempotent response, persists the ACK, advances the account version, and only then deletes the terminal order. The remote ledger confirms one logical application and one replay.
- SQLite crash consistency: a child is killed inside an open `BEGIN IMMEDIATE` transaction after writing an uncommitted account snapshot. Reopening the database recovers the prior committed snapshot; `PRAGMA integrity_check` returns `ok`, and journal mode remains WAL.
- These tests use a durable local fake remote ledger to deterministically place the process-death boundary after remote commit and before local ACK. Actual PostgREST HTTP RPC contract/idempotency remains independently exercised by the Supabase smoke workflow; this is not a claim that GitHub Actions killed the live Supabase server or Engine deployment.
- Verified GitHub Actions on commit `3119f655f97be6430413db365cfe329253c68bbb`: Engine CI passed with 88 tests, Ruff passed, and Mypy reported no issues in 24 source files. The Supabase PostgREST HTTP integration smoke also passed, including disposable-user cleanup.
- No Supabase schema/data, Cloudflare Worker, or new database table was changed. Multi-process fencing remains a separate requirement; these results assume the documented single-Engine-process model.


## Single-instance process lock — 2026-12-05

- Added a non-blocking operating-system lock associated with the configured SQLite database path. The lock is acquired at FastAPI lifespan startup before Runtime restoration or any background worker starts.
- A second Engine process targeting the same database is rejected with `engine_database_already_in_use`; separate database paths remain independent.
- The lock descriptor is held for the complete application lifespan and released through nested shutdown cleanup even if a worker stop operation raises. The persistent lock file is intentionally not deleted; deleting a locked file can create an inode race.
- The operating system releases the advisory lock after an abrupt process death, allowing a replacement process to start without stale PID-file recovery.
- Subprocess tests cover concurrent exclusion, hard process termination/reacquisition, independent database paths, normal release/reacquisition, and FastAPI lifespan enforcement.
- This is a same-host/local-filesystem single-instance guard. It is not a distributed lease or fencing token and does not protect against multiple hosts using separate local copies or filesystems with unsupported advisory-lock semantics. Distributed multi-host fencing remains out of scope until an approved shared coordination mechanism is selected.
- No Supabase schema, migration, Cloudflare Worker, or new database table is introduced.


## Financial-event delivery hardening — 2026-12-05

- The Engine's Supabase financial-event consumer now claims one event per poll instead of leasing a batch that it processes serially. This avoids consuming the lease of later events while an earlier event waits for fresh quotes or durable order-sync acknowledgements.
- Lease renewal responses are checked for the exact request ID, worker ID, and a returned lease expiry before the worker continues waiting.
- Financial completion ACK validation now compares the complete returned account snapshot with the exact snapshot durably prepared in SQLite, in addition to checking request ID, event type, outcome, and account version. A mismatched remote snapshot cannot be silently accepted into local state.
- Added regression coverage for one-at-a-time claims and rejection of a mismatched financial completion snapshot.
- Live Supabase inspection found a remaining crash-recovery gap in `engine_claim_financial_events_v1`: an event whose final allowed attempt expires while still in `processing` is excluded by `attempts < max_attempts` but is not transitioned to `failed`. It can therefore remain stranded and cannot be picked up by the normal claim RPC. This requires a narrowly scoped Supabase function migration; no database change has been applied as part of this Engine commit.
- Existing financial-event processing still uses the durable local `financial_event_receipts` ledger and the already-applied Supabase financial RPC contract. No new Supabase tables or Cloudflare changes are introduced by this hardening.


## Bounded multi-account concurrency — 2026-12-05

- Added `TM_MAX_CONCURRENT_ACCOUNTS` (default 16, allowed range 1–32) as one shared capacity limit for independent account work.
- The Worker-facing order-intent API now signals the Intake loop immediately after the SQLite acceptance transaction commits; the loop otherwise sleeps on a wake event with a bounded polling fallback. Requests are never acknowledged before durable local acceptance.
- Order Intake now claims a batch up to the configured capacity. The SQLite claim query selects only the oldest unresolved request for each user, so a batch can contain different users but cannot lease two requests from the same user's FIFO stream. Claimed work is processed concurrently; each request still takes the existing per-user Runtime lock before reading or mutating account state.
- Financial Event delivery now claims a batch up to the configured capacity. The Supabase claim RPC applies the same per-user FIFO-head rule. Independent users are processed concurrently, while each account's financial event, order closure, and completion ACK remain protected by the same per-user lock. Lease renewal remains active while a withdrawal waits for fresh prices or Outbox acknowledgements.
- Outbox delivery remains parallel across independent users and is now bounded by the same configured capacity. Its SQLite claim query preserves per-user FIFO.
- Market tick evaluation now fans out each immutable quote snapshot across active accounts using a bounded thread pool through the event loop's managed executor. Each account lock is held until its worker-thread calculation and SQLite transaction finish. A cancellation waits for already-running thread work to finish before the account lock is released, preventing shutdown from racing an in-flight SQLite commit.
- SQLite remains the durable authority. WAL permits concurrent readers; write transactions remain serialized by SQLite's transaction locking. This change does not claim parallel SQLite writes or permit multiple Engine processes.
- Added deterministic tests proving two different users can process intake concurrently, two independent Financial Events can be processed concurrently, and two account market evaluations execute on separate OS threads. Existing same-user locks and FIFO rules remain in force.
- No Cloudflare Worker changes and no new Supabase tables. The already-applied `financial_event_exhausted_lease_recovery_v1` migration is now recorded in the repository under `supabase/migrations/20261205102112_financial_event_exhausted_lease_recovery_v1.sql`.


## Bounded concurrency capacity stress test — 2026-12-05

- Added a deterministic SQLite-backed stress test with 32 simultaneously active accounts and three open orders per account (96 open orders total).
- The test runs real quote-driven account valuation through the production AccountMarketProcessor with a configured concurrency limit of eight. A reusable thread barrier forces four full cohorts to overlap, proving the configured worker capacity is reached without depending on timing-based throughput assertions.
- Every account must commit exactly one updated snapshot, preserve all three active orders, calculate the expected aggregate floating PnL/equity, and advance its local version exactly once.
- The test verifies observed worker-thread concurrency, that all worker calls have drained, SQLite PRAGMA integrity_check returns ok, all 32 snapshots and 96 open orders remain present, and no Outbox events are created for floating-PnL-only updates.
- This is a deterministic application-level capacity/concurrency test, not a production-scale throughput benchmark. SQLite write transactions remain serialized; it does not establish multi-process or multi-host safety.


## Closed-market margin and liquidation contract — 2026-12-07

- Closed-market open positions remain open and retain used margin; pending
  orders retain pending margin. Their last valid retained Bid/Ask marks continue
  to contribute floating PnL and equity. Free margin is equity less both
  reservations; other open symbols continue processing.
- Ordinary cancel, close, and modify operations are rejected while closed.
  If a request was accepted while open but the market closes before Intake
  processes it, it is returned to accepted state without consuming an attempt
  and waits for the market to reopen.
- Account-wide liquidation is the sole closed-market mutation exception. It
  closes every open position using live quotes for open markets and retained
  last-valid Bid/Ask for closed markets, cancels pending orders, and records
  per-symbol price provenance in the existing Outbox.
- Added SQLite-backed tests for retained margin, valuation, mixed-market
  liquidation, correct Bid execution, pending reservation release, and
  durable provenance. Final branch head 1adbcb7029843cd58f4d91bc96e6606eb7f8a3c7
  passed Engine CI push run 47712260204 and PR run 47712254289: 170 tests,
  Ruff, and Mypy (26 source files). Pytest reported one existing
  Starlette/httpx deprecation warning. No Supabase schema/data or Worker changed.


## Phase closure — Closed-market margin and liquidation (2026-12-07)

**Status: CLOSED — user approved.**

The closed-market accounting contract and implementation are complete. Open
positions keep used margin while their symbol is closed; pending orders keep
pending margin; retained last-valid quotes continue mark-to-market valuation.
Other open symbols continue processing independently. Ordinary order
cancel/close/modify requests are blocked while closed, and already-accepted
requests are deferred without consuming retry attempts until reopen.
Account-wide liquidation is the explicit exception: it settles every open
position with live quotes for open symbols and retained last-valid Bid/Ask for
closed symbols, cancels pending orders, and records per-symbol provenance.

Verification on final documentation head
`ce4638b1def842e9c678e3ed6083a2f170b780ec`:
- 170 tests passed.
- Ruff passed.
- Mypy passed (26 source files).
- Push CI run `47712364401` passed.
- PR CI run `47712368697` passed.
- One non-blocking Starlette/httpx TestClient deprecation warning remains.

Draft PR #28 remains open and unmerged as part of the stacked review chain.
No Production deployment, Supabase change, or Worker change was made.

**Tick Queue Backpressure — Engine phase:** implemented and CI-verified on
Draft PR #29 as documented above. The next separate phase is the Price Worker
reliable-delivery protocol: source sequence/event ID/epoch, durable retention,
Engine ACK, replay/high-watermark handoff, and retention-gap recovery. PR #29
remains unmerged and undeployed. Capacity stress testing remains deferred until
near Production.


## Feed interruption continuity gate — Engine Tick phase hardening

- Unknown/disconnected feed state for a symbol with prior local Tick history or any active/pending order now persists `RECOVERY_REQUIRED`.
- Reconnect, open market-state refresh, and latest quote cannot resume that symbol. Only verified upstream continuity/replay may call the explicit recovery handoff.
- A first-use symbol with no prior Tick history and no active orders remains `FEED_UNAVAILABLE` until its first durable live Tick establishes a baseline.
- Tests cover active-order disconnect, flat-account disconnect after processed Tick history, blocked latest quote, explicit recovery handoff, and per-symbol isolation.
