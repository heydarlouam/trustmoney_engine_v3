# Supabase applied state — `trustmoney_tm`

Project ref: `jjzrgbbobhpjjduegeal`  
Region: `ap-southeast-2`  
Postgres: `17.12`  
Status at audit: `ACTIVE_HEALTHY`

## Applied migrations

The original seven core migrations were retained. The following Engine-first migrations were applied afterward:

1. `engine_first_bootstrap_contract_v1`
2. `engine_pending_fill_sync_v1`
3. `engine_atomic_liquidation_sync_v1`
4. `financial_events_engine_delivery_v1`
5. `financial_event_delivery_hardening_v1`
6. `financial_completion_invariant_hardening_v1`
7. `financial_event_retry_and_request_hardening_v1`
8. `enforce_engine_sync_receipt_tables_v1`
9. `isolate_authenticated_financial_definers_v1`

## Current contract

- `engine_bootstrap_account_v1` provides one-snapshot profile/account/open-orders/unresolved-financial-events bootstrap.
- Existing `sync_engine_order_result_v1` remains the Engine-to-Supabase sync path for market placement, modify, cancel and close.
- `sync_engine_pending_fill_v1` handles pending-to-open fill.
- `sync_engine_liquidation_result_v1` atomically persists all liquidation order transitions and final account state.
- `order_events` and `liquidation_events` are constrained to completed sync receipts; they are not work queues.
- `financial_events` is the only Supabase-to-Engine work queue, reserved for deposit/withdrawal/admin balance events.
- User financial requests and admin decisions use authenticated public invoker wrappers. Their checked SECURITY DEFINER implementations live in the non-public `private` schema.
- Engine RPCs are restricted to `service_role`.

## Verification performed

- Project is active and healthy.
- All 16 migrations are registered (7 original + 9 Engine-first).
- Bootstrap smoke test for a nonexistent user returned no account/profile, no orders, and `can_trade=false`.
- Financial event claim smoke test as `service_role` returned zero rows on the empty queue.
- Unauthenticated user/admin financial RPC smoke tests were rejected.
- ACL inspection confirmed Engine functions are service-role-only and financial user/admin wrappers are authenticated-only; `anon` has no execute permission.
- Supabase security issue scan reported zero critical and zero warning findings after moving the checked definers into `private`.
- Informational RLS-without-policy findings on `financial_events`, `order_events`, and `liquidation_events` are intentional: these are Engine-only/service-role tables.

## Empty data baseline

At the last row-count check: profiles 0, trading_accounts 0, orders 0, order receipts 0, liquidation receipts 0, financial events 0, transactions 0, wallets 0, instruments 7. No user or trading test data was inserted by these migrations or smoke tests.

## Important remaining validation

DDL and no-data smoke tests do not replace transactional integration tests with temporary auth users/accounts/orders. Before live use, run rollback-only integration tests for order sync, pending fill, liquidation, financial lifecycle, duplicate requests, concurrent leases and ambiguous acknowledgements. Also verify the Supabase Data API exposed-schema list does not include `private`.
