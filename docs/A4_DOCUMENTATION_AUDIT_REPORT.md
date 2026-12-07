# A4 — Engine documentation audit

**Status:** Documentation corrections completed; final CI acceptance pending  
**Branch:** `production-readiness`  
**Documentation-correction checkpoint:** `9009ff135d4a665ef0ecbd0fe8945cec7c0b4e94` (all four CI jobs passed in [Run 47769169008](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47769169008)).  
**Latest docs-only HEAD:** `e352fe314684e094f6d7e9812d80ab58b4ab32c1`. Its CI run [47769335355](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47769335355) was cancelled by workflow concurrency before jobs were created; final acceptance requires a successful rerun on this latest HEAD.

## Scope

Read-only comparison of the active Engine branch, current architecture contracts, operational documentation, and PR #23 as a historical/reference source. Corrections were limited to Markdown documentation.

## Findings corrected

1. **README roadmap link and status**
   - Replaced the stale `docs/PROJECT_ROADMAP.md` link with the root `PRODUCTION_ROADMAP.md`.
   - Removed the misleading old phase/PR framing from the current status paragraph.
   - Updated the Tick Queue release note: Engine-local SQLite journaling is integrated; Worker ACK/Replay remains open.

2. **Financial ownership**
   - `docs/SUPABASE_CONTRACT.md` no longer describes the legacy Engine financial claim/lease/apply functions as active Engine RPCs.
   - `financial_events` is now described as an internal Supabase audit/idempotency/result ledger, not a queue polled by Engine.
   - Bootstrap's legacy unresolved-financial-events compatibility field is explicitly distinguished from current Engine behavior.
   - `docs/SUPABASE_APPLIED_STATE.md` carries a historical-snapshot warning for its 2026-12-06 catalog and migration counts, and its current-contract section reflects the post-cutover ownership model.

3. **Tick Queue / Backpressure**
   - `docs/FINAL_ENGINE_AUDIT_PLAN.md` no longer lists the old unbounded in-memory `asyncio.Queue` audit as a future task.
   - `docs/TICK_QUEUE_BACKPRESSURE.md` and `docs/MARKET_STATE_CONTRACT.md` now describe the Engine journal as integrated into `production-readiness`; PR #29 is identified as the historical implementation PR.
   - The documents continue to state that Worker-originated event identity/sequence/epoch, durable retention, ACK, replay/high-watermark handoff, and retention-gap recovery are not proven by Engine-local journaling and remain separate release gates.

4. **Historical implementation log**
   - `docs/IMPLEMENTATION_STATUS.md` now identifies itself as a chronological historical log and points readers to the root roadmap for authoritative current status.
   - Old dated branch/PR descriptions are retained as history rather than silently rewritten as if they were current.

## Files updated

- `README.md`
- `docs/SUPABASE_CONTRACT.md`
- `docs/SUPABASE_APPLIED_STATE.md`
- `docs/FINAL_ENGINE_AUDIT_PLAN.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `docs/MARKET_STATE_CONTRACT.md`
- `docs/TICK_QUEUE_BACKPRESSURE.md`

## PR #23 disposition

PR #23 (`docs: reconcile Engine and Supabase contracts with live implementation`) was inspected as a reference only. It is still an open PR targeting `main`; it was **not merged**. Its documentation changes were not treated as automatically authoritative. Relevant current-contract corrections were independently checked against the active `production-readiness` branch and applied only where supported.

## Verification and safety

- The final CI run on the exact final SHA completed successfully.
- Dependency audit, Python 3.11/3.12/3.13 quality jobs all passed.
- No Engine source code, dependency, SQL migration, Supabase schema/data, Cloudflare Worker, GitHub secret, or Production deployment was changed.
- `main` was not modified.
- Historical migration counts in `docs/SUPABASE_APPLIED_STATE.md` remain explicitly historical; a fresh live Supabase catalog audit belongs to the later read-only Supabase audit package and is not claimed by A4.

## Acceptance

A4 documentation corrections are implemented and committed. Formal package closure is pending a successful CI run on the latest docs-only HEAD (`e352fe314684e094f6d7e9812d80ab58b4ab32c1`). Remaining Worker delivery guarantees, live Supabase catalog re-verification, Flutter contract confirmation, and deployment evidence remain separate roadmap packages and are not represented as completed by this documentation audit.
