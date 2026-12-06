# Admin / Deputy access contract

Last reviewed: 2026-12-06  
Repository: `heydarlouam/trustmoney_engine_v3`  
Live Supabase project: `trustmoney_tm`

## Required role boundary

- **Admin:** may perform administrative mutations.
- **Deputy:** read-only. May inspect the existing global transaction read surface, but may not approve/reject, retry, adjust balances, submit deposit/withdrawal requests, or trade.
- **Regular user:** retains their own user-level financial request and trading flows.
- Authorization is enforced by Supabase and repeated in Engine eligibility checks. Hiding Flutter controls is not an authorization boundary.

## Audit findings before correction

The live project had 10 public tables, all with RLS enabled, and 7 RLS policies. The policies were SELECT-only. The authenticated role also had no INSERT, UPDATE, or DELETE table grants on any of the 10 public tables; direct table mutation is denied independently of the RPC role checks.

The following server-side gaps were found:

1. Three private SECURITY DEFINER functions accepted both `admin` and `deputy`:
   - `private.admin_review_transaction_v1`
   - `private.admin_retry_failed_financial_event_v1`
   - `private.admin_enqueue_balance_adjustment_v1`
2. `public.engine_apply_financial_event_v1` also accepted a financial event whose `requested_by` profile was either Admin or Deputy (two authorization checks).
3. `private.request_deposit_v1` and `private.request_withdrawal_v1` accepted any active profile, including Deputy.
4. `public.engine_bootstrap_account_v1` calculated `can_trade` without excluding Deputy.
5. The transaction SELECT policy granted global transaction visibility to active Admin only, not Deputy.

## Applied corrections

- Migration `20261206083008_admin_deputy_read_only_access`:
  - Restricts all three administrative mutation RPCs to active Admin.
  - Restricts Engine financial application of administrative events to events requested by active Admin.
  - Preserves own-transaction access for ordinary users and grants the existing global transaction read surface to active Admin and Deputy.
- Migration `20261206083221_deputy_read_only_request_guard`:
  - Rejects Deputy deposit and withdrawal requests with an English error.
  - Makes Engine bootstrap return `can_trade=false` for Deputy accounts.
- Engine `AccountBootstrapService` independently rejects a snapshot with `profile_role=deputy`, even if a stale or incorrect bootstrap payload says `can_trade=true`.
- No new Supabase tables or columns were added.

## Acceptance test matrix

| Scenario | Expected result |
|---|---|
| Admin reviews deposit/withdrawal | Allowed |
| Admin adjusts balance | Allowed |
| Admin retries failed financial event | Allowed |
| Deputy reads another user's transaction | Allowed |
| Deputy reviews or rejects a transaction | Denied |
| Deputy adjusts a balance | Denied |
| Deputy retries a failed financial event | Denied |
| Deputy submits deposit or withdrawal request | Denied |
| Engine applies a balance event requested by Deputy | Denied; balance/version unchanged |
| Deputy attempts direct transaction UPDATE or DELETE | No row changes |
| Engine bootstrap for Deputy | `can_trade=false` |
| Engine local eligibility receives Deputy role with `can_trade=true` | Denied |
| Regular user deposit/withdrawal flow | Existing behavior preserved |
| Admin financial lifecycle | Existing behavior preserved |

The financial PostgREST smoke script exercises these cases using disposable Auth users and cleans them up. The full CI/PostgREST run is the completion gate; migration application and post-migration schema verification alone do not mark this phase complete.

## Scope boundary

This policy makes Deputy a viewer in the TrustMoney application. It does not remove Admin or regular-user capabilities. Engine internal synchronization RPCs remain service-role-only. Supabase financial tables, user transaction history, and Flutter/Supabase financial flows remain intact.
