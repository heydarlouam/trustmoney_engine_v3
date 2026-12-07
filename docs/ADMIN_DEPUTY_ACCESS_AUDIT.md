# Admin / Deputy Authorization Audit

Date: 2026-12-06
Project: `trustmoney_tm` (`jjzrgbbobhpjjduegeal`)

## Confirmed policy decision

- Active Admin: may perform authorized management mutations and financial reviews.
- Active Deputy: read-only across the management surface. Deputy may view all users' profiles, trading accounts, open/closed orders, balance history, transactions, and financial/order/liquidation event history, but cannot approve/reject, adjust balances, retry events, initiate deposits/withdrawals, trade, or directly write table rows.
- Ordinary users: may read their own rows and submit their own supported deposit/withdrawal requests.
- Supabase is the enforcement boundary. Flutter visibility controls are not treated as authorization.

## Live migration history

The following migrations are recorded as applied in the live `supabase_migrations.schema_migrations` table:

- `20261206083008_admin_deputy_read_only_access`
- `20261206083221_deputy_read_only_request_guard`
- `20261206143317_admin_deputy_management_read_access`

The first restricts private Admin financial mutation RPCs and Engine financial apply to active Admin, while exposing the global transaction SELECT surface to active Admin and Deputy.
The second blocks Deputy deposit/withdrawal requests and prevents Deputy trading eligibility through Engine bootstrap.
The third adds global management SELECT policies for profiles, trading accounts, orders, balance history, and financial/order/liquidation event history, using the SECURITY DEFINER management-viewer helper.

No new live database changes were made during the read-only audit. The live project currently reports 33 registered migrations; 17 migration source files are tracked in this repository.

## Live read-only audit

Executed the updated `scripts/admin_deputy_security_audit.sql` against live Supabase. The DO block completed without an exception; the audit summary returned:

| Check | Result |
|---|---:|
| Audit result | PASS |
| Public/private functions inspected | 28 |
| Public RLS policies | 14 |
| Public tables with RLS enabled | 10 / 10 |
| Authenticated SELECT table grants | 10 |
| Direct authenticated/anon INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER grants | 0 |
| Active `ensure_rls` DDL event trigger | Present |
| Management viewer helper | SECURITY DEFINER, empty search_path, row_security=off |
| Management viewer helper EXECUTE | authenticated yes; anon no |
| Deputy financial mutation access | Denied |
| Deputy trading eligibility | Denied |
| Global management SELECT policies | 7 of 7 present and restricted to authenticated |

The global management SELECT policies use `private.is_active_management_viewer_v1()`, which returns true only for the caller's active Admin or Deputy profile.

## Live read-only visibility boundaries

The current live policies provide:

| Table | Ordinary user | Active Admin | Active Deputy |
|---|---|---|---|
| `profiles` | Own rows | All rows | All rows |
| `trading_accounts` | Own rows | All rows | All rows |
| `orders` | Own rows | All rows | All rows |
| `balance_history` | Own rows | All rows | All rows |
| `transactions` | Own rows | All rows | All rows |
| `financial_events` | None | All rows | All rows |
| `order_events` | None | All rows | All rows |
| `liquidation_events` | None | All rows | All rows |

Instruments remain readable to authenticated users; wallets remain visible under their active-wallet policy. Ordinary users have no SELECT policy on financial_events, order_events, or liquidation_events. Management SELECT policies do not grant any write access.

## Dynamic JWT / PostgREST tests

The isolated PostgREST management RLS workflow passed on 2026-12-06 (run `47661633400`). It provisioned disposable user, Admin, and Deputy identities, obtained role-specific JWTs, and verified:

1. Active Admin and Deputy can SELECT all seven global management tables for another user.
2. Ordinary users cannot read other users' profiles, accounts, orders, or balance history. The live policy catalog has no ordinary-user SELECT policy on financial/order/liquidation event tables.
3. Deputy cannot INSERT, UPDATE, or DELETE management records.
4. Admin retains authorized management mutation paths.
5. Disposable identities and test rows are cleaned up.

The financial/order PostgREST integration also passed on the Engine phase-3 branch (run `47675684507`), covering bootstrap, order/pending-fill/liquidation, direct financial requests, review, adjustments, retries, and idempotency.

This closes the Admin / Deputy global read-only access gate. No further policy widening is pending.
