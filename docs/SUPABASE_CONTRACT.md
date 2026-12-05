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
- `request_withdrawal_v1`: authenticated user creates a withdrawal request and durable `withdrawal_request` event only if no Open or Pending order exists. It checks orders and zero margins while holding the account row lock, which serializes with order-sync RPCs. The Engine applies the debit before admin review; it never closes/cancels orders for withdrawal.
- `admin_review_transaction_v1`: active admin/deputy queues approval or rejection for Engine application. Approval is permitted with active orders and is balance-neutral. Rejection is permitted only with zero Open/Pending orders at the decision point; the function locks Account before Transaction and checks the order set atomically.
- `admin_enqueue_balance_adjustment_v1`: active admin/deputy queues a balance adjustment.
- `admin_retry_failed_financial_event_v1`: active admin/deputy requeues a failed financial event.

Direct authenticated writes to accounts, orders, financial events, and transactions are not part of this contract.

## Withdrawal lifecycle invariants

- A request is refused if even one Open or Pending order exists when the user registers it. The user must close/cancel every order first; Engine does not auto-close or auto-cancel.
- The request-time check runs under the trading_accounts row lock, the same serialization boundary used by Engine order-sync RPCs. The Engine also checks local-first intake timestamps so an order accepted before the request but not yet synced cannot slip through.
- The Engine applies the withdrawal debit before admin review. Once that debit is committed, new trading is allowed; there is no trading hold for the duration of admin review.
- Admin approval is status-only and balance-neutral. It is allowed even if the user has opened new orders after the withdrawal request.
- Admin rejection is allowed only when no Open or Pending order exists at the instant of the admin decision. The admin RPC checks this under the account row lock. If a local-first order accepted before that decision has not synchronized yet, the Engine detects its earlier intake timestamp and refuses that rejection event rather than refunding under a false flat-account assumption.
- An order accepted after the admin rejection decision does not invalidate the queued rejection. The Engine refunds the exact debited amount once and preserves any later positions and their margins; it never closes orders during approval/rejection.
- Financial completion is idempotent by the financial-event receipt. A completed review event cannot apply a second refund. Retrying a failed withdrawal rejection rechecks flatness under the account lock and resets the event decision timestamp, so a retry is a new flat-account decision rather than replaying the stale original check.

The function-only migration 20261205115000_withdrawal_review_policy_v2.sql contains these Supabase-side changes. It adds no tables and has passed a rollback-only SQL application/syntax check. It is committed but not yet applied to the live project.

## Ownership rules

- Order ingress: Flutter -> Cloudflare Order Worker -> Engine HTTP API -> SQLite.
- Prices: BiQuote -> Cloudflare Price Worker -> Engine.
- Supabase is not an order-intake queue and does not calculate trades.
- `order_events` and `liquidation_events` are completed sync receipt ledgers only.
- `financial_events` is the only Supabase-delivered Engine work queue, and it is restricted to financial actions.
- SQLite account snapshots persist after RAM Runtime eviction.
- Closed/cancelled/rejected local order rows are deleted only after the matching Supabase sync acknowledgement; request/outbox idempotency receipts remain.
