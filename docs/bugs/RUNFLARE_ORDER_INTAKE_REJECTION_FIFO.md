# Runflare Bug Record — Order Intake Rejection FIFO

**Status:** FIFO defect confirmed in Engine main; fix and regression coverage added on this existing branch, pending CI  
**Environment:** Runflare TEST, TrustMoney Engine V3  
**Observed:** 2026-12-08

## Summary

A place-order request can reach the local terminal `failed` state and be
successfully synchronized as rejected to Supabase. The local FIFO query still
treated every earlier row whose status was not exactly `completed` as a
blocker, even after `order_intent_state=2` recorded the successful rejection.
That could block later requests for the same user.

The incident evidence showed a stale-quote failure followed by a later request
remaining pending. It did **not** prove that the zero-free-margin guard was
bypassed. The existing `OrderProcessor.place_order` validates
`free_margin < required_margin + fee` and raises
`insufficient_free_margin` before constructing a market order; the existing
processor regression test covers insufficient free margin.

## Confirmed FIFO code path

- `claim_intake()` applies a per-user FIFO `NOT EXISTS` condition.
- `list_failed_order_intents()` selects terminal failed place-order rows with
  `order_intent_state=1` for rejection synchronization.
- `mark_order_intent_rejected()` changes the state to `2` only after
  Supabase confirms `rejected` or `completed`.
- The local intake status intentionally remains `failed`; it is not changed
  to `completed`, because no order was executed.

## Fix

The FIFO predicate now treats only a place-order row with
`status='failed'` **and** `order_intent_state=2` as a terminal rejected
request. An unsynchronized failed request (`order_intent_state=1`) continues
to block later requests until rejection synchronization succeeds.

Regression tests cover both sides:
1. a synchronized rejection releases the next request for that user;
2. an unsynchronized failed request continues to block the FIFO.

## Safety and scope

- No Supabase schema/table/RPC changes.
- No order is created or marked completed by the rejection path.
- Transient failures remain eligible for the existing retry/synchronization
  flow; FIFO is released only after the durable rejection receipt is confirmed.
- No production deployment or runtime configuration change is included.
