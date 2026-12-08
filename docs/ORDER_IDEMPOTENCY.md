# Order Request Idempotency — TrustMoney Engine V3

Date: 2026-12-07  
Branch: fix/order-idempotency-replay  
Review: Draft PR #26, stacked on Draft PR #25 and Draft PR #24  
Status: Automated verification passed; not merged or deployed

## Existing durable contract

- request_id is the idempotency key across API acceptance, SQLite request receipt, Intake, Outbox, and Supabase order events.
- SQLite request_receipts.request_id, intake_queue.request_id, and outbox.request_id are unique/primary keys.
- Reusing a request ID with a different user, operation, or payload is rejected; it must never be treated as a retry.
- commit_local_result atomically persists the local account/order transition, completes Intake, stores the request receipt state, and creates the matching Outbox event.
- Outbox retries replay the exact stored payload and request ID. Supabase order-sync RPCs return the stored result for an exact completed replay and reject different synchronized data.
- Supabase order-intent registration is idempotent for an identical request/payload. An explicit failed-intake retry resets local registration state and may re-register the same intent.

## API replay behavior

1. Authenticate the worker token.
2. Check whether the request ID already has a durable receipt.
3. For a new request only, enforce current worker readiness and market-state checks.
4. Call accept_request. It validates the existing receipt's user, operation, and exact payload and returns the original stored response on a match.
5. For place-order requests, read the durable local order-intent registration state:
   - 0: registration is unconfirmed; retry the same Supabase registration RPC.
   - 1: already registered; do not call the RPC again.
   - 2: rejected/failed; do not resurrect it from an ordinary API replay.
   - missing/invalid state: fail closed.
6. Wake the Intake worker only if it is currently running.

This makes the API response stable when market state changes after the original acceptance and prevents duplicate API delivery from turning a locally rejected intent back into a Supabase pending intent.

## Retry semantics

- If the initial Supabase registration call times out or returns an ambiguous error, local state remains 0. A retry of the same request ID and payload repeats registration safely; Supabase's unique request event returns the existing result where applicable.
- After registration is confirmed, local state becomes 1. Further client replays do not issue another registration RPC.
- A rejected/failed intent is state 2. A normal client replay returns the original acceptance receipt and does not change remote or local processing state.
- The explicit failed-intake retry path resets state to 0. That controlled retry may re-register the same request.
- A changed payload under the same request ID returns HTTP 409 and does not invoke Supabase.
- A per-request-ID async lock serializes receipt creation and the initial Supabase reservation. It does not serialize unrelated request IDs; the lock entry is removed when its active/waiting callers finish.
- If a registration attempt fails ambiguously, a concurrent exact retry waits for the first attempt, observes durable state 0, and retries the same Supabase idempotency key. Only one successful registration is allowed to unlock Intake.

## Verification

GitHub Actions Engine CI:

- Run: 47706621197
- Commit: 8c300ae307b7abb05bf9394a65de2fbf5091baeb
- Tests: **166 passed**
- Ruff: passed
- Mypy: passed
- Push run: 47706941708
- PR run: 47706947088

Regression tests cover replay after market closure, no duplicate registration after success, no resurrection of a rejected/failed intent, changed-payload conflict, retry after an ambiguous registration timeout, and exactly-once local Intake processing when a completed request is replayed.

Existing live PostgREST integration run 47644175627 verified exact idempotent replay for both engine_register_order_intent_v1 and sync_engine_order_result_v1. No new live mutating Supabase test was run in this phase because the Supabase RPC contract was unchanged.

## Change boundaries

- No Supabase migration, table, column, policy, RPC, or production row was changed.
- No SQLite table or schema change was introduced.
- No Cloudflare Worker was changed.
- No deployment or merge was performed.
- PR #26 is stacked on PR #25, which is stacked on PR #24. Merge order must be #24, then #25, then #26, with separate approval for each.


## Concurrent acceptance reconciliation

The API now uses a per-request-ID lock across receipt lookup, first acceptance, and the Supabase reservation state transition. This combines the durable retry behavior with same-ID concurrency protection without globally serializing unrelated orders.

Regression coverage:
- Eight concurrent deliveries of one request ID with successful reservation produce one Supabase reservation and one SQLite receipt/intake row. A separate eight-delivery fault test proves an ambiguous first failure is retried once and then replays return the original 202 receipt.
- Three simultaneous intentional Buy requests with distinct request IDs are independently accepted and reserved.
- The lock registry tracks active/waiting callers and removes idle entries, avoiding an unbounded in-memory lock map.


## Client request identity and non-deduplication

- Each intentional user action receives a new UUID `request_id`. Three intentional Buy actions are three independent requests when they carry three distinct IDs, even when account, symbol, side, size, and every other field are identical.
- A network retry of one action reuses the original `request_id` and the exact original payload.
- Reusing an ID with a different user, operation, or payload is a conflict (HTTP 409); it is never interpreted as a retry.
- The system does not deduplicate by symbol, side, size, account, or time window.
- HTTP 202 means the intent was durably accepted for processing; it does not mean the order was filled.
- Per-request-ID serialization protects same-ID receipt and Supabase registration transitions. Unrelated request IDs remain independent and are not globally serialized.
