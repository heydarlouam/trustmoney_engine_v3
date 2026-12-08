# Live Supabase applied state — TrustMoney V3

Last verified: 2026-12-06  
Project: `trustmoney_tm` (`jjzrgbbobhpjjduegeal`)  
Region: `ap-southeast-2` · PostgreSQL `17.12` · Status: `ACTIVE_HEALTHY`

This document records the live database catalog, not an inferred state from repository documentation or migration files. Inspection was read-only; no schema, migration history, or production rows were changed.

Migration registry and generated public TypeScript types were revalidated read-only on 2026-12-08. The remaining catalog counts and row inventory below are the last full audit from 2026-12-06.

## Live inventory

| Object | Live count / state |
|---|---:|
| Application tables in `public` | 10 |
| RLS policies in `public/private` | 14 |
| Tables with RLS enabled | 10 / 10 |
| Tables with FORCE RLS | 0 |
| Functions in `public/private` | 28 |
| Indexes in `public/private` | 52 |
| Constraints in `public/private` | 89 |
| Non-internal triggers on `public/auth` tables | 13 |
| Event triggers | 7 |
| Views in `public/private` | 0 |
| Edge Functions | 0 |
| Storage buckets | 0 |
| Tables in `supabase_realtime` publication | 0 |

All 10 application tables have RLS enabled. Authenticated has SELECT grants but no direct INSERT/UPDATE/DELETE grants on the application tables. No anonymous table-read grant was found. Admin mutations are performed through explicit RPCs, not direct table DML.

## Application tables and current rows

| Table | Rows | Purpose |
|---|---:|---|
| `profiles` | 0 | User identity, active flag, role |
| `trading_accounts` | 0 | Authoritative balance, metrics, leverage, account version and liquidation state |
| `instruments` | 7 | Enabled trading instrument definitions |
| `orders` | 0 | Current and historical order records |
| `order_events` | 0 | Local-first place-order reservations and Engine synchronization receipts |
| `balance_history` | 0 | Durable balance-change history |
| `liquidation_events` | 0 | Completed account-level liquidation receipts |
| `wallets` | 0 | Active deposit wallet destinations |
| `transactions` | 0 | Deposit and withdrawal transaction history |
| `financial_events` | 0 | Internal financial operation/result ledger; not an Engine-consumed queue after cutover |

The only application rows are the seven instrument records. `auth.users` also contained 0 rows. No production profile, account, order, transaction, wallet, balance-history, or event rows were present during this inspection.

## Instrument records

The live `instruments` rows match the Engine's static `INSTRUMENTS` definitions:

| Symbol | Contract size | Min | Max | Step | Price precision | Enabled |
|---|---:|---:|---:|---:|---:|---|
| XAUUSD | 100 | 0.01 | 1.00 | 0.01 | 2 | yes |
| XAGUSD | 100 | 0.01 | 1.00 | 0.01 | 3 | yes |
| BTCUSD | 1 | 0.01 | 1.00 | 0.01 | 2 | yes |
| ETHUSD | 1 | 0.01 | 1.00 | 0.01 | 2 | yes |
| UKOIL | 1000 | 0.01 | 1.00 | 0.01 | 3 | yes |
| USOIL | 1000 | 0.01 | 1.00 | 0.01 | 3 | yes |
| US30 | 1 | 0.01 | 1.00 | 0.01 | 2 | yes |

Instrument configuration is currently duplicated as static Engine configuration. The values match live Supabase today; any future instrument change must update and verify both sides before deployment.

## Numeric storage contract

- Account monetary metrics use `numeric(24,8)`; `margin_level` is nullable.
- Order prices, margin, commission and PnL use `numeric(24,8)`.
- Order size uses `numeric(12,4)`.
- Instrument contract size uses `numeric(20,4)`; min/max/step use `numeric(12,4)`.
- Transaction amounts and balance-at-request use `numeric(24,8)`.
- Balance-history old/new balances use `numeric(24,8)`.

## Access control and RLS

- All 10 public tables have RLS enabled; none is FORCE RLS.
- There are 14 policies. All policies are SELECT policies.
- Authenticated receives SELECT grants on all 10 tables, but no direct table DML privileges.
- Active Admin and Deputy have the approved global management read scope: profiles, trading accounts, orders, balance history, transactions, financial events, order events and liquidation events.
- Regular users retain own-row reads for profiles, accounts, orders, balance history and transactions.
- All authenticated users can read instruments; wallets are limited to active records.
- No authenticated policy exposes financial/order/liquidation event rows to ordinary users.
- Admin-only financial mutation RPCs independently require the caller's active profile role to be `admin`. Deputy remains read-only.
- The private schema grants authenticated USAGE for the SECURITY INVOKER public wrappers, but private is not part of the exposed PostgREST schema list. The private implementation functions perform their own authorization checks.

The `ensure_rls` DDL event trigger is enabled. It automatically enables RLS on newly created tables in `public`.

The read-only Supabase security issues scan was rechecked on 2026-12-08: status `complete`, with zero warning/critical findings. No Auth configuration was changed during this audit.

## Current RPC ownership

### Authenticated user / management RPCs

- `request_deposit_v1`: authenticated active user; creates a pending deposit transaction, no balance mutation.
- `request_withdrawal_v1`: authenticated active user; validates account flatness and applies the withdrawal debit synchronously in the Supabase transaction.
- `admin_review_transaction_v1`: active Admin only; synchronous deposit/withdrawal approval or rejection.
- `admin_enqueue_balance_adjustment_v1`: active Admin only; synchronous signed balance adjustment.
- `admin_retry_failed_financial_event_v1`: active Admin only; retries a failed legacy financial record under current guards.

Deputy is denied by the user-request and admin-mutation authorization checks.

### Engine service-role RPCs

The current Engine adapter uses only:

- `engine_bootstrap_account_v1`
- `engine_register_order_intent_v1`
- `engine_reject_order_intent_v1`
- `sync_engine_order_result_v1`
- `sync_engine_pending_fill_v1`
- `sync_engine_liquidation_result_v1`

The five legacy Engine financial claim/complete/fail/renew/apply RPCs remain defined for controlled compatibility/history but have no EXECUTE grant for service_role, anon, or authenticated. `engine_apply_financial_event_v1` is owner-only and is called internally by Supabase's SECURITY DEFINER financial path. The current Engine has no financial-event worker.

## Financial and order-event semantics

- Deposit request: pending transaction only. Admin review later creates/applies the financial decision synchronously.
- Withdrawal request: creates a transaction and internal event, applies the debit in the same Supabase transaction, and returns the authoritative result.
- Admin approval/rejection and balance adjustment are synchronous Supabase operations.
- `financial_events` remains as an internal audit/idempotency/result ledger. It is not polled or leased by the current Engine.
- `order_events` stores a pending `place_order` reservation before the Engine executes it, then becomes a completed synchronization receipt. It is not a general Engine work queue.
- `liquidation_events` stores completed account-level liquidation receipts.

## Other Supabase services

- No price-feed table or live market-price records exist in Supabase.
- No deployed Edge Functions were returned by the project API.
- No Storage buckets exist.
- The `supabase_realtime` publication currently contains no tables.
- No views exist in public/private.
- Installed extensions: `pg_stat_statements 1.11`, `pgcrypto 1.3`, `plpgsql 1.0`, `supabase_vault 0.3.2`, and `uuid-ossp 1.1`.

## Migration history and source gap

Live `list_migrations` verification returned **33 registered migrations**. The repository tracks **17 migration SQL files**, beginning with migration 17; **16 original historical SQL sources remain absent**. One tracked filename does not match the live registry: the database records `20261205121420_withdrawal_review_policy_v2`, while the repository contains `supabase/migrations/20261205115000_withdrawal_review_policy_v2.sql`. No file with the live version prefix was found on the audited branches. Do not rename, apply, repair, or otherwise alter this migration until its provenance is confirmed. No missing SQL has been reconstructed or invented.

The tracked file body also differs from the current live definition of `public.engine_complete_financial_event_v1`: the file references `v_request_id` in its body without declaring it, while the live function definition uses `p_request_id`. A later migration may have corrected the function, but the migration registry does not prove which SQL body was applied. Treat this tracked file as unverified historical source, not as the exact applied migration.

### All 33 live migration versions

1. `20261205044443_core_schema_local_first`
2. `20261205044520_secure_default_function_and_index_foreign_keys`
3. `20261205044724_sync_engine_order_result_v1`
4. `20261205045343_consolidate_transactions_select_policy`
5. `20261205045508_harden_sync_engine_order_result`
6. `20261205045552_financial_consistency_and_event_indexes`
7. `20261205050234_validate_local_first_order_transitions`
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
21. `20261205121420_withdrawal_review_policy_v2`
22. `20261205201456_fix_financial_completion_request_id_v1`
23. `20261205201740_fix_financial_completion_remaining_request_id_v1`
24. `20261205202039_allow_pending_order_size_modification_v1`
25. `20261205202251_allow_pending_order_size_transition_v1`
26. `20261205205746_supabase_owned_financial_balance_apply_v1`
27. `20261205210421_supabase_financial_apply_transaction_guard_v1`
28. `20261205211011_supabase_financial_apply_payload_validation_v1`
29. `20261206083008_admin_deputy_read_only_access`
30. `20261206083221_deputy_read_only_request_guard`
31. `20261206112321_supabase_direct_financial_and_order_intents`
32. `20261206112802_fix_order_intent_client_request_type`
33. `20261206143317_admin_deputy_management_read_access`

## Advisor findings

The current Supabase issue scan returned four warning-level performance findings for multiple permissive SELECT policies on `profiles`, `trading_accounts`, `orders`, and `balance_history` (own-row and management-read policies both apply). It also returned informational unused-index findings. These are performance findings, not confirmed authorization bypasses. Do not combine policies without proving that the effective Admin/Deputy/User row scopes remain identical.

## Verification evidence

- Engine CI on main commit `d321dfff979abcb08a21c7074b48d43526abc82c`: run `47676310913`, completed successfully.
- Supabase PostgREST + Admin/Deputy JWT RLS integration on the same main commit: run `47676310905`, completed successfully.
- The PostgREST workflow passed bootstrap, order/pending-fill/liquidation sync and idempotency, direct financial request/review/adjustment/retry, and the isolated Admin/Deputy/User JWT RLS suite.
- This inspection used read-only catalog queries and did not mutate production data or schema.
