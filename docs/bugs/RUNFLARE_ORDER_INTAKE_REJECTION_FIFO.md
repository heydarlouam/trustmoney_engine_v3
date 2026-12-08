# Runflare Bug Record — Order Intake Rejection and Zero-Margin Guard

**Status:** Confirmed runtime defect; fix not yet implemented  
**Target base:** `deploy/runflare-engine`  
**Tracking branch:** `bug/runflare-order-intake-rejection-fifo`  
**Environment:** Runflare TEST, TrustMoney Engine V3  
**Observed:** 2026-12-08

## Summary

A place-order request can remain represented as a pending Supabase order-intent event before the Engine has validated that the account has enough free margin. When an earlier intake request reaches a terminal local `failed` state and is synchronized as rejected to Supabase, the local FIFO query still treats it as an unfinished request. This can block later requests for the same user indefinitely.

Separately, a zero-balance account must never produce an actual order. The Engine must reject the request on the authoritative account snapshot and margin calculation before creating/persisting an executable order.

## Runtime evidence

Test account:
- User ID: `ccd4a4f4-ff15-4b2a-9151-63734c8c622a`
- Account ID: `cd8836cb-65b1-417d-9272-8929dc722765`
- Balance/equity/free margin at inspection: `0`
- Leverage: `300`

First request:
- Request ID: `b8c15e42-9f31-4c72-8b64-3e52f019a761`
- Supabase `order_events` status: `rejected`
- Last error: `ValueError: quote_stale`
- No `completed_at` timestamp was present in the exported row.

Second request:
- Request ID: `d8c15e42-9f31-4c72-8b64-3e52f019a761`
- API response: HTTP `202`, `accepted_for_processing`
- Supabase `order_events` remained `pending`, attempts `0`, with no worker/lease/error.
- No matching row was created in `orders`.
- Account balance and metrics remained zero.

The first request failed due to stale quote before the available evidence could establish that the zero-free-margin guard was reached. Do not classify that request as an insufficient-margin rejection. The second request had not reached the processor/margin guard when inspected.

## Code path and likely FIFO defect

In `src/trustmoney_engine/storage/sqlite_store.py`:

- `claim_intake()` selects accepted/reclaimable requests and applies a per-user FIFO `NOT EXISTS` condition.
- That condition treats every earlier row whose status is not exactly `completed` as a blocker.
- `list_failed_order_intents()` selects failed place-order rows with `order_intent_state=1`.
- `mark_order_intent_rejected()` changes `order_intent_state` to `2`, but only while the local intake row remains `failed`; it does not change the intake `status` from `failed`.

Therefore a failed request that has already been synchronized as rejected can still block every later request for the same user because the FIFO predicate only releases on `status='completed'`.

Relevant code locations:
- `src/trustmoney_engine/storage/sqlite_store.py`: `claim_intake` (around line 964), `list_failed_order_intents` (around 1661), `mark_order_intent_rejected` (around 1682).
- `src/trustmoney_engine/trading/intake.py`: order-intent synchronization and intake processing.

## Required behavior / acceptance criteria

1. **No order without sufficient margin:** Before an order is created or becomes executable, bootstrap/reconcile the authoritative account snapshot, calculate required margin plus fee, and reject when free margin is insufficient. A zero-balance/zero-free-margin account must not get an `orders` row or an open position.
2. **Durable rejection:** The request may remain in an audit/event queue as a rejected request, but it must have an explicit terminal rejected result/reason and must not be represented as a live/pending order.
3. **FIFO terminal semantics:** A locally failed request that has been successfully synchronized as rejected must no longer block later requests for that user. Define terminal states explicitly and make the FIFO predicate use the correct terminal condition; do not simply unblock unsynchronized failures.
4. **Supabase consistency:** Rejection synchronization must be idempotent and leave consistent terminal status/timestamps/result metadata in Supabase.
5. **Retry safety:** Transient failures (for example, stale quote) must retain retry behavior; permanent validation failures (for example, insufficient free margin) must become terminal without repeated futile retries.
6. **Regression tests:** Cover (a) zero balance/insufficient free margin creates no order, (b) a failed request synchronized as rejected does not block the next request, (c) an unsynchronized failed request still follows the intended safe retry/sync path, and (d) transient stale-quote retry behavior remains correct.
7. No Supabase schema/table changes are assumed. Prefer fixing Engine lifecycle semantics and existing RPC usage unless investigation proves a database change is required.

## Safety note

Do not manually mark the pending second request completed, create a trade, or bypass margin validation to make the queue move. Fix and test the Engine behavior first.
