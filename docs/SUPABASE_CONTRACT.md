# Supabase contract — Engine-first V1

Target project: `trustmoney_tm` (`jjzrgbbobhpjjduegeal`).

## Engine-only RPCs

- `engine_bootstrap_account_v1(p_user_id)`: cold-start reconciliation. Returns profile, account, all `open`/`pending` orders, unresolved financial events, and `can_trade` in one statement snapshot.
- `sync_engine_order_result_v1(p_sync_payload)`: market placement, modify, cancel, close, and reject_pending_order synchronization. Rejected pending orders retain their original margin and pending price in history while the account pending-margin reservation is released.
- `sync_engine_pending_fill_v1(p_sync_payload)`: pending-to-open fill synchronization.
- `sync_engine_liquidation_result_v1(p_sync_payload)`: one atomic account-level liquidation result.
- `engine_claim_financial_events_v1(p_worker_id,p_batch_size,p_lease_seconds)`.
- `engine_renew_financial_event_v1(p_request_id,p_worker_id,p_lease_seconds)`.
- `engine_fail_financial_event_v1(p_request_id,p_worker_id,p_error,p_retry_delay_seconds)`.
- `engine_complete_financial_event_v1(p_request_id,p_worker_id,p_outcome,p_reason,p_expected_account_version,p_account_snapshot)`.

All Engine RPCs require the server-side `service_role` key. It must never be present in Flutter or Cloudflare Worker code.


## Engine sync event payload rules

- sync_order outbox rows call sync_engine_order_result_v1 with event_type set to place_order, modify_order, cancel_order, close_order, or reject_pending_order.
- sync_pending_fill rows call sync_engine_pending_fill_v1; the order retains its original pending price and client request ID, and carries a unique execution request ID plus filled timestamp.
- sync_liquidation rows call sync_engine_liquidation_result_v1 once per account. The payload contains every active order exactly once, one liquidation UUID, and a numeric account snapshot. There is no per-order liquidation fan-out.
- Account snapshot monetary fields are JSON numbers, not quoted decimal strings. The Engine serializes Decimal values as exact JSON numeric tokens without converting through binary floating point.
- An Outbox event is marked delivered only after validating request ID, account version, event type, order/account identity, and terminal status from the RPC result. An ambiguous timeout retries the exact same request ID and payload so the receipt RPC can return its idempotent result.

Migrations support_rejected_pending_order_sync_v1, support_pending_order_rejection_transition_v1, and allow_rejected_pending_order_receipt_v1 extend the existing order-sync RPC, local-first transition guard, and receipt event-type constraint. They add no tables and do not alter the financial-event queue.

## User/admin financial RPCs

- `request_deposit_v1`: authenticated user creates a pending deposit request.
- `request_withdrawal_v1`: authenticated user creates a withdrawal request and durable `withdrawal_request` event. Engine closes/cancels active orders before final balance validation/debit.
- `admin_review_transaction_v1`: active admin/deputy queues approval or rejection for Engine application.
- `admin_enqueue_balance_adjustment_v1`: active admin/deputy queues a balance adjustment.
- `admin_retry_failed_financial_event_v1`: active admin/deputy requeues a failed financial event.

Direct authenticated writes to accounts, orders, financial events, and transactions are not part of this contract.

## Withdrawal review trading hold — pending bootstrap RPC migration

- `withdrawal_request` is processed by the Engine only after all existing open orders are closed and pending orders are cancelled, and their Outbox acknowledgements are confirmed.
- If the Engine applies the withdrawal debit, it persists `withdrawal_review_pending=true` in its durable SQLite account snapshot. New order intake is blocked until the subsequent `withdrawal_approval` or `withdrawal_rejection` event is completed.
- Approval leaves balance unchanged; rejection refunds the withdrawn amount. Both review events require the account to remain flat, matching the current `engine_complete_financial_event_v1` invariant.
- The current live `engine_bootstrap_account_v1` does not yet return `withdrawal_review_pending`. A narrowly scoped function-only migration is required so a cold Engine bootstrap after loss of local SQLite state can detect `transactions.type='withdraw' AND status='pending' AND applied_at IS NOT NULL`, return the flag, and set `can_trade=false`. This migration is pending explicit approval and is not yet applied.
## Ownership rules

- Order ingress: Flutter -> Cloudflare Order Worker -> Engine HTTP API -> SQLite.
- Prices: BiQuote -> Cloudflare Price Worker -> Engine.
- Supabase is not an order-intake queue and does not calculate trades.
- `order_events` and `liquidation_events` are completed sync receipt ledgers only.
- `financial_events` is the only Supabase-delivered Engine work queue, and it is restricted to financial actions.
- SQLite account snapshots persist after RAM Runtime eviction.
- Closed/cancelled/rejected local order rows are deleted only after the matching Supabase sync acknowledgement; request/outbox idempotency receipts remain.
