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

## Dynamic identity-test limitation

The live `profiles` query returned zero rows. Consequently, this audit could not perform authenticated HTTP/RLS tests using actual active Admin and Deputy accounts. The SQL audit verifies deployed function definitions, grants, RLS configuration, policy predicates, and event-trigger presence, but it is not a substitute for a PostgREST test using real role-specific JWTs.

Before marking the full security acceptance gate complete, run role-specific integration tests with dedicated test identities:

1. Deputy: global transaction SELECT succeeds.
2. Deputy: admin review, balance adjustment, financial-event retry all fail.
3. Deputy: deposit and withdrawal request RPCs fail.
4. Deputy: Engine bootstrap returns `can_trade=false`.
5. Admin: authorized management mutations pass validation and preserve their expected state transitions.
6. Ordinary user: own transaction visibility and self-service request behavior remain intact; cross-user reads and all admin mutations fail.

Use non-production test identities and roll back/clean up any fixture data. Never use a production financial transaction as a test.

## Remaining product-scope question

Should Deputy's read-only management dashboard include global visibility of other users' **profiles, trading accounts, open/closed orders, and balance history**, or should global visibility remain limited to transactions? Current live policies implement the latter. No policy was broadened during this audit.
