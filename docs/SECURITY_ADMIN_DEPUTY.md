# Admin / Deputy access contract — verified live

Last verified: 2026-12-06  
Supabase project: \`trustmoney_tm\`  
Main commit: \`d321dfff\`

## Role boundary

- **Admin:** may perform explicitly authorized administrative mutations through Supabase RPCs.
- **Deputy:** global management viewer, read-only. Deputy may inspect the same approved management data as Admin but cannot mutate financial records, submit financial requests, or trade.
- **Regular user:** retains own-row reads and own deposit/withdrawal request flows.
- Authorization is enforced in Supabase. Flutter control visibility is not an authorization boundary.

## Management read scope

Active Admin and Deputy can read:
- all profiles;
- all trading accounts;
- all orders;
- all balance-history rows;
- all transactions;
- all financial-event records;
- all order-event reservations/receipts;
- all liquidation-event receipts.

All authenticated users can read instruments. Active wallets are visible to authenticated users. Regular users remain own-row scoped on their personal records and cannot read other users' event rows.

## Mutation scope

Only active Admin can invoke:
- \`admin_review_transaction_v1\`;
- \`admin_enqueue_balance_adjustment_v1\`;
- \`admin_retry_failed_financial_event_v1\`.

Active users may invoke \`request_deposit_v1\` and \`request_withdrawal_v1\`, but Deputy is explicitly rejected. New Auth users receive profile role \`user\`; \`raw_user_meta_data\` is used only for display name, never for role assignment.

Authenticated roles have SELECT table grants only. No direct INSERT/UPDATE/DELETE table privileges exist on the 10 application tables. Admin mutations are RPC-only.

## Engine boundary

Engine service_role can invoke only the current bootstrap, order-intent, order-sync, pending-fill and liquidation endpoints. Legacy Engine financial claim/complete/fail/renew/apply functions remain defined but have no API-role EXECUTE grant. Deputy is also rejected by Engine account eligibility checks even if a stale bootstrap response incorrectly reports \`can_trade=true\`.

## Live verification

- 10/10 public tables have RLS enabled.
- 14 policies exist; all are SELECT policies.
- 10 authenticated SELECT grants; zero authenticated direct DML grants.
- Admin/Deputy/User JWT and PostgREST tests passed in GitHub Actions run \`47676310905\`.
- Four advisor warnings concern multiple permissive SELECT policies on profiles, trading_accounts, orders and balance_history; they are performance findings, not mutation permissions.

