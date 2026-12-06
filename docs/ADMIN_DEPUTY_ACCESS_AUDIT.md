# Admin / Deputy Authorization Audit

Date: 2026-12-06
Project: `trustmoney_tm` (`jjzrgbbobhpjjduegeal`)

## Policy decision

- Active Admin: may perform authorized management mutations.
- Active Deputy: read-only; may not approve/reject transactions, adjust balances, retry financial events, initiate deposits/withdrawals, or trade.
- Ordinary users: may only access their own account data and submit their own supported deposit/withdrawal requests.
- Supabase is the enforcement boundary. Flutter visibility controls are not treated as authorization.

## Live migration history

The following migrations are already recorded as applied in `supabase_migrations.schema_migrations`:

- `20261206083008_admin_deputy_read_only_access`
- `20261206083221_deputy_read_only_request_guard`

The first restricts the three private Admin mutation RPCs and Engine financial apply to active Admin, and grants active Deputy the global transaction SELECT surface.
The second blocks Deputy deposit/withdrawal requests and prevents Deputy trading eligibility through Engine bootstrap.

No new live database changes were made during this audit.

## Read-only live audit

Executed `scripts/admin_deputy_security_audit.sql` against the live project. Result:

| Check | Result |
|---|---:|
| Public/private functions inspected | 24 |
| Public RLS policies | 7 |
| Public tables with RLS enabled | 10 / 10 |
| Authenticated SELECT table grants | 7 |
| Direct authenticated/anon INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER grants | 0 |
| Active `ensure_rls` DDL event trigger | Present |
| Admin mutation RPCs allow Deputy | No |
| Engine financial apply allows Deputy requester | No |
| Deputy deposit/withdrawal request guards | Present |
| Deputy Engine trading eligibility guard | Present |
| Global transactions SELECT policy includes active Admin and Deputy | Present |

The audit SQL returned `PASS`.

## Current read-only visibility boundaries

The live RLS policies currently provide:

- `transactions`: users see their own transactions; active Admin and Deputy can see all transactions.
- `profiles`, `trading_accounts`, `orders`, `balance_history`: authenticated users see their own rows only.
- `instruments`: authenticated users can read all instruments.
- `wallets`: authenticated users can read active wallets.
- `financial_events`, `order_events`, `liquidation_events`: no authenticated table SELECT grant/policy is exposed.

Therefore Deputy is read-only, but does **not** currently have global read access to all profiles, accounts, orders, or balance history. This is a deliberate least-privilege boundary unless the product requires a broader management dashboard. Do not widen these policies without an explicit scope decision.

## Dynamic identity tests

The live PostgREST integration workflow completed successfully on 2026-12-06 (run `47641382778`). It provisioned disposable Auth identities for user, Admin, and Deputy through Supabase HTTP APIs, signed in to obtain role-specific JWTs, and deleted all test users and associated rows afterward.

Verified over real PostgREST HTTP:

1. Deputy can SELECT another user's transaction.
2. Deputy cannot approve/reject transactions, adjust balances, or retry failed financial events.
3. Deputy cannot initiate deposits or withdrawals.
4. Engine bootstrap returns `can_trade=false` for Deputy; Admin remains eligible.
5. A forged service-role-delivered financial event requested by Deputy is rejected by Engine financial apply, with no balance or account-version change.
6. Deputy direct transaction UPDATE/DELETE does not mutate or remove the row.
7. Admin transaction review, balance adjustment, and retry paths succeed.
8. Ordinary user deposit/withdrawal request and idempotency behavior remain intact.
9. Financial event completion, rejection/refund, and account balance deltas match expected values.
10. The workflow confirmed cleanup of all disposable rows, wallet, profiles, and Auth users.

After cleanup, the live database again returned zero rows in profiles, accounts, wallets, transactions, and financial_events.

This closes the dynamic Admin / Deputy role test gate for the current access scope.

## Remaining product-scope question

Should Deputy's read-only management dashboard include global visibility of other users' **profiles, trading accounts, open/closed orders, and balance history**, or should global visibility remain limited to transactions? Current live policies implement the latter. No policy was broadened during this audit.
