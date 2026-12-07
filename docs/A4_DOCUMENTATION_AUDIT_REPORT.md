# A4 — Engine documentation audit

**Status:** Documentation reconciliation implemented; exact-HEAD CI is the required closure gate.  
**Branch:** `production-readiness`  
**Audited HEAD before this report update:** `dc289a733446de03666773720514925f72ac58e5`  
**Scope:** Documentation-only changes. No Engine source, tests, SQL migration, Supabase state, Worker, secret, deployment, or PR merge was changed.

## Objective

Reconcile primary Engine documentation with the current `production-readiness`
branch, especially financial ownership, market-state acceptance evidence,
Tick Queue boundaries, historical snapshots, and the authoritative release
roadmap. This is not a code implementation or live-service change.

## Corrections completed

1. **Supabase financial ownership — `docs/SUPABASE_CONTRACT.md`**
   - Removed the contradictory description of Engine financial-event claiming,
     leasing, and applying.
   - Documented the current synchronous Supabase model: authenticated financial
     RPCs create/reuse `financial_events` audit/idempotency/result records and
     apply mutations within the same Supabase transaction.
   - Explicitly stated that Engine does not poll, claim, lease, retry, or consume
     `financial_events`; legacy Engine-facing financial RPC grants are revoked.
   - Added the current Engine order-intent registration/rejection RPCs to the
     service-role contract.

2. **Historical release audit — `docs/FINAL_ENGINE_AUDIT_PLAN.md`**
   - Reclassified the stale branch/PR-specific checklist as a historical,
     superseded audit snapshot.
   - Replaced its incorrect financial ownership section with a pointer to the
     current Supabase contract and a concise current-state statement.
   - The root `PRODUCTION_ROADMAP.md` is identified as the sole current release
     checklist.

3. **Market-state outage evidence — `docs/MARKET_STATE_CONTRACT.md`**
   - Separated the controlled local Worker + Engine disconnect/reconnect test
     from the deployed Worker mixed-market smoke.
   - Verified local run
     [47675679509](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47675679509):
     job logs contain both `ENGINE_FEED_DISCONNECT_INVALIDATION_PASS` and
     `ENGINE_FEED_RECONNECT_PASS`.
   - Verified deployed mixed-market run
     [47675679527](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47675679527):
     mixed-market readiness passed, but the job log explicitly says
     `ENGINE_FEED_DISCONNECT_TEST_SKIPPED` because
     `PRICE_WORKER_TEST_TOKEN` was not configured for that run.
   - Therefore local outage/reconnect acceptance is passed; deployed outage
     injection remains unaccepted. No secret was inspected, created, or changed.

4. **README currentness**
   - Clarified that embedded run IDs and inventory counts are historical
     verification snapshots, not the current branch HEAD.
   - Updated the Tick Queue release gate to say Engine-local journaling is
     integrated into `production-readiness`; PR #29 is historical.
   - Kept the roadmap as the authoritative source for current status.

5. **Supabase applied-state inventory**
   - Preserved the 2026-12-06 catalog as an explicitly historical snapshot.
   - Added the later roadmap-recorded inventory: 33 registered migrations,
     17 tracked SQL sources, and 16 original historical sources still missing.
     These counts are labelled as recorded project inventory, not as a fresh
     live catalog query.
   - Clarified that migrations 26–28 initially introduced the financial apply
     implementation, but the later direct-financial cutover revoked API-role
     execution of the legacy Engine-facing RPCs.
   - Added the two cutover migrations and later tracked SQL source files.

6. **Tick Queue and implementation history**
   - `docs/TICK_QUEUE_BACKPRESSURE.md` already correctly distinguishes the
     integrated Engine-local SQLite journal from the unimplemented Worker
     source sequence/event identity/epoch, durable retention, contiguous ACK,
     replay/high-watermark handoff, and retention-gap recovery. No change was
     needed during this pass.
   - `docs/IMPLEMENTATION_STATUS.md` already labels dated entries as a
     chronological log and points to the root roadmap for current status. No
     change was needed during this pass.

## Files changed in this pass

- `README.md`
- `docs/SUPABASE_CONTRACT.md`
- `docs/SUPABASE_APPLIED_STATE.md`
- `docs/FINAL_ENGINE_AUDIT_PLAN.md`
- `docs/MARKET_STATE_CONTRACT.md`

The root roadmap has been updated with the A4 findings, remaining gates, and
CI acceptance condition. This report is the detailed audit record.

## PR #23 disposition

PR #23 was used as a historical/reference source only. It was not merged as
part of A4. No merge to `main` was performed.

## Remaining boundaries — not A4 failures

- Worker-originated ACK/Replay and retention-gap recovery remain an open
  integration gate; Engine-local journaling does not prove end-to-end no-loss
  delivery.
- A deployed Worker disconnect/reconnect injection remains unaccepted because
  the recorded live smoke skipped the protected test.
- The latest recorded Supabase inventory is not a fresh live catalog audit.
- Sixteen original historical SQL migration sources remain missing; they must
  be recovered verbatim or replaced by a clearly labelled canonical baseline
  on an isolated database. No historical SQL has been invented.
- Flutter contract confirmation, security review, runtime/backup/monitoring,
  chaos testing, capacity/soak testing, and deployment remain separate roadmap
  gates.

## Verification

- Documentation changes are committed on `production-readiness`.
- **Closure rule:** verify the push-triggered Engine CI attached to the exact
  latest A4 bookkeeping HEAD. All required quality-matrix jobs and the dependency
  audit must finish successfully; a cancelled, skipped, queued, or failed run is
  not acceptance. Use the exact branch HEAD and its associated Actions run as
  the acceptance evidence. The roadmap remains the authoritative phase tracker.
- No code, dependency, migration, Supabase schema/data, Cloudflare Worker,
  GitHub secret, production deployment, or `main` branch change was made.
