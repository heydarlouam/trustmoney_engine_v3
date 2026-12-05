# Supabase contract — Engine-first V1

Target project: `trustmoney_tm` (`jjzrgbbobhpjjduegeal`).

## Engine-only RPCs

- `engine_bootstrap_account_v1(p_user_id)`: cold-start reconciliation. Returns profile, account, all `open`/`pending` orders, unresolved financial events, and `can_trade` in one statement snapshot.
- `sync_engine_order_result_v1(p_sync_payload)`: market placement, modify, cancel, close synchronization.
- `sync_engine_pending_fill_v1(p_sync_payload)`: pending-to-open fill synchronization.
- `sync_engine_liquidation_result_v1(p_sync_payload)`: one atomic account-level liquidation result.
- `engine_claim_financial_events_v1(p_worker_id,p_batch_size,p_lease_seconds)`.
- `engine_renew_financial_event_v1(p_request_id,p_worker_id,p_lease_seconds)`.
- `engine_fail_financial_event_v1(p_request_id,p_worker_id,p_error,p_retry_delay_seconds)`.
- `engine_complete_financial_event_v1(p_request_id,p_worker_id,p_outcome,p_reason,p_expected_account_version,p_account_snapshot)`.

All Engine RPCs require the server-side `service_role` key. It must never be present in Flutter or Cloudflare Worker code.

## User/admin financial RPCs

- `request_deposit_v1`: authenticated user creates a pending deposit request.
- `request_withdrawal_v1`: authenticated user creates a withdrawal request and durable `withdrawal_request` event. Engine closes/cancels active orders before final balance validation/debit.
- `admin_review_transaction_v1`: active admin/deputy queues approval or rejection for Engine application.
- `admin_enqueue_balance_adjustment_v1`: active admin/deputy queues a balance adjustment.
- `admin_retry_failed_financial_event_v1`: active admin/deputy requeues a failed financial event.

Direct authenticated writes to accounts, orders, financial events, and transactions are not part of this contract.

## Ownership rules

- Order ingress: Flutter -> Cloudflare Order Worker -> Engine HTTP API -> SQLite.
- Prices: BiQuote -> Cloudflare Price Worker -> Engine.
- Supabase is not an order-intake queue and does not calculate trades.
- `order_events` and `liquidation_events` are completed sync receipt ledgers only.
- `financial_events` is the only Supabase-delivered Engine work queue, and it is restricted to financial actions.
- SQLite account snapshots persist after RAM Runtime eviction.
- Closed/cancelled/rejected local order rows are deleted only after the matching Supabase sync acknowledgement; request/outbox idempotency receipts remain.
