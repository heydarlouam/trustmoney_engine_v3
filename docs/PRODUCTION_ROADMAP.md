# TrustMoney — Master Production Roadmap

Last reviewed: 2026-12-07  
Roadmap owner: TrustMoney project  
Primary tracking repository: `heydarlouam/trustmoney_engine_v3`  
Related repositories:
- Engine: `heydarlouam/trustmoney_engine_v3`
- Price distribution: `heydarlouam/trustmoney-price-feed`
- Order gateway: `heydarlouam/trustmoney-order-worker`

> This is the cross-repository release checklist. Update this file after every completed phase with its PR/commit, test evidence, deployment evidence (if applicable), remaining blockers, and the next step. A green unit-test run alone does not close an integration or Production gate.

> **Current branch status (2026-12-07):** This roadmap was extended for the active Engine branch `production-readiness`. Engine PRs #24, #25, #26, #28 and #29 are merged into that branch (not into `main`). PR #30 is still Draft and awaits live Price Worker acceptance. PR #23 is documentation-only and must be reconciled against the merged code before any transfer. The earlier dashboard and milestone sections below contain historical snapshots from before the branch transfer; use the branch-specific execution plan in Section 16 as the current checklist and correct historical entries as each phase is completed. No Production deployment is approved by this document.

## Status legend

- [x] Verified complete for the stated scope.
- [ ] Not complete, awaiting review, integration, evidence, or approval.
- A feature implemented on an open PR is not considered merged or Production-ready.
- No merge, live database mutation, secret change, or deployment is authorized by this roadmap alone. Obtain explicit user approval for those release actions.

## 1. Product and architecture boundaries

- One active Python Engine process with one durable SQLite database for the first Production release.
- Engine owns trading calculations, order lifecycle decisions, market execution, margin/PnL, and account-level liquidation.
- Supabase is authoritative for identities, profiles, accounts, instruments, financial mutations, balance history, and synchronized order history.
- Market data path: BiQuote → Cloudflare Price Worker / Durable Object → Engine. Do not store live prices in Supabase.
- Flutter sends trading order intents through the Cloudflare Order Worker; the Engine remains the trading authority.
- Flutter financial requests use Supabase directly. Deposits, withdrawals, and Admin balance changes must not depend on Engine availability.
- Engine SQLite is the durable operational store for account snapshots, active orders, order intake/idempotency, market Tick journal, and synchronization Outbox.
- Closed/unknown market behavior, Decimal-only arithmetic, account-wide atomic liquidation, and at-least-once/idempotent delivery are release invariants.
- No new Supabase tables/migrations without demonstrated need and explicit approval.
- Multi-Engine/horizontal scaling, distributed multi-host fencing, and Partial Close are deferred; they are not current release blockers.

## 2. Current project dashboard

| Workstream | Current state | Evidence / open item |
|---|---|---|
| Engine core trading | Implemented and automated-tested | Current feature branches add further hardening; final integrated acceptance remains |
| Supabase financial ownership | Implemented and merged | Engine PR #12 merged; financial RPCs are Supabase-owned; Flutter response contract and runtime cutover still need confirmation |
| Market open/closed protocol | Implemented and merged | Price Worker market-state/feed-status work and Engine PR #21 merged; live mixed-market and controlled reconnect evidence recorded |
| Engine account-version recovery | Implemented and hardened on stacked PR | PR #24 final head `7b56e9e0efc52a96d60b0a0431ecf180feedfc48`: 165 tests, Ruff, Mypy, and live PostgREST recovery run passed; complete persisted Order-field comparison now fails closed; Draft/open/unmerged |
| Account snapshot reconciliation | Implemented on stacked PR | PR #25: 164 tests, Ruff, Mypy passed; Draft/open/unmerged |
| Order-intent replay/idempotency | Reconciled on PR #26 | PR #26 includes per-request-ID serialization and durable ambiguous-retry behavior; 168 tests/Ruff/Mypy passed. PR #27 closed as superseded; its concurrent-success test is retained in PR #29 |
| Closed-market margin/liquidation | Implemented and CI-verified on stacked PR | PR #28 rebased onto updated PR #26; 172 tests/Ruff/Mypy passed; user approved phase on 2026-12-07; Draft/open/unmerged |
| Engine Tick journal/backpressure | Implemented and CI-verified on stacked PR | PR #29: 202 tests/Ruff/Mypy passed. Per-symbol durable journal, disconnect-to-RECOVERY_REQUIRED guard, and closed-market all-order intake gates; Draft/open/unmerged. Worker ACK/Replay still missing |
| Price Worker durable Tick delivery | Next development phase | Current Worker keeps latest-price snapshots and market state, but no durable per-Tick source sequence/epoch, ACK, replay, or gap-recovery protocol |
| Order Worker hardening | Implemented on two open PRs | PR #1 and stacked PR #2; latest PR reports 34 tests and CI green; both remain Draft/open |
| Engine deployment | Not deployed / not verified | No Production Engine HTTPS endpoint or persistent runtime acceptance evidence |
| Flutter integration | Not verified from an accessible Flutter repository | Flutter source repository was not present in the connected GitHub repositories available for this review |
| Supabase reproducibility / backup | Open | Live audit: 33 registered migrations, 17 tracked applied SQL sources, 16 original historical SQL sources missing; encrypted backup/restore drill not completed. Stale PR #10 closed without merge; regenerate only after canonical source reconciliation |
| Production end-to-end | Not started / not passed | Requires all gates below |

## 3. Completed milestones (historical, verified scope only)

- [x] Engine V3 repository foundation and core runtime structure established.
- [x] Decimal-based trading calculations, account metrics, market/pending order lifecycle, SL/TP, manual close/cancel, and order synchronization implemented with automated coverage.
- [x] Durable SQLite account/order state, intake, idempotency receipts, Outbox, and single-process locking implemented with crash-recovery coverage.
- [x] Supabase financial ownership cutover merged in Engine PR #12. Current Engine does not run a financial-event worker; `financial_events` is an internal audit/idempotency/result ledger, not an Engine-polled queue.
- [x] Engine market-state integration merged in PR #21. Feed loss invalidates session market-state assertions; mixed open/closed symbols are isolated; stale/unknown quotes are valuation-only; liquidation remains account-wide atomic.
- [x] Price Worker market-state/feed-status protocol is present on Worker main. BiQuote REST is authoritative for open/closed state; live SignalR ticks are accepted only for confirmed-open symbols.
- [x] Admin/Deputy access audit merged to main in PR #22 (`0d0c43a9fccfd2217b62c65eaf979c11ff752124`). Live catalog audit and isolated JWT/PostgREST tests passed; no schema/data mutation was part of the PR.
- [x] Engine PR #24 account-version conflict recovery implementation and live PostgREST test evidence are recorded: FIFO replay and exact request IDs are preserved; final replay validation compares every persisted Order field (including PnL, exit price, reasons, and timestamps); 165 tests, Ruff, Mypy, and live PostgREST integration passed. Final head `7b56e9e0efc52a96d60b0a0431ecf180feedfc48`; CI runs `47736121049` and `47736118172`. The PR is still unmerged.
- [x] Engine PR #25 account snapshot reconciliation implementation and CI evidence are recorded: local floating PnL/margins are preserved while remote balance/version is reconciled; 164 tests passed. The PR is still unmerged.
- [x] Engine PR #26 incorporates PR #27's per-request-ID concurrency protection: same-ID deliveries serialize, ambiguous registration retries safely, distinct request IDs remain independent. PR #27 was closed as superseded; its concurrent-success regression test is retained downstream.
- [x] Engine PR #28 closed-market accounting/liquidation implementation and CI evidence are recorded: 172 tests passed. The PR is still unmerged.
- [x] Engine PR #29 durable per-symbol Tick journal/backpressure implementation and final PR CI evidence are recorded: 202 tests, Ruff, and Mypy passed. It fails closed after disconnect when local Tick/order history exists; a reconnect/latest quote cannot clear recovery. It also rejects new orders of every type while closed and defers pre-accepted requests without consuming attempts. The PR is still unmerged.
- [x] PR #23 branch contains the corrected `account_version` contract, but is still open and unmerged. After PR #22 merged, GitHub reports the PR branch as diverged from `main` and not mergeable; it must be rebased/reconciled and re-tested before merge.
- [x] PR #10 stale schema snapshot closed without merge; its CI was `action_required` and its snapshot did not match the later live policy inventory. A fresh snapshot is still required after canonical migration/source reconciliation.
- [x] Order Worker PR #1/#2 code hardening and automated CI evidence are recorded. The PRs are still unmerged and have not been live-configured or deployed by this work.

## 4. Immediate next phase — reconcile and close the Engine PR stack

**Status: [x] Critical-path implementation and CI review completed on stacked branches; merge approval remains a separate user-controlled gate.**

### 4.1 Review the stacked implementation

Required dependency order:
1. [x] PR #24 — Outbox account-version conflict recovery; complete persisted-order-state comparison hardened; 165 tests and live PostgREST recovery evidence.
2. [x] PR #25 — account snapshot reconciliation; 164 tests.
3. [x] PR #26 — durable order-intent replay/idempotency plus PR #27 concurrency behavior; 168 tests.
4. [x] PR #28 — closed-market margin/liquidation; 172 tests; user-approved phase.
5. [x] PR #29 — durable per-symbol Tick processing and continuity/closed-market gates; 202 tests.

For each PR:
- [ ] Re-read the complete diff against its intended parent, not only the PR description.
- [ ] Check that tests cover the stated behavior and that CI evidence belongs to the exact final head.
- [ ] Check docs and dependency/base branches.
- [ ] Confirm no accidental Supabase schema, Worker, deployment, or out-of-scope changes.
- [ ] Record review outcome and exact SHA here.

### 4.2 Resolve overlapping PR #27

- [x] Compared PR #27 with PR #26 and identified the unique same-ID serialization guarantee.
- [x] Integrated a per-request-ID lock into PR #26 around receipt creation and Supabase reservation; unrelated request IDs remain independent.
- [x] Preserved exact replay, ambiguous registration retry, changed-payload 409, distinct intentional IDs, and concurrent-success/failure regression tests in the final stack.
- [x] Closed PR #27 as superseded without merging duplicate code.

### 4.3 Reconcile independent Engine PRs

- [x] PR #22 — reviewed, CI verified, and merged to `main` as `0d0c43a9fccfd2217b62c65eaf979c11ff752124`.
- [x] PR #23 — reviewed the live Supabase/Engine contract documentation and corrected `account_version` semantics. [ ] Merge blocked: branch diverged after PR #22 merge; rebase/reconcile and rerun CI before merging.
- [x] PR #10 — closed without merge as stale/superseded; its snapshot had 7 policy definitions and no management-viewer helper versus the later live audit's 14 policies and helper. Regenerate after source reconciliation.
- [ ] Reconcile `docs/FINAL_ENGINE_AUDIT_PLAN.md`, `docs/PROJECT_ROADMAP.md`, `docs/IMPLEMENTATION_STATUS.md`, `docs/SUPABASE_APPLIED_STATE.md`, and `docs/SUPABASE_CONTRACT.md` so they describe one current architecture and do not preserve obsolete financial-queue or old tick-queue claims as current facts.

**Review exit criteria met on feature branches:** the #24→#25→#26→#28→#29 stack is rebased, critical-path tests/CI pass on each reviewed head, PR #27 is superseded, and the roadmap records the remaining gates. The #24→#25→#26→#28→#29 stack is still Draft/open/unmerged. PR #24 reports `mergeable=false` after the independent PR #22 merge and must be reconciled with current `main` before any stack merge. PR #30 is an additional integration PR; its latest recorded CI run `47745794630` failed, so it is not complete. Do not merge any unverified PR or deploy.

## 5. Price Worker — durable Tick delivery protocol

**Status: [ ] Worker-side implementation is on Draft PR #4; Engine integration and end-to-end acceptance remain open.**

- Worker repository: `heydarlouam/trustmoney-price-feed`.
- PR #4: [feat: durable Tick delivery protocol](https://github.com/heydarlouam/trustmoney-price-feed/pull/4), Draft/open/unmerged/undeployed.
- Code head: `2579728109eaa73dabaa3f0aea3b66cceb140a01`.
- Documentation head: `cfde7720997184423b123bcb4971500892940e88`.
- CI: run [47738628475](https://github.com/heydarlouam/trustmoney-price-feed/actions/runs/47738628475) and final documentation-head run [47738853590](https://github.com/heydarlouam/trustmoney-price-feed/actions/runs/47738853590) passed **39 tests**, TypeScript checks, and Wrangler deploy dry-run.
- The 39 tests exercise the Node SQLite adapter with the same journal schema/transaction semantics. They are not live Cloudflare Durable Object acceptance tests.
- No Cloudflare deployment, production secret change, or live Worker configuration change has been made.

### Worker-side implementation verified on PR #4

- [x] Generate a stable Worker event ID for each accepted Tick.
- [x] Maintain a monotonically increasing sequence independently for each symbol.
- [x] Persist a stream/session epoch so Worker restart or upstream-session replacement is detectable.
- [x] Append the complete Tick payload and sequence atomically to Durable Object SQLite before delivery.
- [x] Enforce a configurable high retention ceiling per symbol and fail closed when it is reached.
- [x] Enforce contiguous per-symbol ACKs; duplicate ACKs are idempotent and invalid/missing event identities persist recovery.
- [x] Retain unacknowledged events across Engine disconnect and Worker Durable Object restart.
- [x] Reconcile Engine durable cursors and use a per-symbol high-watermark for replay-to-live handoff.
- [x] Use a bounded per-symbol in-flight window; a backlog or retention failure in one symbol does not stop healthy lanes.
- [x] Detect cursor rollback/ahead, missing retention, durable-write failure, malformed upstream frames, and malformed quote data.
- [x] Keep latest-price snapshots separate from executable Tick delivery; snapshots never advance ACK cursors or clear recovery.
- [x] Require a minimum-32-character `PRICE_FEED_TOKEN` on the single-Engine `/ws` endpoint; fail closed if missing or invalid.
- [x] Expose stream epoch, per-symbol sequence/ACK cursors, queue depth, Engine resume state, and recovery state through health.
- [x] Document protocol v1, ACK/replay rules, recovery states, limits, and operational constraints.

### Cross-service items still open

- [ ] Upgrade Engine V3 PriceFeedClient to authenticate with the Worker token and implement protocol v1.
- [ ] Persist Worker event ID, source sequence, and stream epoch atomically with the Engine SQLite Tick journal.
- [ ] ACK only after the Engine SQLite append commits; deduplicate replay by event ID/epoch/sequence.
- [ ] Handle `resume_required` on an existing Engine connection and resend durable per-symbol cursors.
- [ ] Verify replayed Ticks are appended/recovered without re-executing already committed trading effects.
- [ ] Define and review the explicit recovery-clear procedure. No automatic/force-clear endpoint exists; recovery must not be cleared by reconnect or a latest quote.
- [ ] Run real Cloudflare Durable Object acceptance for restart, disconnect, ACK loss, replay, retention exhaustion, storage failure, and replay/live race.
- [ ] Confirm whether Flutter connects directly to the Price Worker `/ws`. PR #4 now makes `/ws` an authenticated single-Engine endpoint; if Flutter needs direct prices, define a separate compatible read-only contract before merge/deploy.
- [ ] Complete live seven-symbol readiness and end-to-end acceptance after Engine integration.

**Exit criteria:** not met. PR #4 is implementation on an open branch, not merged or deployed. End-to-end Engine ACK/replay and live Durable Object acceptance are still required.

## 6. Engine — integrate and accept the durable feed

**Status: [ ] Pending Price Worker protocol.**

- [ ] Add/verify Engine handling for source event ID, stream epoch, and per-symbol source sequence.
- [ ] Persist upstream identity and continuity state atomically with the local Tick journal.
- [ ] ACK only after the SQLite transaction commits.
- [ ] Deduplicate replayed events without reapplying trading/account effects.
- [ ] Resume from durable cursors after Engine restart.
- [ ] Detect sequence gaps, epoch changes, stale replay, and Worker retention gaps.
- [ ] Keep symbol-level `RECOVERY_REQUIRED` until the missing range is proven/recovered.
- [ ] Preserve the existing seven independent consumers and same-symbol Intake ordering.
- [ ] Verify coherent quote cuts before account-wide liquidation; defer liquidation if any required open-symbol lane is not coherent.
- [ ] Verify closed-market retained-quote valuation/liquidation provenance remains correct after replay.
- [ ] Run a live/pre-production seven-symbol test with all required symbols fresh simultaneously for at least 30 continuous seconds on a working market day.
- [ ] Run controlled Worker/Engine disconnect and restart acceptance using a dedicated test secret; do not interrupt the live Production feed for testing.

**Exit criteria:** Engine and Worker protocol tests pass together; recovery semantics are documented; seven-symbol readiness and market-state behavior are verified end-to-end.

## 7. Engine — final trading correctness and resilience acceptance

**Status: [ ] Partially covered; remaining release tests are open.**

### Trading correctness
- [ ] Complete instrument-specific min/max/step/precision decision tables for all seven instruments.
- [ ] Complete malformed and boundary payload tests at API, Engine, and Supabase contract boundaries.
- [ ] Add deterministic pending-fill versus SL/TP modification race tests.
- [ ] Verify Supabase constraints/RPC guards and Engine validation reject the same invalid terms.
- [ ] Add/verify a comparison test preventing drift between the seven Supabase instrument definitions and Engine static definitions.
- [ ] Verify all order types, retries, rejection, cancellation, modification, close, SL/TP, pending fill, and liquidation against the approved rules.
- [ ] Verify order history remains in Supabase and local terminal operational rows are removed only after confirmed synchronization.

### Failure and recovery
- [ ] Inject Supabase timeout, disconnect, latency, rate limit, 5xx, and recovery while Intake and Outbox work are pending.
- [ ] Test ambiguous HTTP outcomes without changing request IDs or payloads.
- [ ] Test account balance/version changes racing queued order synchronization and liquidation.
- [ ] Test Engine process crash at each durable boundary: Intake commit, account commit, Outbox commit, remote ACK, Tick journal commit, processed cursor advance.
- [ ] Test SQLite integrity, WAL recovery, backup, restore to a separate environment, and reconciliation against Supabase.
- [ ] Verify single-process lock prevents two Engine processes from opening the same operational database.
- [ ] Run sustained mixed-load/soak with concurrent accounts, orders, market Ticks, Outbox sync, and external financial balance changes.
- [ ] Perform near-Production capacity testing only after correctness and durable replay gates close; do not invent a safe capacity number before measurement.

### Observability and operations
- [ ] Define metrics for per-symbol Tick lag, journal depth/age, replay, ACK cursor, retries, backpressure, recovery-required state, Intake/Outbox depth, and account reconciliation.
- [ ] Add structured logs with correlation IDs and strict secret/credential/user-data redaction.
- [ ] Define alerts and operator runbooks for feed loss, sequence gaps, storage pressure, Outbox stalls, account reconciliation failure, and liquidation deferral.
- [ ] Complete final security review of API authentication, worker token, Supabase RPC privileges, SQLite file permissions, and secret handling.

## 8. Engine deployment — one durable instance

**Status: [ ] Not deployed / not verified.**

- [ ] Select and provision the single Engine runtime host.
- [ ] Provide persistent disk for SQLite; validate WAL and synchronous durability settings on the actual filesystem.
- [ ] Configure process supervision, automatic restart, graceful shutdown, and startup recovery.
- [ ] Configure HTTPS and a private/restricted origin for Worker-to-Engine traffic.
- [ ] Enforce Cloudflare Access or mTLS at Engine ingress; `X-Worker-Token` alone is application authentication, not network isolation.
- [ ] Configure a strong Engine worker token (minimum 32 characters) using secrets only; never commit it.
- [ ] Configure environment variables, database path, health/readiness endpoints, and safe production defaults.
- [ ] Verify exactly one Engine process is active for the SQLite database.
- [ ] Verify disk capacity, permissions, backup cadence, restore procedure, and alerting.
- [ ] Run deployment smoke, restart, disk persistence, HTTPS, ingress-denial, and health/readiness tests.
- [ ] Confirm the old Engine runtime is stopped and cannot concurrently process the same accounts/orders.

**Exit criteria:** one supervised Engine is reachable only through the approved private gateway, has durable storage and tested recovery, and reports ready only when its required dependencies and market-data state are ready.

## 9. Cloudflare Order Worker — finish and live-verify

**Status: [ ] Code hardening is on open Draft PRs; no merge/deployment/live acceptance is complete.**

Repositories/PRs:
- Order Worker PR #1: `preproduction-hardening` → `main`.
- Order Worker PR #2: `operational-security-hardening` → PR #1 branch.
- PR #2 records 34 passing tests, TypeScript, Wrangler dry-run/DO migration validation, and dependency audit; both PRs remain open/Draft.

Tasks:
- [ ] Review PR #1 and PR #2 diffs, dependency chain, tests, and current README/configuration for stale descriptions.
- [ ] Confirm the Worker accepts only `place_order`, `modify_order`, `cancel_order`, and `close_order`; it must never handle deposits/withdrawals.
- [ ] Confirm Supabase JWT verification uses the current ES256/JWKS contract, with correct issuer/audience/expiry and bounded JWKS behavior.
- [ ] Confirm identity is derived only from JWT `sub`; Worker does not own account state or trading decisions.
- [ ] Confirm per-user atomic Durable Object rate limiting is mandatory and fail-closed in Production.
- [ ] Confirm request-body and upstream response limits, redirect rejection, HTTPS config, mandatory `APP_ENV`, minimum worker-token length, and safe structured logging.
- [ ] Merge only after explicit review/approval and green CI on the final branch.
- [ ] Configure real `ENGINE_BASE_URL`, `SUPABASE_URL`, exact allowed origins, and Production `APP_ENV`.
- [ ] Configure `ENGINE_WORKER_TOKEN` securely in Cloudflare and Engine; verify rotation procedure.
- [ ] Verify the actual Durable Object binding and namespace migration in the Cloudflare account.
- [ ] Verify Engine ingress is private and Cloudflare Access/mTLS is enforced.
- [ ] Live-test rate limit: 20 allowed requests per user per 10-second window, the next request receives 429, the window resets, and users are isolated.
- [ ] Live-test valid/invalid JWT, CORS, payload bounds, timeout, redirect, Engine unavailable, and safe unknown-outcome behavior.
- [ ] Run real place/modify/cancel/close flows against the deployed pre-production Engine.
- [ ] Add/verify operational logging, alerts, secret rotation, and incident runbook.

**Boundary:** this Worker is an order-intent gateway only. It is not the deposits/withdrawals gateway and does not perform trading calculations.

## 10. Flutter integration acceptance

**Status: [ ] Not verified from source in the connected GitHub repositories.**

Price-feed compatibility check: confirm whether Flutter consumes the Price Worker WebSocket directly. The current Price Worker PR #4 reserves authenticated `/ws` for one Engine consumer; do not merge/deploy until the Flutter consumption path is verified or a separate read-only endpoint is agreed.

The Flutter repository was not among the three repositories accessible during this review. These are required integration checks and must be verified against the actual Flutter source before release:

- [ ] All trading order intents use Order Worker; Flutter never calls the Engine internal API directly.
- [ ] Each intentional new order/action receives a unique `request_id`.
- [ ] A network retry reuses the same `request_id` and exact payload; a genuinely new identical order uses a new ID.
- [ ] Flutter interprets HTTP 202 as accepted for processing, not as filled/executed.
- [ ] Flutter handles 401/403/409/422/429/5xx and uncertain outcomes without creating accidental duplicate orders.
- [ ] Flutter refreshes order state/history from the agreed Supabase read path and does not treat Worker acceptance as final order state.
- [ ] Deposit/withdrawal and Admin financial operations call Supabase RPCs directly.
- [ ] Flutter consumes synchronous financial RPC response fields and does not wait for an Engine financial-event worker.
- [ ] Verify user-facing behavior for a market-closed symbol, feed unavailable, backpressure, and recovery-required response.
- [ ] Run mobile/web integration tests against the final pre-production Worker, Engine, and Supabase contracts.

## 11. Supabase — contract, security, reproducibility, backup

**Status: [ ] Documentation/security/backup release gates remain. No schema change is authorized by this checklist.**

### Contract and open PRs
- [ ] Review and reconcile Engine PR #23 (live Supabase/Engine contract audit) before merge.
- [ ] Review PR #22 Admin/Deputy read-only audit before merge.
- [ ] Review PR #10 schema snapshot against the latest live inventory; do not merge a stale snapshot.
- [ ] Confirm financial ownership remains Supabase-side and that Engine has no financial-event worker.
- [ ] Confirm the current Engine service-role RPC surface and role restrictions match the live contract.
- [ ] Keep `financial_events` as audit/idempotency/result ledger unless a separately approved architecture change says otherwise.
- [ ] Preserve Admin mutation permissions and Deputy global read-only scope.

### Migration reproducibility
- [ ] Reconcile the live migration inventory with the repository. The latest documented live audit reports 33 registered migrations, 17 tracked applied SQL sources, and 16 original historical SQL sources missing.
- [ ] Recover the 16 missing historical SQL files verbatim from an authoritative source, if available; do not reconstruct or invent migration SQL.
- [ ] If exact recovery is impossible, propose a clearly labelled canonical schema baseline and prove a clean isolated rebuild from it before adopting it.
- [ ] Verify schema snapshot, migration history, functions, triggers, constraints, indexes, policies, and grants agree.
- [ ] Do not reset Production data or rewrite migration history as a shortcut.

### Security
- [ ] Re-run the read-only RLS/ACL audit and JWT/PostgREST tests after final approved changes.
- [ ] Recheck the four documented multiple-permissive-SELECT-policy performance warnings on profiles, trading_accounts, orders, and balance_history; do not change policies unless effective row scopes remain identical.
- [ ] Verify Auth Leaked Password Protection setting and enable it if still disabled.
- [ ] Verify service-role and database credentials are never exposed to Flutter, Worker responses, logs, or repository files.

### Backup and restore
- [ ] Configure GitHub Actions secret `SUPABASE_DB_URL` for the approved project only.
- [ ] Configure `BACKUP_ENCRYPTION_PASSPHRASE` with a strong unique secret (at least 32 random bytes), stored separately and never committed.
- [ ] Run the manual encrypted backup workflow and retain the encrypted artifact plus checksum securely.
- [ ] Perform a real restore drill into a separate disposable PostgreSQL/Supabase environment.
- [ ] Verify restored schema, functions, triggers, policies, grants, and representative consistency checks.
- [ ] Document recovery time, operator steps, and secure passphrase custody.

**Safety restriction:** do not use the unrelated `tmtrustmoney_db` project. Any live database action must target only the explicitly approved `trustmoney_tm` project and must be separately authorized.

## 12. Full pre-production end-to-end release gate

**Status: [ ] Not passed.**

Run only after the relevant component gates above are closed:

- [ ] Provision isolated pre-production configuration and credentials.
- [ ] Confirm seven-symbol market-state and fresh-quote readiness for at least 30 continuous seconds on a working market day.
- [ ] Exercise market and pending orders, modification, cancel, close, SL/TP, insufficient margin, and liquidation.
- [ ] Exercise mixed open/closed/unknown symbols and first-fresh-price reopen behavior.
- [ ] Exercise Tick replay, Worker/Engine restarts, duplicate events, retention gaps, and per-symbol recovery.
- [ ] Exercise Supabase financial operations while Engine is offline; verify trading account reconciliation after balance/version changes.
- [ ] Exercise Outbox account-version conflicts and safe recovery under external balance mutations.
- [ ] Exercise Order Worker authentication, rate limiting, origin isolation, request IDs, and all four order operations.
- [ ] Exercise Flutter response handling and order/financial history refresh.
- [ ] Exercise Engine disk restart, SQLite restore, backup verification, and single-process fencing.
- [ ] Run sustained mixed-load and near-Production capacity tests; record measured throughput, latency, queue age, recovery time, and resource headroom.
- [ ] Verify alerts, dashboards, runbooks, secret rotation, and incident response.
- [ ] Confirm no unresolved Critical/High security or correctness findings.
- [ ] Publish a signed-off pre-production report with exact commits, CI runs, test evidence, and known limitations.

## 13. Production go/no-go

**Status: [ ] Not authorized / not ready.**

Production release may proceed only when:
- [ ] All required Engine PRs are reviewed and integrated.
- [ ] Price Worker ↔ Engine durable ACK/replay/recovery protocol is proven.
- [ ] Engine correctness, failure recovery, backup/restore, and measured capacity gates pass.
- [ ] Engine is deployed as one durable, supervised, private HTTPS service.
- [ ] Order Worker is merged, securely configured, live-tested, and connected to the Engine.
- [ ] Flutter order and financial contracts are verified against actual app code.
- [ ] Supabase contract, RLS, migration reproducibility, leaked-password protection, and encrypted backup/restore gates pass.
- [ ] Full pre-production E2E report is accepted.
- [ ] User explicitly approves Production deployment.

No automatic deployment, merge, or Production switch is implied by completion of this checklist.

## 14. Explicitly deferred

- [ ] Multi-Engine routing, horizontal scaling, and load-aware Worker fan-out.
- [ ] Multi-host distributed fencing.
- [ ] Partial Close.
- [ ] Any new Supabase table or migration without proven need and explicit approval.
- [ ] Production rollout before all release gates and explicit approval.

## 15. Update log

| Date | Update | Evidence | Next step |
|---|---|---|---|
| 2026-12-07 | Engine critical-path branches reviewed and updated: PR #26 absorbs PR #27; PR #28 and #29 rebased; closed-market pending gate and disconnect continuity guard added. PR #27 closed as superseded. PR #22 event-table docs corrected; PR #23 account-version contract corrected; PR #10 marked stale. PR #24 recovery comparator hardened to validate every persisted Order field. | PR #24 final head `7b56e9e0efc52a96d60b0a0431ecf180feedfc48`: 165 tests, Ruff, Mypy, live PostgREST recovery; #25: 164 tests; #26: 168 tests; #28: 172 tests; #29: 202 tests. No merge/deploy. | Begin Price Worker durable Tick ID/sequence/epoch, persistence, ACK, replay, and gap-recovery phase. |
| 2026-12-07 | Began Price Worker durable Tick protocol on Draft PR #4. Worker-side SQLite journal, per-symbol sequence/epoch, contiguous ACK/replay/high-watermark, fail-closed recovery, token auth, health metrics, and docs implemented. | Code head `2579728109eaa73dabaa3f0aea3b66cceb140a01`; 39 tests, TypeScript, Wrangler dry-run passed; no deployment. | Upgrade Engine PriceFeedClient and run end-to-end Durable Object acceptance; confirm Flutter WebSocket consumer compatibility. |
| 2026-12-07 | Repository cleanup: Engine PR #22 merged to `main` after green Engine CI and Supabase JWT/PostgREST integration tests; PR #10 closed without merge as stale and CI `action_required`. PR #23 now diverges from main and needs rebase; Engine PR #30 integration CI failed and remains open. | PR #22 merge `0d0c43a9fccfd2217b62c65eaf979c11ff752124`; PR #10 closed; PR #23 compare status `diverged` (25 ahead / 6 behind); PR #30 CI run `47745794630` failed. No deployment. | Reconcile PR #23 and PR #24 with current main; fix PR #30 CI before considering any merge. Archive/delete obsolete branch refs after safe verification (not available through the current GitHub actions). |


---

# 16. نقشه اجرایی اختصاصی برنچ `production-readiness`

> این بخش در تاریخ 2026-12-07 به سند Master اضافه شده و وضعیت فعلی برنچ Engine را مبنا قرار می‌دهد. اگر با بخش‌های تاریخی بالاتر تناقضی وجود داشت، وضعیت Commitها و PRهای ثبت‌شده در این بخش و وضعیت زنده GitHub ملاک بازبینی بعدی است. این نقشه به‌معنی تأیید Production نیست.

## 16.1 وضعیت واقعی برنچ مبنا

- برنچ هدف تمام کارهای Engine: `production-readiness`.
- برنچ `main` نباید در اجرای این نقشه تغییر کند.
- PRهای #24، #25، #26، #28 و #29 در `production-readiness` ادغام شده‌اند.
- CI روی Head هر پنج PR موفق گزارش شده است؛ CI مستقل روی Commit نهایی یکپارچه برنچ باید جداگانه اجرا و ثبت شود.
- PR #30 با عنوان ادغام پروتکل Price Worker v1 روی همین Base قرار دارد، Draft و باز است؛ CI گزارش‌شده آن روی Head موفق بوده، اما پذیرش زنده Cloudflare Durable Object ↔ Engine انجام نشده است. تا پایان پذیرش زنده Merge نشود.
- PR #23 مستنداتی روی Base قدیمی قرار دارد؛ بعضی اطلاعات آن پس از ادغام #24 تا #29 قدیمی شده‌اند. فقط پس از تطبیق محتوا با کد فعلی، بخش‌های درست آن منتقل شوند.
- Price Worker PR #4 در مخزن جداگانه Draft است؛ تست‌های Node/TypeScript/Wrangler آن جای تست واقعی Durable Object را نمی‌گیرند.
- Order Worker PRهای کد در مخزن جداگانه CI موفق دارند، اما Runtime واقعی، تنظیمات Production و اتصال زنده به Engine هنوز پذیرش نشده‌اند.
- هیچ‌یک از موارد بالا مجوز Deploy، تغییر Secret یا تغییر Supabase نیست.

## 16.2 فاز صفر — تثبیت مبنا و صحت‌سنجی نقشه

- [ ] HEAD دقیق `production-readiness` در شروع هر فاز ثبت شود.
- [ ] اطمینان حاصل شود تمام تغییرات Engine فقط روی همین برنچ هستند.
- [ ] تأیید شود `main` هیچ Commit جدیدی از اجرای این برنامه دریافت نکرده است.
- [ ] وضعیت PRهای #23 و #30 و PR #4 در Price Worker پیش از هر اقدام دوباره از GitHub خوانده شود.
- [ ] فهرست Workflowها، Triggerها و Branch Protectionهای مؤثر استخراج شود.
- [ ] برای CI یکپارچه، روش مجاز اجرای Workflow روی HEAD برنچ مشخص شود؛ اگر Workflow قابل Dispatch نیست، یک PR/تغییر بی‌اثر صرفاً برای تحریک CI ساخته نشود.
- [ ] تمام ادعاهای Done در اسناد فعلی با Commit، تست یا خروجی قابل بررسی تطبیق داده شوند.
- [ ] تفاوت تست Unit، Integration با Mock، PostgREST واقعی، Runtime واقعی Cloudflare و End-to-End روشن و در گزارش‌ها حفظ شود.

**خروجی فاز:** گزارش Baseline با SHA، وضعیت PRها، CIهای قابل استناد، محدودیت‌های ابزار و فهرست اختلافات مستندات.

## 16.3 فاز یک — CI یکپارچه و کیفیت کد Engine

- [ ] اجرای کامل تست‌ها روی HEAD نهایی برنچ.
- [ ] اجرای Ruff و رفع تمام خطاها؛ هشدارهای موجه نیز مستند شوند.
- [ ] اجرای Mypy و رفع خطاهای Type/Contract.
- [ ] بررسی تست‌های Skip، xfail و تست‌های وابسته به سرویس خارجی.
- [ ] بررسی Workflowهای Supabase/PostgREST؛ موفقیت یا Skip شدن آن‌ها جداگانه گزارش شود.
- [ ] نصب وابستگی‌ها از محیط تمیز با نسخه Python پشتیبانی‌شده.
- [ ] بررسی Lockfile و تکرارپذیری نصب.
- [ ] اجرای تست بدون Secret واقعی و مشخص‌کردن تست‌هایی که به محیط اختصاصی نیاز دارند.
- [ ] بررسی هشدار Starlette/httpx و سایر Deprecationها و ثبت موعد رفع.
- [ ] بررسی وابستگی‌های آسیب‌پذیر و مجوزهای آن‌ها.
- [ ] گزارش Coverage برای ماژول‌های مالی، سفارش، Tick، SQLite، Outbox و API تهیه شود.
- [ ] تست‌های حیاتی صرفاً Mock از تست‌های واقعی جدا و کمبودهای آن‌ها ثبت شوند.

**معیار بستن:** تمام Quality Gateهای تعریف‌شده روی HEAD همین برنچ سبز باشند؛ تست‌های Skip و وابستگی‌های محیطی بدون توضیح باقی نمانند.

## 16.4 فاز دو — محاسبات مالی و Instrument Contract

- [ ] تمام مسیرهای محاسباتی با Decimal بررسی شوند؛ تبدیل float در مرز ورودی/خروجی فقط با قاعده صریح مجاز باشد.
- [ ] تعریف هفت Instrument در Engine با منبع مرجع Supabase مقایسه شود.
- [ ] contract_size، precision، min_size، max_size و step_size برای هر هفت نماد در یک جدول تست مستقل ثبت شوند.
- [ ] حجم کمتر از حداقل، بیشتر از حداکثر، خارج از گام و دارای تعداد اعشار نامعتبر رد شود.
- [ ] Buy Market از Ask و Sell Market از Bid استفاده کند.
- [ ] بستن Buy با Bid و بستن Sell با Ask انجام شود.
- [ ] فرمول PnL خرید و فروش با محاسبه مستقل تست شود.
- [ ] فرمول Margin و Leverage از Snapshot حساب خوانده شود و با مقدار ثابت یا پیش‌فرض ناخواسته جایگزین نشود.
- [ ] Commission با فرمول مصوب `(size / step_size) * 0.40` تست شود.
- [ ] Equity، Free Margin و Margin Level با فرمول‌های مصوب تطبیق داده شوند.
- [ ] حالت used_margin صفر، equity منفی، مقدار صفر، مقدار بسیار بزرگ و rounding مرزی تست شود.
- [ ] NaN، Infinity، overflow، Decimal نامعتبر و داده ناقص Fail Closed شوند.
- [ ] بعد از هر عملیات، Snapshot محاسبه‌شده با محاسبه مستقل تستی مقایسه شود.
- [ ] هیچ تغییر در فرمول معاملاتی بدون ثبت تصمیم محصول وارد کد نشود.

**معیار بستن:** تمام جدول‌های مرزی برای هفت نماد سبز و خروجی Engine با محاسبه مستقل برابر باشد.

## 16.5 فاز سه — چرخه سفارش و Idempotency

- [ ] Market، Limit و Stop از ثبت تا terminal state پوشش تستی کامل داشته باشند.
- [ ] Trigger چهار نوع Pending دقیقاً مطابق Bid/Ask و جهت سفارش باشد.
- [ ] SL پیش از TP در برخورد هم‌زمان بررسی شود.
- [ ] اصلاح SL/TP، Cancel، Close، Rejection و Pending Fill پوشش داده شوند.
- [ ] وضعیت‌های pending/open/closed/cancelled/rejected تنها از انتقال‌های مجاز عبور کنند.
- [ ] درخواست جدید با request_id یکتا ثبت شود.
- [ ] Retry همان درخواست با همان request_id و Payload دقیق، نتیجه اصلی را Replay کند.
- [ ] استفاده از همان request_id با Payload متفاوت رد شود.
- [ ] چند درخواست مستقل و هم‌زمان برای یک حساب یا یک نماد به‌اشتباه Duplicate نشوند.
- [ ] درخواست‌های هم‌زمان با request_id یکسان فقط یک اثر داشته باشند.
- [ ] Race بین Pending Fill و Cancel/Close/Modify/SL/TP تست شود.
- [ ] Lookup رسید پایدار درخواست قبل از Precheckهایی که ممکن است با تغییر Market State نتیجه Replay را عوض کنند، بررسی شود.
- [ ] نتیجه نامعلوم Worker پس از timeout با Retry خودکار Worker تکرار نشود؛ کلاینت فقط با همان request_id و Payload مجاز به Retry باشد.
- [ ] Crash بین پذیرش درخواست، ثبت Receipt، ثبت سفارش و Sync به Supabase تست شود.
- [ ] تاریخچه terminal در Supabase باقی بماند؛ حذف از SQLite عملیاتی فقط پس از تأیید Sync نهایی انجام شود.
- [ ] metadata لازم برای audit، tombstone و dedupe بعد از پاک‌سازی operational row باقی بماند.

**معیار بستن:** تمام درخواست‌ها نتیجه پایدار و قابل Replay داشته باشند و هیچ Race یا Retry باعث اجرای دوباره نشود.

## 16.6 فاز چهار — Market State، بازار بسته و Liquidation

- [ ] بازار بسته سفارش جدید نپذیرد.
- [ ] پوزیشن باز در بازار بسته Freeze شود و Used Margin حفظ شود.
- [ ] Pending Order در بازار بسته باقی بماند و Pending Margin حفظ شود.
- [ ] Cancel/Close/Modify عادی روی نماد بسته متوقف شود.
- [ ] درخواست پذیرفته‌شده پیش از بسته‌شدن که بعد از بسته‌شدن نوبت پردازش آن رسیده، بدون مصرف Attempt به حالت Deferred برود.
- [ ] بعد از بازگشایی، Deferred طبق ترتیب و قواعد عادی پردازش شود.
- [ ] وضعیت UNKNOWN، stale و disconnected به اجرای معامله منجر نشود.
- [ ] آخرین Quote معتبر برای نماد بسته فقط در سناریوی مجاز، با provenance و زمان دریافت ثبت‌شده استفاده شود.
- [ ] SL/TP و Pending trigger روی نماد بسته اجرا نشوند.
- [ ] Liquidation حساب چندنمادی اتمیک باقی بماند.
- [ ] Liquidation روی نماد باز نیازمند Quote زنده و coherent باشد.
- [ ] اگر نماد باز Quote معتبر ندارد، Liquidation ناقص یا با قیمت تخمینی انجام نشود.
- [ ] خطای میانه Liquidation باعث وضعیت نیمه‌کاره یا بستن بخشی از حساب نشود.
- [ ] اجرای هم‌زمان Liquidation برای یک حساب idempotent باشد.
- [ ] Restart در وضعیت liquidating بازیابی امن داشته باشد.
- [ ] Unliquidate فقط با نقش مجاز، وضعیت liquidated و نبود سفارش فعال انجام شود.

**معیار بستن:** هیچ معامله روی نماد بسته/نامشخص یا Quote نامعتبر اجرا نشود و Liquidation حساب یا کامل و قابل Audit باشد یا امن متوقف شود.

## 16.7 فاز پنج — Tick Journal و Backpressure داخل Engine

- [ ] Journal به‌صورت پایدار و به تفکیک نماد باشد.
- [ ] پردازش نمادها تا حد ممکن مستقل بماند.
- [ ] Backlog یک نماد باعث توقف نمادهای سالم نشود.
- [ ] Queue depth، age، lag و وضعیت Recovery به تفکیک نماد قابل مشاهده باشد.
- [ ] Tick تکراری idempotent پردازش شود.
- [ ] Sequence ordering و gap detection بررسی شود.
- [ ] Tick قبل از ACK/تأیید مصرف در SQLite ثبت پایدار شود.
- [ ] در Backpressure، سفارش جدید، Pending trigger، SL/TP و mutation عادی روی نماد آسیب‌دیده مطابق سیاست Freeze شوند.
- [ ] تصمیم Liquidation فقط از Quote Cut منسجم گرفته شود.
- [ ] reconnect یا آخرین Quote به‌تنهایی Recovery را پاک نکند.
- [ ] Restart Engine در زمان backlog و recovery تست شود.
- [ ] رشد Queue و فایل SQLite محدود و قابل پایش باشد.

**معیار بستن:** در Tick loss، gap یا backlog، نماد آسیب‌دیده Fail Closed بماند و نمادهای سالم مستقل ادامه دهند.

## 16.8 فاز شش — تکمیل پروتکل Price Worker v1 و پذیرش زنده

**وابستگی‌ها:** Engine PR #30 و Price Worker PR #4.

- [ ] SHA و وضعیت هر دو PR قبل از شروع دوباره بررسی شود.
- [ ] نام و ساختار پیام‌های handshake، resume، replay، ACK، replay_complete، resume_required و recovery_required دقیقاً تطبیق داده شود.
- [ ] Bearer Token احراز هویت شود و Token نامعتبر/غایب رد شود.
- [ ] service identity، provider و protocol version بررسی شوند.
- [ ] برای هر نماد cursor شامل stream epoch و sequence از SQLite خوانده شود.
- [ ] Event ID، epoch، sequence و payload در یک تراکنش پایدار ثبت شوند.
- [ ] ACK فقط پس از Commit موفق SQLite صادر شود.
- [ ] Duplicate دقیق بی‌اثر باشد؛ Event ID یکسان با Payload متفاوت Fail Closed شود.
- [ ] Sequence gap، epoch change، cursor rollback/ahead و retention gap تشخیص داده شوند.
- [ ] Replay تا high watermark و handoff به live بدون شکاف یا reorder تست شود.
- [ ] از دست رفتن ACK و ارسال دوباره event تست شود.
- [ ] Restart Engine و حفظ cursor تست شود.
- [ ] Restart واقعی Cloudflare Durable Object و حفظ Journal تست شود.
- [ ] قطع BiQuote upstream و وضعیت هر هفت نماد بررسی شود.
- [ ] خطای SQLite/Durable Object و failure هنگام نوشتن Recovery Marker تست شود.
- [ ] Recovery Required با آخرین Quote یا reconnect پاک نشود.
- [ ] روش recovery-clear دستی، Auditشده و دارای کنترل اپراتور طراحی شود؛ تا قبل از تعریف روش معتبر، recovery به‌صورت خودکار پاک نشود.
- [ ] fault یک نماد از fault مشترک upstream تفکیک شود؛ shared SignalR interruption همه laneهای متاثر را Recovery Required کند.
- [ ] یک نماد معیوب به‌تنهایی نمادهای سالم را متوقف نکند.
- [ ] در محیط واقعی Cloudflare، ACK loss، replay، retention gap، storage failure، restart و replay/live race آزمایش شوند.
- [ ] هفت نماد در بازار باز حداقل ۳۰ دقیقه Fresh و READY باقی بمانند.
- [ ] شواهد cursor، ACK، sequence، health و recovery ذخیره شود.
- [ ] Flutter مشخص شود آیا مصرف‌کننده مستقیم WebSocket است؛ اگر هست، قرارداد جداگانه read-only برای Flutter قبل از محدود کردن /ws به Engine تعیین شود.

**معیار بستن:** تست واقعی Durable Object و Engine موفق باشد؛ هیچ Tick تأییدشده‌ای گم نشود؛ هیچ Recovery بدون اثبات پیوستگی پاک نشود؛ همه هفت نماد هم‌زمان پایدار باشند.

## 16.9 فاز هفت — SQLite، Outbox و Account Reconciliation

- [ ] فایل SQLite در Production روی دیسک دائمی قرار گیرد.
- [ ] WAL، synchronous، busy timeout و checkpoint بر اساس filesystem واقعی بررسی شوند.
- [ ] تک‌پردازه بودن Engine روی یک دیتابیس تضمین شود.
- [ ] Account Snapshot آخرین وضعیت هر کاربر را حتی بدون Active Order حفظ کند.
- [ ] Outbox بعد از Restart از آخرین وضعیت پایدار بازیابی شود.
- [ ] remote commit و timeout مبهم بدون Duplicate مدیریت شوند.
- [ ] Account Version conflict با FIFO و request_id اصلی بازیابی شود.
- [ ] مقایسه کامل تمام فیلدهای persisted Order برای جلوگیری از پذیرش Snapshot متناقض انجام شود.
- [ ] بالانس/نسخه‌ای که از مسیر مالی Supabase تغییر کرده با local snapshot Reconcile شود.
- [ ] floating PnL و marginهای محلی ناخواسته با balance جدید overwrite نشوند.
- [ ] حذف operational order فقط پس از تأیید نهایی Supabase انجام شود.
- [ ] history و audit و idempotency metadata مورد نیاز حفظ شوند.
- [ ] Crash در هر نقطه بین SQLite commit، remote request، remote commit و response تست شود.
- [ ] دیسک پر، permission error، read-only، corruption و WAL recovery تست شود.
- [ ] Backup سازگار با WAL و Restore در محیط جداگانه آزمایش شود.
- [ ] هیچ رکورد حساب محلی صرفاً به‌دلیل نداشتن سفارش فعال حذف نشود.

**معیار بستن:** هیچ Account Snapshot، Active Order، Outbox یا Tick تأییدنشده بعد از Restart از دست نرود و reconciliation قابل Audit باشد.

## 16.10 فاز هشت — قرارداد Supabase و صحت همگام‌سازی

- [ ] قرارداد جداول/RPC/Trigger/RLS از روی کد فعلی و منبع تأییدشده تطبیق داده شود.
- [ ] مالکیت Supabase برای هویت، حساب، Instrument، عملیات مالی و تاریخچه حفظ شود.
- [ ] Engine مالک محاسبات و چرخه سفارش باقی بماند.
- [ ] هیچ قیمت یا Tick زنده‌ای در Supabase نوشته نشود.
- [ ] Engine هیچ financial-event polling worker نداشته باشد.
- [ ] `financial_events` به‌عنوان ledger/audit/result ثبت شود، نه صف پردازش Engine.
- [ ] Order event و receipt/synchronization semantics با کد فعلی تطبیق داده شود.
- [ ] قطعی Supabase، timeout، 5xx، rate limit و remote commit بدون response تست شود.
- [ ] RLS، grants و RPC privilege به‌صورت read-only ممیزی شوند.
- [ ] Admin و Deputy مطابق قرارداد مجوز داشته باشند؛ Deputy دسترسی نوشتن مالی/مدیریتی نگیرد.
- [ ] ناسازگاری schema یا RPC در startup/readiness به شکل Fail Closed آشکار شود.
- [ ] هیچ Migration یا جدول جدید بدون تأیید جداگانه اضافه نشود.
- [ ] از پروژه اشتباه `tmtrustmoney_db` استفاده نشود.

**معیار بستن:** تمام مرزهای مالکیت و RPC روشن باشد؛ قطعی Supabase باعث اختلاف بی‌ردپا یا اجرای دوباره نشود.

## 16.11 فاز نه — Runtime، استقرار و تنظیمات Production

- [ ] روش اجرای Production انتخاب شود: Docker یا systemd/مدیر سرویس یا گزینه تأییدشده دیگر.
- [ ] نصب از محیط تمیز قابل تکرار باشد.
- [ ] نسخه Python و OS تثبیت شود.
- [ ] Engine با کاربر سیستم‌عامل کم‌دسترسی اجرا شود، نه root.
- [ ] SQLite روی persistent disk قرار گیرد.
- [ ] Startup، graceful shutdown، SIGTERM و restart supervisor تست شوند.
- [ ] از اجرای دو Engine روی یک دیتابیس جلوگیری شود.
- [ ] متغیرهای محیطی Required/Optional مستند شوند.
- [ ] APP_ENV/Production mode صریح باشد و پیکربندی ناقص Fail Closed شود.
- [ ] Placeholder، Token کوتاه و URL ناامن در Production رد شوند.
- [ ] Secretها خارج از Git، Image، log و پاسخ API باشند.
- [ ] HTTPS برای ارتباطات سرویس‌ها اجباری باشد.
- [ ] Engine origin فقط از مسیر مجاز Order Worker/شبکه خصوصی قابل دسترسی باشد.
- [ ] Cloudflare Access یا mTLS یا روش معادل برای محدودیت شبکه‌ای اعمال شود؛ Token اپلیکیشن به‌تنهایی کافی نیست.
- [ ] Health، Liveness و Readiness تفکیک شوند.
- [ ] Readiness فقط زمانی موفق باشد که تمام وابستگی‌های لازم و هفت نماد Fresh باشند؛ سلامت Process با آمادگی معامله یکی نیست.
- [ ] محدودیت CPU/RAM/Disk/Connection و restart policy مشخص شود.
- [ ] نسخه Engine، SHA و schema version در startup قابل مشاهده باشد.
- [ ] Smoke test و rollback procedure مستند شود.

**معیار بستن:** Engine روی یک Runtime پایدار، خصوصی، supervised و دارای دیسک دائمی قابل نصب و بازیابی باشد.

## 16.12 فاز ده — Observability، Backup و Runbook

- [ ] JSON structured logs و Correlation ID در تمام مسیرها برقرار باشد.
- [ ] Token، JWT، Authorization، payload حساس و اطلاعات شخصی در لاگ ممنوع باشد.
- [ ] log rotation و retention تعریف شود.
- [ ] Metrics Tick lag، queue depth، replay، ACK، recovery، Outbox age، request latency، order throughput، SQLite size و resource use تعریف شوند.
- [ ] Alert برای stale feed، recovery required، queue backlog، Outbox stall، account conflict، disk pressure و process restart ساخته شود.
- [ ] Dashboard عملیاتی ساخته شود.
- [ ] Backup رمزنگاری‌شده SQLite و فایل‌های موردنیاز تعریف شود.
- [ ] Backup خارج از Runtime اصلی نگهداری شود.
- [ ] کلید رمزنگاری جدا از فایل Backup نگهداری شود.
- [ ] Restore روی محیط جداگانه انجام و Integrity بررسی شود.
- [ ] RPO/RTO هدف تعیین و در تمرین اندازه‌گیری شود.
- [ ] Runbook برای restart، feed recovery، account reconciliation، backup/restore، disk full، SQLite corruption و incident نوشته شود.
- [ ] آخرین Backup موفق و آخرین Restore Drill قابل مشاهده باشد.

**معیار بستن:** تیم عملیات بتواند خرابی را تشخیص دهد، مسیر امن بازیابی را اجرا کند و Restore واقعی را اثبات کند.

## 16.13 فاز یازده — امنیت و تست نفوذ/تاب‌آوری

- [ ] Threat model و trust boundary برای Flutter، Order Worker، Engine، Price Worker، Supabase و Host تهیه شود.
- [ ] Authentication از Authorization جداگانه بررسی شود.
- [ ] user_id فقط از JWT معتبر و account/order ownership در سمت Engine/Supabase تأیید شود.
- [ ] ورودی‌ها، Body size، اعداد، UUIDها و URLها validate شوند.
- [ ] SSRF، redirect، injection، replay، race و DoS بررسی شوند.
- [ ] API داخلی از اینترنت عمومی محافظت شود.
- [ ] Secret scanning و dependency audit اجرا شود.
- [ ] فایل‌های SQLite و Backup مجوز محدود داشته باشند.
- [ ] خطاهای API جزئیات داخلی یا Secret نشت ندهند.
- [ ] دسترسی‌های Supabase Service Role و Worker Token حداقلی باشند.
- [ ] هیچ یافته Critical/High بدون رفع یا پذیرش ریسک رسمی باز نماند.
- [ ] تست‌های chaos برای process kill، network partition، delayed response، duplicate message، storage error و disk exhaustion انجام شوند.

**معیار بستن:** گزارش امنیتی و تاب‌آوری با شواهد و هیچ یافته بحرانی/بالا بدون تصمیم رسمی وجود داشته باشد.

## 16.14 فاز دوازده — تست ظرفیت تک‌موتوره و Soak

- [ ] نرخ ورودی Tick برای هفت نماد در شرایط واقعی/شبیه‌سازی‌شده اندازه‌گیری شود.
- [ ] نرخ درخواست سفارش و throughput پردازش اندازه‌گیری شود.
- [ ] latency از درخواست تا پذیرش و از Tick تا پردازش اندازه‌گیری شود.
- [ ] مصرف CPU، RAM، Disk I/O، Network و SQLite WAL اندازه‌گیری شود.
- [ ] بار هم‌زمان چند حساب و چند نماد آزمایش شود.
- [ ] بار Outbox و Supabase sync هم‌زمان با Tick و سفارش بررسی شود.
- [ ] backlog یک نماد و ادامه فعالیت نمادهای سالم بررسی شود.
- [ ] نقطه اشباع واقعی و headroom تعیین شود.
- [ ] تست طولانی برای Memory Leak، WAL growth، queue growth و latency drift انجام شود.
- [ ] معیار هشدار نزدیک ظرفیت تعیین شود.
- [ ] تا پیش از اثبات نیاز و پایان پذیرش تک‌موتوره، Multi-Engine یا load-aware routing توسعه داده نشود.

**معیار بستن:** ظرفیت قابل اتکای یک Engine با اعداد اندازه‌گیری‌شده مشخص باشد و زیر بار هدف صحت معاملات حفظ شود.

## 16.15 فاز سیزده — پذیرش End-to-End و Release Candidate

- [ ] محیط Staging با SHAهای مشخص Engine و Workerها آماده شود.
- [ ] حساب و موجودی صرفاً آزمایشی استفاده شود.
- [ ] ثبت/اصلاح/لغو/بستن Market و Pending order آزمایش شود.
- [ ] SL/TP، Commission، Margin، PnL و Liquidation با محاسبه مستقل تطبیق داده شود.
- [ ] بازار بسته/باز و UNKNOWN برای هر نماد آزمایش شود.
- [ ] قطع Tick، Replay، ACK loss، retention gap و Recovery آزمایش شود.
- [ ] Restart Engine و Worker در حین سفارش فعال آزمایش شود.
- [ ] قطعی Supabase و reconciliation پس از بازگشت آزمایش شود.
- [ ] درخواست مالی در زمان خاموش بودن Engine انجام شود و استقلال آن از Engine اثبات شود.
- [ ] Order Worker auth/rate-limit/origin isolation و چهار عملیات سفارش End-to-End تست شوند.
- [ ] Flutter رفتار request_id، پاسخ نامعلوم، 202، خطاها و تاریخچه را با کد واقعی تأیید کند.
- [ ] Backup و Restore در محیط جداگانه موفق باشد.
- [ ] تست طولانی‌مدت و ظرفیت نهایی موفق باشد.
- [ ] داشبورد، Alert و Runbook با سناریوی واقعی آزمایش شوند.
- [ ] گزارش UAT و Release Candidate با SHA، CI، تست‌ها، ریسک‌های باز و Known Limitations تهیه شود.
- [ ] Go/No-Go توسط مالک پروژه به‌صورت صریح ثبت شود.

**معیار بستن:** تمام Release Gateهای بحرانی شواهد قابل بازبینی داشته باشند و گزارش نهایی به تأیید مالک برسد.

## 16.16 ترتیب پیشنهادی اجرای واقعی

1. فاز صفر: تثبیت مبنا و تطبیق نقشه.
2. فاز یک: CI یکپارچه و کیفیت کد.
3. فاز دو تا پنج: صحت محاسبات، سفارش، Market/Liquidation و Tick queue.
4. فاز شش: تکمیل و پذیرش زنده Price Worker protocol.
5. فاز هفت و هشت: SQLite/Outbox و Supabase reconciliation.
6. فاز نه: Runtime و استقرار تک‌موتوره در محیط Staging.
7. فاز ده و یازده: Observability، Backup/Restore و Security.
8. فاز دوازده: تست ظرفیت و Soak.
9. فاز سیزده: End-to-End و Release Candidate.
10. Go/No-Go و Deploy فقط با تأیید صریح مالک.

## 16.17 گزارش پیشرفت هر فاز

برای هر فاز قبل از علامت‌زدن [x] این موارد ثبت شوند:

- تاریخ و SHA برنچ در شروع و پایان.
- PR/Commitهای مربوط.
- فایل‌ها و ماژول‌های تغییرکرده.
- دستورهای دقیق تست.
- تعداد Passed/Failed/Skipped.
- لینک CI و نوع آن (Unit، Mock Integration، Live Integration، Runtime E2E).
- شواهد عملیاتی یا لاگ‌های لازم.
- موارد باز، Known Limitations و تصمیم‌های مالک.
- نتیجه معیار پذیرش و نام تأییدکننده.

**قانون نهایی:** هیچ فازی صرفاً به‌دلیل نوشتن کد یا سبز شدن Unit Test بسته نمی‌شود. پذیرش باید دقیقاً با معیار همان فاز و شواهد مناسب انجام شود.
