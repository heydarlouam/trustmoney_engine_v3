# TrustMoney — Master Production Roadmap

Last reviewed: 2026-12-07  
Roadmap owner: TrustMoney project  
Primary tracking repository: `heydarlouam/trustmoney_engine_v3`  
Related repositories:
- Engine: `heydarlouam/trustmoney_engine_v3`
- Price distribution: `heydarlouam/trustmoney-price-feed`
- Order gateway: `heydarlouam/trustmoney-order-worker`

> This is the cross-repository release checklist. Update this file after every completed phase with its PR/commit, test evidence, deployment evidence (if applicable), remaining blockers, and the next step. A green unit-test run alone does not close an integration or Production gate.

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
| Engine account-version recovery | Reconciled; ready for merge review | PR #24 head `77ec5d473e4c3da174486f5bc47e434a6a2b5a4a`; CI run `47749372349`: 165 tests, Ruff and Mypy passed; prior live PostgREST recovery run `47703510647` passed; mergeable and Ready for Review |
| Account snapshot reconciliation | Reconciled; ready for merge review | PR #25 head `397175bd955559a9a0ae152f9149698f823a7b30`; CI run `47749513805`: 171 tests, Ruff and Mypy passed; mergeable and Ready for Review |
| Order-intent replay/idempotency | Reconciled; ready for merge review | PR #26 head `07d29d708ae2eaf993660fad4c6f48182f1c1212`; CI run `47749585915`: 175 tests, Ruff and Mypy passed; PR #27 remains superseded; mergeable and Ready for Review |
| Closed-market margin/liquidation | Reconciled; ready for merge review | PR #28 head `71f85833e21782e9c4521b4f5f8041e5444d4808`; CI run `47749634499`: 179 tests, Ruff and Mypy passed; mergeable and Ready for Review |
| Engine Tick journal/backpressure | Reconciled; ready for merge review | PR #29 head `f3754a454265d0c886a7741ec304de01717e1f09`; CI run `47749677641`: 209 tests, Ruff and Mypy passed; mergeable and Ready for Review |
| Price Worker durable Tick delivery | Worker protocol implemented; Engine integration under CI | Worker PR #4 contains durable per-symbol sequence/epoch, ACK/replay and gap recovery. Engine PR #30 is now based on PR #29; latest head `59767b802be9ed8a642e6368704a143665092470`; CI run `47750598157` queued after fixing Mypy protocol-metadata typing errors. Live cross-service acceptance remains open |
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
- [x] Engine PR #24 account-version conflict recovery is reconciled with current main and the final Order-field comparator is retained. Current head `77ec5d473e4c3da174486f5bc47e434a6a2b5a4a`; CI `47749372349`: 165 tests, Ruff, Mypy; live PostgREST recovery `47703510647` passed. Ready for review; not merged.
- [x] Engine PR #25 snapshot reconciliation is reconciled with PR #24 and current main; local floating PnL/margins are preserved while remote balance/version is reconciled. Current head `397175bd955559a9a0ae152f9149698f823a7b30`; CI `47749513805`: 171 tests, Ruff, Mypy. Ready for review; not merged.
- [x] Engine PR #26 includes PR #27's per-request-ID concurrency protection and is reconciled with PR #25. Current head `07d29d708ae2eaf993660fad4c6f48182f1c1212`; CI `47749585915`: 175 tests, Ruff, Mypy. PR #27 remains superseded.
- [x] Engine PR #28 closed-market accounting/liquidation is reconciled with PR #26. Current head `71f85833e21782e9c4521b4f5f8041e5444d4808`; CI `47749634499`: 179 tests, Ruff, Mypy. Ready for review; not merged.
- [x] Engine PR #29 durable per-symbol Tick journal/backpressure is reconciled with PR #28. Current head `f3754a454265d0c886a7741ec304de01717e1f09`; CI `47749677641`: 209 tests, Ruff, Mypy. It retains fail-closed continuity recovery and closed-market intake gates. Ready for review; not merged.
- [x] PR #23 documentation is reconciled with current main; stale README/Admin audit/roadmap files were retained from main while current Supabase/Engine contract corrections were preserved. Current head `b70b1adead2ccf59fb911d06a7410e8aaa52704f`; CI `47749345250` and PostgREST/RLS `47749345207` passed; 26 commits ahead, 0 behind, mergeable, Ready for Review.
- [x] PR #10 stale schema snapshot closed without merge; its CI was `action_required` and its snapshot did not match the later live policy inventory. A fresh snapshot is still required after canonical migration/source reconciliation.
- [x] Order Worker PR #1/#2 code hardening and automated CI evidence are recorded. The PRs are still unmerged and have not been live-configured or deployed by this work.

## 4. Immediate next phase — reconcile and close the Engine PR stack

**Status: [x] Critical-path implementation and CI review completed on stacked branches; merge approval remains a separate user-controlled gate.**

### 4.1 Review the stacked implementation

Required dependency order:
1. [x] PR #24 — Outbox account-version conflict recovery; complete persisted-order-state comparison hardened; 165 tests and live PostgREST recovery evidence.
2. [x] PR #25 — account snapshot reconciliation; 171 tests.
3. [x] PR #26 — durable order-intent replay/idempotency plus PR #27 concurrency behavior; 175 tests.
4. [x] PR #28 — closed-market margin/liquidation; 179 tests; user-approved phase.
5. [x] PR #29 — durable per-symbol Tick processing and continuity/closed-market gates; 209 tests.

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
- [x] PR #23 — reconciled with current main; docs-only CI and PostgREST/RLS integration pass; mergeable and Ready for Review. No merge performed.
- [x] PR #10 — closed without merge as stale/superseded; its snapshot had 7 policy definitions and no management-viewer helper versus the later live audit's 14 policies and helper. Regenerate after source reconciliation.
- [x] Reconciled `docs/FINAL_ENGINE_AUDIT_PLAN.md`, `docs/PROJECT_ROADMAP.md`, `docs/IMPLEMENTATION_STATUS.md`, `docs/SUPABASE_APPLIED_STATE.md`, and `docs/SUPABASE_CONTRACT.md` against the current financial ownership and market-state contracts in PR #23.

**Current merge preparation:** PR #23 and the dependent Engine stack #24→#25→#26→#28→#29 are reconciled with current main and their immediate parent branches. All six are open, non-Draft, mergeable, and have green CI on their exact current heads. PR #30 now targets PR #29 and contains the durable Price Worker protocol integration. Its latest head is `59767b802be9ed8a642e6368704a143665092470`; CI run `47750598157` is queued after fixing two recovery-lane race failures and five Mypy typing errors found on earlier heads. PR #30 is Ready for Review but must not be merged until this CI passes and live Worker/Engine acceptance is completed. No PR has been merged in this phase and no deployment occurred.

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

**Status: [x] Protocol-v1 implementation is on PR #30; automated CI and cross-service acceptance remain open.**

- [x] Engine handles Worker source event ID, stream epoch, and per-symbol source sequence.
- [x] Persists source identity/cursor atomically with the local Tick journal.
- [x] ACK path is gated on durable Engine acceptance; exact duplicates are idempotent.
- [x] Resumes from persisted cursors and validates sequence/epoch continuity.
- [x] Detects sequence gaps and keeps affected symbols in recovery states until explicit replay completion.
- [x] Preserves independent symbol lanes and account-wide coherent quote-cut gating.
- [x] Preserves closed-market valuation/liquidation provenance.
- [ ] Pass the latest PR #30 CI run on the reconciled head.
- [ ] Run Worker/Engine restart, ACK-loss, replay, retention-gap and storage-failure acceptance across the real Durable Object.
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
- [x] PR #23 live Supabase/Engine contract audit is reconciled and Ready for Review; merge remains pending.
- [x] PR #22 Admin/Deputy read-only audit is merged to main.
- [x] PR #10 stale schema snapshot was closed without merge; regenerate only after canonical source reconciliation.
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
| 2026-12-07 | Repository cleanup: Engine PR #22 merged to `main`; stale PR #10 closed without merge. | PR #22 merge `0d0c43a9fccfd2217b62c65eaf979c11ff752124`; no deployment. | Reconcile remaining PR stack with main. |
| 2026-12-07 | Reconciled Engine PR #23 and stacked PRs #24→#25→#26→#28→#29 with current main and their dependency ancestry. Updated roadmap and Supabase contract docs; retained PR #22 Admin/Deputy audit files. | #23 `b70b1adead2ccf59fb911d06a7410e8aaa52704f` — Engine CI + PostgREST/RLS pass. #24 `77ec5d473e4c3da174486f5bc47e434a6a2b5a4a` — 165 tests; #25 `397175bd955559a9a0ae152f9149698f823a7b30` — 171; #26 `07d29d708ae2eaf993660fad4c6f48182f1c1212` — 175; #28 `71f85833e21782e9c4521b4f5f8041e5444d4808` — 179; #29 `f3754a454265d0c886a7741ec304de01717e1f09` — 209. All green, mergeable, Ready for Review; none merged. | Merge #23 independently, then merge #24→#25→#26→#28→#29 in dependency order using merge commits to preserve stacked ancestry. Keep Production deployment separate. |
| 2026-12-07 | Engine Price Worker protocol integration PR #30 rebased onto PR #29. CI exposed two recovery-lane race failures and five Mypy typing errors; the recovery race and type-narrowing fixes are committed to the latest head. | PR #30 head `59767b802be9ed8a642e6368704a143665092470`; CI `47750598157` queued. No merge/deploy. | Verify latest CI, then run real Worker/Engine durable ACK/replay acceptance. |
