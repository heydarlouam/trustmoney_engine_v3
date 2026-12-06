# Admin / Deputy Access Audit

**Audit date:** 2026-12-06  
**Target:** Active Supabase project `trustmoney_tm` (`jjzrgbbobhpjjduegeal`)  
**Scope:** RLS, table grants, SECURITY DEFINER RPCs, schema usage, triggers, and role enforcement.  
**No production schema or data was changed during this audit.**

## Executive result

The live database already enforces the most important mutation boundary:

- Active `admin` is required by the three administrative financial mutation functions:
  - `private.admin_review_transaction_v1`
  - `private.admin_retry_failed_financial_event_v1`
  - `private.admin_enqueue_balance_adjustment_v1`
- Both deposit and withdrawal request functions reject the `deputy` role with `Deputy role is read-only`.
- Authenticated users have no direct `INSERT`, `UPDATE`, or `DELETE` table privileges on any of the 10 public tables audited.
- All 10 public tables have RLS enabled. No anonymous table SELECT privilege was found.
- The `transactions_select_own_or_admin` policy intentionally grants active Admin and Deputy users read access to all transactions.
- The `ensure_rls` DDL event trigger is enabled.

## Live access inventory

### Public tables

| Table | RLS | Authenticated SELECT | Authenticated DML | Current row scope |
|---|---:|---:|---:|---|
| profiles | on | yes | no | own profile |
| trading_accounts | on | yes | no | own account |
| orders | on | yes | no | own orders |
| balance_history | on | yes | no | own history |
| transactions | on | yes | no | own rows + all rows for active Admin/Deputy |
| instruments | on | yes | no | all rows |
| wallets | on | yes | no | active wallets |
| financial_events | on | no | no | no authenticated policy |
| order_events | on | no | no | no authenticated policy |
| liquidation_events | on | no | no | no authenticated policy |

RLS is enabled but not forced on these tables. Direct authenticated table writes remain blocked by missing grants; privileged RPCs are the controlled write path.

### RPC execution

Authenticated execution is granted only for user-facing request functions and the three admin RPC wrappers/private implementations. The admin implementation functions independently verify:

`profiles.id = auth.uid()`, `is_active = true`, and `role = 'admin'`.

The public `admin_*` wrappers are SECURITY INVOKER wrappers. Their private implementations are SECURITY DEFINER and perform the role check before mutation. The private schema currently grants USAGE to authenticated; direct calls to the private implementations are therefore possible at the SQL privilege layer, but the same active-admin check protects them.

The request functions `request_deposit_v1` and `request_withdrawal_v1` require an active profile and reject Deputy. The profiles role constraint limits roles to `user`, `deputy`, and `admin`.

Engine bootstrap, order-intent, and trading synchronization RPCs are restricted to service_role or the database owner; no anon/authenticated execution was found for those service endpoints. The five legacy Engine financial claim/complete/fail/renew/apply RPCs are intentionally revoked from service_role, anon, and authenticated by the applied financial cutover migration. The internal `private.apply_financial_event_now_v1` helper is executable only by its owner and is called from SECURITY DEFINER Supabase request/admin RPCs. Do not restore Engine access to the legacy financial queue.

### Event triggers and table triggers

The `ensure_rls` DDL event trigger is enabled. Standard updated-at triggers are installed on all applicable public tables. Orders also have the local-first transition validation trigger for INSERT/UPDATE.

## Gap: Deputy read-only visibility is narrower than Admin visibility

The live database currently gives Deputy global visibility only on `transactions`. For `profiles`, `trading_accounts`, `orders`, and `balance_history`, the current policies are own-row only. Authenticated users have no SELECT access to `financial_events`, `order_events`, or `liquidation_events`.

Therefore, if the product requirement is that Deputy can inspect the same administration/account-management information as Admin but cannot change anything, the current read policies do **not** fully implement that requirement. This is a read-scope gap, not a confirmed mutation bypass.

## Confirmed Deputy visibility scope

The product owner confirmed that Deputy must see the same management data as Admin, while remaining completely read-only. This includes all profiles, trading accounts, orders, balance history, transactions, and financial/order/liquidation event queues and results.

The proposed migration adds a narrowly scoped SECURITY DEFINER predicate that checks only the caller's active profile role. It uses an empty search_path and disables row_security only inside that helper, owned by postgres, to avoid recursive RLS when the profiles table itself is queried. The helper is read-only and executable by authenticated users; it grants no table mutation privilege. The legacy Engine financial claim/apply/complete/fail/renew RPCs are intentionally revoked from service_role by the applied financial cutover migration and must not be re-granted.

## Required target policy

- Admin: may read the full administration/account-management dataset and may invoke only explicitly authorized admin mutation RPCs.
- Deputy: may read the same approved administration/account-management dataset, including transactions, but must never mutate.
- User: retains own-row reads and own deposit/withdrawal request actions only.
- Engine service role: retains only backend bootstrap/order/liquidation synchronization permissions required by the Engine.
- No direct authenticated table DML grants are to be added.
- Do not expose service_role credentials to Flutter.
- Do not add tables for this access-control work.

Before adding global read policies, confirm the approved Deputy view scope for financial/order/liquidation event payloads. Those payloads can contain internal operational details and are currently not exposed to authenticated users.

## Security test checklist

Run these against a disposable local Supabase database or a dedicated test project with seeded active Admin, Deputy, and User accounts. Do not run mutation-success tests against production.

1. **RLS enabled:** assert all 10 public tables have `relrowsecurity = true`.
2. **No direct writes:** assert authenticated has no INSERT/UPDATE/DELETE privilege on all 10 public tables.
3. **User isolation:** under User JWT, profiles/accounts/orders/history/transactions return only rows owned by `auth.uid()`.
4. **Deputy transaction read:** under Deputy JWT, transaction SELECT includes cross-user rows.
5. **Deputy mutation denial:** under Deputy JWT, each of the following must raise the expected authorization error before any write:
   - `admin_review_transaction_v1`
   - `admin_retry_failed_financial_event_v1`
   - `admin_enqueue_balance_adjustment_v1`
   - `request_deposit_v1`
   - `request_withdrawal_v1`
6. **Admin mutation authorization:** under active Admin JWT, validate permission using disposable test transactions/accounts and verify idempotency and audit attribution.
7. **Inactive Admin denial:** deactivate the seeded Admin in the disposable database and verify all three admin mutation RPCs reject it.
8. **Service boundary:** anon/authenticated cannot execute Engine service-only RPCs; service_role can execute only the documented Engine endpoints.
9. **No unsafe SECURITY DEFINER:** every SECURITY DEFINER function in public/private must have an empty or fixed safe search_path, explicit grants, and an authorization check appropriate to its caller.
10. **Regression:** verify the `ensure_rls` event trigger remains enabled after migration.

## Read-only verification queries

```sql
-- RLS and authenticated write privileges
SELECT c.relname, c.relrowsecurity,
       has_table_privilege('authenticated', c.oid, 'INSERT') AS can_insert,
       has_table_privilege('authenticated', c.oid, 'UPDATE') AS can_update,
       has_table_privilege('authenticated', c.oid, 'DELETE') AS can_delete
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r'
ORDER BY c.relname;

-- Policies
SELECT schemaname, tablename, policyname, roles, cmd, qual, with_check
FROM pg_policies
WHERE schemaname IN ('public', 'private')
ORDER BY schemaname, tablename, policyname;

-- SECURITY DEFINER grants and search_path
SELECT n.nspname, p.proname,
       pg_get_function_identity_arguments(p.oid) AS args,
       p.proconfig,
       p.proacl,
       has_function_privilege('anon', p.oid, 'EXECUTE') AS anon_exec,
       has_function_privilege('authenticated', p.oid, 'EXECUTE') AS authenticated_exec,
       has_function_privilege('service_role', p.oid, 'EXECUTE') AS service_exec
FROM pg_proc p
JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname IN ('public', 'private') AND p.prosecdef
ORDER BY n.nspname, p.proname;
```

## Current decision

The live migration history confirms that the Admin/Deputy mutation guard migrations (20261206083008 and 20261206083221) and the direct financial cutover migrations (20261206112321 and 20261206112802) are already applied. The remaining access gap is global management SELECT visibility for Deputy and Admin on profiles, accounts, orders, balance history, and the three event tables. The proposed read-only migration is staged in this PR but has not been applied to production.


## GitHub Actions isolated JWT/PostgREST regression

The branch now includes an isolated PostgreSQL + PostgREST integration harness:

- `scripts/admin_deputy_rls_fixture.sql` creates a disposable schema and three synthetic active identities (Admin, Deputy, User) in the GitHub Actions PostgreSQL service container.
- The job applies the **exact** `20261206120000_admin_deputy_management_read_access.sql` migration to that disposable database only.
- `scripts/supabase_admin_deputy_rls_postgrest_smoke.py` signs short-lived HS256 JWTs and calls the local PostgREST HTTP endpoint.
- Admin and Deputy must each read all three fixture rows from all seven management tables.
- User must read only their own profile, account, order, and balance-history rows, and must see no rows in the three management event tables.
- Deputy INSERT/UPDATE/DELETE must be rejected on all seven tables.
- This job does not connect to or mutate the live Supabase project. The existing production PostgREST smoke job remains separate.

This test is intended to verify the migration's RLS behavior through actual signed JWTs over HTTP, not merely catalog metadata. The run result must be green before merging PR #15.
