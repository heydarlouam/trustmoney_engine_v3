# Supabase applied state — `trustmoney_tm`

Project ref: `jjzrgbbobhpjjduegeal`  
Region: `ap-southeast-2`  
Postgres: `17.12`  
Live status checked 2026-12-05: `ACTIVE_HEALTHY`

## Applied migrations

Live `list_migrations` verification returned 21 registered migrations:

### Core (7)
1. `20261205044443_core_schema_local_first`
2. `20261205044520_secure_default_function_and_index_foreign_keys`
3. `20261205044724_sync_engine_order_result_v1`
4. `20261205045343_consolidate_transactions_select_policy`
5. `20261205045508_harden_sync_engine_order_result`
6. `20261205045552_financial_consistency_and_event_indexes`
7. `20261205050234_validate_local_first_order_transitions`

### Engine and contract (13)
8. `20261205055250_engine_first_bootstrap_contract_v1`
9. `20261205055348_engine_pending_fill_sync_v1`
10. `20261205055453_engine_atomic_liquidation_sync_v1`
11. `20261205055702_financial_events_engine_delivery_v1`
12. `20261205055752_financial_event_delivery_hardening_v1`
13. `20261205055822_financial_completion_invariant_hardening_v1`
14. `20261205055849_financial_event_retry_and_request_hardening_v1`
15. `20261205060013_enforce_engine_sync_receipt_tables_v1`
16. `20261205061020_isolate_authenticated_financial_definers_v1`
17. `20261205081613_support_rejected_pending_order_sync_v1`
18. `20261205082523_support_pending_order_rejection_transition_v1`
19. `20261205082554_allow_rejected_pending_order_receipt_v1`
20. `20261205102112_financial_event_exhausted_lease_recovery_v1`
21. `20261205115000_withdrawal_review_policy_v2`

## Current contract

- `engine_bootstrap_account_v1` returns profile/account/open-orders/unresolved-financial-events bootstrap and trading eligibility.
- `sync_engine_order_result_v1` synchronizes market placement, modify, cancel, close, and pending-order rejection.
- `sync_engine_pending_fill_v1` synchronizes pending-to-open fills.
- `sync_engine_liquidation_result_v1` atomically persists account-level liquidation.
- `order_events` and `liquidation_events` are completed Engine-to-Supabase sync receipts, not inbound queues.
- `financial_events` is the only Supabase-to-Engine queue and supports deposit approval/rejection, withdrawal request/approval/rejection, and balance adjustment.
- User/admin financial operations use authenticated public SECURITY INVOKER wrappers. Their private SECURITY DEFINER implementations retain authorization checks. Engine delivery/sync RPCs are service_role-only.

## Live verification — 2026-12-05

- Project status: `ACTIVE_HEALTHY`; Postgres 17.12.
- `list_migrations`: 21 registered migrations, listed above.
- Read-only row counts: profiles 0; trading_accounts 0; orders 0; order_events 0; liquidation_events 0; financial_events 0; transactions 0; balance_history 0; wallets 0; instruments 7.
- Supabase issue scan at warning threshold returned no issues; security, performance, and health checks were marked complete.
- Public Engine RPC privilege checks: `service_role` can execute; `authenticated` cannot.
- Public user/admin financial wrappers: `authenticated` can execute; `anon` cannot.
- Private implementation functions are SECURITY DEFINER and authenticated-executable because the SECURITY INVOKER public wrappers call them; authorization checks inside those functions are required. A real PostgREST probe with `Accept-Profile: private` returned HTTP 406 / PGRST106, confirming `private` is not in the Data API exposed-schema allowlist.
- No data was modified by this audit.
- The latest PostgREST HTTP smoke run 47519420937 completed successfully after migration 21 was applied. It also verified that `private` is not exposed through PostgREST. A transient in-run count observed test account/order rows while the smoke was executing; after completion, a fresh read-only count confirmed profiles 0, trading_accounts 0, orders 0, transactions 0, financial_events 0, order_events 0, and liquidation_events 0. Instruments remains at seven. Cleanup is verified.

## Applied withdrawal policy migration — 2026-12-05

- `20261205115000_withdrawal_review_policy_v2.sql` is registered as live migration 21.
- It replaces four existing functions only (`private.request_withdrawal_v1`, `private.admin_review_transaction_v1`, `private.admin_retry_failed_financial_event_v1`, and `public.engine_complete_financial_event_v1`); it creates no tables or indexes.
- The complete migration passed a rollback-only SQL validation before being applied through the migration mechanism.
- A fresh read-only verification confirmed 21 registered migrations, the English request/rejection validation messages in the live function definitions, and zero rows in orders, trading_accounts, transactions, and financial_events. Instruments remains at seven rows.

## Migration source reproducibility gap

- Live Supabase reports 20 registered migrations.
- The current GitHub repository contains five applied SQL migration files: the three rejected-pending-order contract migrations, `financial_event_exhausted_lease_recovery_v1`, and `20261205115000_withdrawal_review_policy_v2.sql`.
- Therefore, 16 of the 21 live registered migration SQL sources are missing from the repository. The live schema is present, but a fresh environment cannot be reconstructed from this repository's migration directory alone.
- Recover the exact original SQL from the original authoring environment or an authoritative schema/migration backup. Do not generate guessed replacement migrations or apply schema changes merely to fill the gap.
## Exact missing migration source files

These 16 migrations are registered in the live database but their original SQL files are absent from the current repository:

1. `20261205044443_core_schema_local_first.sql`
2. `20261205044520_secure_default_function_and_index_foreign_keys.sql`
3. `20261205044724_sync_engine_order_result_v1.sql`
4. `20261205045343_consolidate_transactions_select_policy.sql`
5. `20261205045508_harden_sync_engine_order_result.sql`
6. `20261205045552_financial_consistency_and_event_indexes.sql`
7. `20261205050234_validate_local_first_order_transitions.sql`
8. `20261205055250_engine_first_bootstrap_contract_v1.sql`
9. `20261205055348_engine_pending_fill_sync_v1.sql`
10. `20261205055453_engine_atomic_liquidation_sync_v1.sql`
11. `20261205055702_financial_events_engine_delivery_v1.sql`
12. `20261205055752_financial_event_delivery_hardening_v1.sql`
13. `20261205055822_financial_completion_invariant_hardening_v1.sql`
14. `20261205055849_financial_event_retry_and_request_hardening_v1.sql`
15. `20261205060013_enforce_engine_sync_receipt_tables_v1.sql`
16. `20261205061020_isolate_authenticated_financial_definers_v1.sql`

## Remaining verification

1. Run complete real PostgREST HTTP success-path and idempotency tests for deposit, withdrawal, admin balance adjustment, failed-event retry, and Engine financial claim/renew/complete—not just order/pending-fill/liquidation.
2. Explicitly verify that `private` is not included in the Supabase Data API exposed-schema allowlist.
3. Re-run security/performance/health checks after any future schema/function change.
4. Preserve empty disposable test data after every HTTP integration run; test cleanup must be confirmed, not assumed.

Do not create new tables or modify the schema for Engine work unless a concrete contract gap is demonstrated and the user approves it.