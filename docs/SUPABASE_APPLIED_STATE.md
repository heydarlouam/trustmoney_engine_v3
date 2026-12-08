# Supabase applied state — `trustmoney_tm`

> **Historical snapshot warning:** the catalog and migration inventory below were captured on 2026-12-06. They are not the current audited catalog. The root `PRODUCTION_MASTER_CHECKLIST.md` records the latest known inventory (33 registered migrations, 17 tracked SQL sources, 16 original historical sources still missing). Re-run a read-only live catalog audit before relying on counts or migration status.

Project ref: `jjzrgbbobhpjjduegeal`  
Region: `ap-southeast-2`  
Postgres: `17.12`  
Last verified: 2026-12-06

## Applied migrations

Live `list_migrations` verification returned **28 registered migrations**.

### Core (7)

1. `20261205044443_core_schema_local_first`
2. `20261205044520_secure_default_function_and_index_foreign_keys`
3. `20261205044724_sync_engine_order_result_v1`
4. `20261205045343_consolidate_transactions_select_policy`
5. `20261205045508_harden_sync_engine_order_result`
6. `20261205045552_financial_consistency_and_event_indexes`
7. `20261205050234_validate_local_first_order_transitions`

### Engine and contract (19)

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
22. `20261205201456_fix_financial_completion_request_id_v1`
23. `20261205201740_fix_financial_completion_remaining_request_id_v1`
24. `20261205202039_allow_pending_order_size_modification_v1`
25. `20261205202251_allow_pending_order_size_transition_v1`
26. `20261205205746_supabase_owned_financial_balance_apply_v1`
27. `20261205210421_supabase_financial_apply_transaction_guard_v1`
28. `20261205211011_supabase_financial_apply_payload_validation_v1`

Migrations 22–23 correct two undeclared `v_request_id` references in
`public.engine_complete_financial_event_v1`. The real financial PostgREST test
reproduced the error before the correction and passed after both references were fixed.

Migrations 24–25 allow size and entry-price changes only for pending orders:
the sync RPC persists the changed size and recalculates its margin reservation;
the local-first transition trigger still prevents size changes on open orders,
fills, cancels, rejects, and closes.

Migrations 26–28 originally added and hardened
`engine_apply_financial_event_v1`. Their original state is historical: the
later cutover migration `20261206112321_supabase_direct_financial_and_order_intents`
revokes EXECUTE from `PUBLIC`, `anon`, `authenticated`, and `service_role`
for the legacy Engine-facing financial RPCs, including
`engine_apply_financial_event_v1`. A private Supabase SECURITY DEFINER helper
invokes the internal apply implementation synchronously inside authenticated
financial RPC transactions. The Engine does not claim or consume financial
events. The follow-up migration
`20261206112802_fix_order_intent_client_request_type` fixes the text/UUID
comparison in order-intent synchronization. Neither cutover migration adds a
table or column.

## Current contract

- `engine_bootstrap_account_v1` returns the profile, account, open/pending orders,
  and trading eligibility. A legacy unresolved-financial-events compatibility
  field may be present but is ignored by current Engine code.
- `sync_engine_order_result_v1` handles placement, pending modification,
  protection modification, cancel, close, and pending rejection.
- `sync_engine_pending_fill_v1` synchronizes pending-to-open fills.
- `sync_engine_liquidation_result_v1` persists account-wide liquidation atomically.
- `order_events` and `liquidation_events` are completed Engine-to-Supabase
  synchronization receipts, not inbound work queues.
- `financial_events` is an internal Supabase audit/idempotency/result ledger;
  the current Engine does not poll or consume it.
- Public user/admin wrappers are SECURITY INVOKER; private implementations
  perform authorization checks; Engine delivery/sync RPCs are service_role-only.
- Liquidation sync payloads can retain quote provenance in the existing
  `liquidation_events.payload` JSON; no new table is needed.

## Live verification — 2026-12-06

- Supabase project `trustmoney_tm` is `ACTIVE_HEALTHY`.
- `list_migrations`: 25 registered migrations.
- Latest Engine CI run `47566423222`: 138 tests passed, Ruff passed, Mypy passed.
- Latest PostgREST HTTP integration run `47570828448`: bootstrap, order/pending-fill,
  pending modification, protection modification, manual close, cancel, liquidation,
  financial lifecycle, retries, idempotency, payload guards, history query, and cleanup passed.
- Financial HTTP coverage includes authenticated deposit request, deposit approval
  and rejection, withdrawal debit/approval/rejection, exact-once refund, admin
  balance adjustment, exhausted-event retry, and completion replay.
- The smoke tests temporarily create two Auth users and their accounts; a fresh
  post-run read-only count confirmed profiles 0, trading_accounts 0, orders 0,
  transactions 0, financial_events 0, order_events 0, liquidation_events 0,
  balance_history 0, wallets 0. Instruments remains at seven.
- The private schema exposure probe previously returned HTTP 406 / PGRST106 for
  `Accept-Profile: private`, confirming that `private` is not exposed through
  the PostgREST Data API.
- The latest warning-threshold Supabase issue scan after migrations 26–28 reports
  one warning: Auth leaked-password protection is disabled
  (`auth_leaked_password_protection`). Security, performance, and health checks
  are complete. No Auth configuration was changed.

## Later recorded inventory and post-cutover state — 2026-12-07

The root roadmap records a later repository inventory of **33 registered
migrations**, **17 tracked SQL migration sources**, and **16 original
historical sources still missing**. These are the latest recorded project
counts, not a fresh live Supabase catalog query performed by this document
update. The 2026-12-06 list above remains a historical snapshot and must not be
used as the current migration count.

Five additional SQL sources were added after the 12-file snapshot above:

13. `20261206083008_admin_deputy_read_only_access.sql`
14. `20261206083221_deputy_read_only_request_guard.sql`
15. `20261206112321_supabase_direct_financial_and_order_intents.sql`
16. `20261206112802_fix_order_intent_client_request_type.sql`
17. `20261206143317_admin_deputy_management_read_access.sql`

The financial cutover is documented in
[`SUPABASE_CONTRACT.md`](SUPABASE_CONTRACT.md): financial RPCs execute
synchronously within Supabase; `financial_events` is an audit/idempotency/
result ledger, not an Engine-consumed queue. The migration history still
contains the earlier financial delivery and apply migrations because their
definitions are retained for history/controlled rollback, but their legacy
Engine-facing API execution grants are revoked by the cutover.

## Migration source reproducibility gap

The repository contains **12 applied SQL migration files**; the live database has
28 registered migrations. Therefore **16 original migration SQL sources remain
missing**. The live schema is present, but a fresh project cannot be rebuilt from
the repository migration directory alone.

Available source files:

1. `20261205081613_support_rejected_pending_order_sync_v1.sql`
2. `20261205082523_support_pending_order_rejection_transition_v1.sql`
3. `20261205082554_allow_rejected_pending_order_receipt_v1.sql`
4. `20261205102112_financial_event_exhausted_lease_recovery_v1.sql`
5. `20261205115000_withdrawal_review_policy_v2.sql`
6. `20261205201456_fix_financial_completion_request_id_v1.sql`
7. `20261205201740_fix_financial_completion_remaining_request_id_v1.sql`
8. `20261205202039_allow_pending_order_size_modification_v1.sql`
9. `20261205202251_allow_pending_order_size_transition_v1.sql`
10. `20261205205746_supabase_owned_financial_balance_apply_v1.sql`
11. `20261205210421_supabase_financial_apply_transaction_guard_v1.sql`
12. `20261205211011_supabase_financial_apply_payload_validation_v1.sql`

The 16 missing original sources are:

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

Recover the exact originals from the original development checkout, backups,
Time Machine, archived project ZIPs, or authoritative CI artifacts. Do not invent
historical migration contents. If exact recovery is impossible, create a clearly
labelled canonical baseline from the live schema; do not present it as original
migration history.
