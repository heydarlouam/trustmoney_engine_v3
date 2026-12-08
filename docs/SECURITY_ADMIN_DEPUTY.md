# Admin / Deputy authorization contract

Last full live audit: 2026-12-06  
Migration inventory and generated public types revalidated: 2026-12-08  
Project: `trustmoney_tm` (`jjzrgbbobhpjjduegeal`)

## Role boundaries

- **Active Admin:** may read the full management surface and invoke only the explicitly authorized management mutation RPCs.
- **Active Deputy:** read-only across the same global management surface as Admin. Deputy may inspect all profiles, trading accounts, orders, balance history, transactions, and financial/order/liquidation event history. Deputy cannot approve/reject, adjust balances, retry events, initiate deposits/withdrawals, trade, or directly mutate rows.
- **Ordinary user:** may read their own rows and submit their own supported deposit/withdrawal requests.
- **Engine service role:** retains only account bootstrap, order-intent registration/rejection, and order/pending-fill/liquidation synchronization access. It does not consume financial events.

Supabase is the authorization boundary. Flutter visibility controls are not authorization.

## Applied migrations

- `20261206083008_admin_deputy_read_only_access`: restricts administrative financial mutation RPCs and Engine financial apply to active Admin, while preserving the approved global transaction read scope for Admin/Deputy.
- `20261206083221_deputy_read_only_request_guard`: blocks Deputy deposit/withdrawal requests and prevents Deputy trading eligibility through Engine bootstrap.
- `20261206143317_admin_deputy_management_read_access`: adds global management SELECT policies for profiles, trading accounts, orders, balance history, and financial/order/liquidation event history.

The live project reports 33 registered migrations. The repository tracks 17 migration SQL files; 16 original historical sources remain missing. One tracked migration filename differs from the live registry (`20261205121420` live versus `20261205115000` in the repository). Do not apply or rename it until provenance is confirmed, and do not reconstruct the missing historical files.

The tracked `withdrawal_review_policy_v2` source also differs from the current live `engine_complete_financial_event_v1` definition (`v_request_id` in the file versus `p_request_id` live); do not apply or rename it until provenance is confirmed.

## Read-only management enforcement

- All 10 public application tables have RLS enabled.
- Authenticated has SELECT grants but no direct INSERT/UPDATE/DELETE grants on the application tables.
- The seven global management SELECT policies use `private.is_active_management_viewer_v1()`.
- The existing `transactions_select_own_or_admin` policy separately allows own-row reads or reads by an active Admin/Deputy; it does not depend on the seven-policy helper.
- The helper is SECURITY DEFINER with an empty `search_path` and `row_security=off`; it returns true only for the caller's active Admin or Deputy profile.
- Ordinary users retain own-row access to profiles, accounts, orders, balance history, and transactions. They do not receive access to financial/order/liquidation event rows.
- Instruments remain readable to authenticated users; wallets remain limited by the active-wallet policy.

## Mutation and service-role enforcement

- The three administrative mutation RPCs independently require an active Admin:
  - `admin_review_transaction_v1`
  - `admin_retry_failed_financial_event_v1`
  - `admin_enqueue_balance_adjustment_v1`
- `request_deposit_v1` and `request_withdrawal_v1` reject Deputy.
- Engine bootstrap denies trading eligibility to Deputy.
- The five legacy Engine financial claim/complete/fail/renew/apply RPCs remain defined for compatibility/history but have no EXECUTE grant for `service_role`, `anon`, or `authenticated`.
- The current Engine uses `engine_bootstrap_account_v1`, `engine_register_order_intent_v1`, `engine_reject_order_intent_v1`, `sync_engine_order_result_v1`, `sync_engine_pending_fill_v1`, and `sync_engine_liquidation_result_v1`.
- Do not restore Engine access to the legacy financial queue and do not expose service-role credentials to Flutter.

## Verification evidence

- Live read-only security audit: `scripts/admin_deputy_security_audit.sql`; last recorded result PASS, with 10/10 public tables under RLS, 14 SELECT policies, no direct authenticated/anon table DML grants, and seven global management read policies.
- Read-only SQL recheck on 2026-12-08 returned 14 public policies (all SELECT) and zero `INSERT`/`UPDATE`/`DELETE`/`TRUNCATE`/`REFERENCES`/`TRIGGER` grants to `anon` or `authenticated`.
- Isolated Admin/Deputy/User JWT + PostgREST RLS workflow passed: run `47661633400`.
- Financial/order PostgREST integration passed on the Engine phase-3 branch: run `47675684507`.
- The current integration refactor has not rerun tests; final test execution remains deferred until all branch and file reviews are complete.

## Safety constraints

- Do not widen access beyond the approved management read surface.
- Do not add direct authenticated table DML grants.
- Do not add tables for role-access changes.
- Keep Deputy read-only at both RPC and RLS layers.
- Keep financial balance mutation in Supabase; do not reintroduce an Engine financial-event worker.
