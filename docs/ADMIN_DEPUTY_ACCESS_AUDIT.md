# Admin / Deputy access audit — current live state

Audit date: 2026-12-06  
Target: active Supabase project \`trustmoney_tm\` (\`jjzrgbbobhpjjduegeal\`)  
Latest main: \`d321dfff\`

This document reflects the live migration \`20261206143317_admin_deputy_management_read_access\`; earlier statements that global management visibility was still a proposed gap are historical and superseded.

## Executive result

- All 10 public application tables have RLS enabled.
- There are 14 SELECT policies across public/private.
- Authenticated has SELECT grants but no direct INSERT, UPDATE or DELETE grants on the 10 application tables.
- Active Admin and Deputy have the same approved global management read scope.
- Deputy cannot trade, submit deposit/withdrawal requests, review transactions, retry failed financial events or adjust balances.
- Administrative financial mutations require an active Admin.
- Regular users retain own-row visibility for personal records, plus shared instruments and active wallets.
- No anonymous table-read grant was found.

## Live read scope

| Table | User | Admin | Deputy |
|---|---|---|---|
| profiles | own | all | all |
| trading_accounts | own | all | all |
| orders | own | all | all |
| balance_history | own | all | all |
| transactions | own | all | all |
| financial_events | none | all | all |
| order_events | none | all | all |
| liquidation_events | none | all | all |
| instruments | all | all | all |
| wallets | active rows | active rows | active rows |

All access is still subject to RLS and active-profile checks. Event tables are not exposed to ordinary users.

## Mutation boundary

### Admin-only RPCs

- \`admin_review_transaction_v1\`
- \`admin_enqueue_balance_adjustment_v1\`
- \`admin_retry_failed_financial_event_v1\`

Each public wrapper delegates to a private SECURITY DEFINER implementation that independently checks \`profiles.id = auth.uid()\`, \`is_active = true\`, and \`role = 'admin'\`.

### User request RPCs

- \`request_deposit_v1\`
- \`request_withdrawal_v1\`

Both require an active profile and reject Deputy. New users are created with role \`user\`; user metadata cannot set Admin or Deputy.

### Engine service-role RPCs

The current Engine uses bootstrap, order-intent registration/rejection, order synchronization, pending-fill synchronization and liquidation synchronization. The five legacy financial queue/apply RPCs have no API-role EXECUTE grants. The private financial apply helper is owner-only.

## Live RLS and grants

- \`relrowsecurity=true\` for all 10 public application tables.
- \`relforcerowsecurity=false\` for all 10 tables.
- Authenticated has SELECT grants on all 10.
- Authenticated has no direct table DML privileges.
- No anon table-read grant was found.
- The private schema is not exposed through the PostgREST schema surface; its SECURITY DEFINER implementations still enforce role checks.

The \`ensure_rls\` DDL event trigger is enabled for new public tables.

## Verification

- Live catalog audit: 10/10 RLS, 14 policies, no authenticated DML grants.
- GitHub Actions run \`47676310905\` on main commit \`d321dfff\`: Admin, Deputy and User signed-JWT/PostgREST tests passed; financial and order RPC integration passed.
- PR #22 remains an open documentation/read-only-audit PR; this audit does not authorize merging it.
- No production data or schema was changed during this inspection.

## Performance findings

Supabase advisor returned four warning-level \`multiple_permissive_policies\` findings on \`profiles\`, \`trading_accounts\`, \`orders\`, and \`balance_history\`. These correspond to own-row and management-read policies that both apply to management users. They are performance warnings, not evidence of a write bypass. Do not combine them without a test proving identical User/Admin/Deputy visibility.

