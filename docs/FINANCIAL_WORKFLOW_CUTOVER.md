# Supabase-Owned Financial Workflow Cutover

Status: financial cutover migrations are recorded as applied; PR #12 is merged to main and PostgREST acceptance is documented as passed. Flutter consumer confirmation and Engine production deployment remain separate release gates. See the root `PRODUCTION_MASTER_CHECKLIST.md` for current project status.
Applied migrations:
- `20261206112321_supabase_direct_financial_and_order_intents`
- `20261206112802_fix_order_intent_client_request_type`

Related PR: [#12 — Move financial workflows into Supabase](https://github.com/heydarlouam/trustmoney_engine_v3/pull/12)

## Ownership after cutover

| Operation | Owner | Engine responsibility |
|---|---|---|
| Deposit request | Flutter → Supabase | None |
| Deposit approval/rejection | Admin → Supabase | None |
| Withdrawal request/debit | Flutter → Supabase | None |
| Withdrawal approval/rejection/refund | Admin → Supabase | None |
| Admin balance adjustment | Admin → Supabase | None |
| Failed financial event retry | Admin → Supabase | None |
| Account bootstrap | Supabase → Engine | Load authoritative profile/account/active orders |
| Balance/version reconciliation | Supabase → Engine | Merge remote balance/version while preserving local live PnL and active orders |
| Order intent registration | Engine → Supabase | Reserve local-first place-order intent |
| Order execution and sync | Engine → Supabase | Calculate, persist locally, synchronize order result |

Supabase remains the authority for financial balance mutation and transaction history. The Engine is not a financial-event queue consumer.

## Financial RPC behavior

### User requests

- `request_deposit_v1`: validates active user/account and wallet; creates a pending deposit transaction. It does not change balance.
- `request_withdrawal_v1`: validates active user/account, available balance, zero used/pending margin and floating PnL, no active orders, and no pending local-first place-order intent. It creates the transaction and financial event and applies the debit in the same Supabase transaction.
- A withdrawal response now includes `engine_processing_required=false`, its final request outcome, account version, and account snapshot. The debit does not wait for Engine availability.
- If the withdrawal cannot be applied due to insufficient balance, Supabase rejects the request atomically and does not leave a pending withdrawal transaction.

### Admin actions

- `admin_review_transaction_v1`: approves/rejects a pending deposit or withdrawal synchronously. Deposit approval changes balance; deposit rejection is status-only; withdrawal approval is status-only after the debit; withdrawal rejection refunds once and is blocked while positions, pending orders, or pending order intents exist.
- `admin_enqueue_balance_adjustment_v1`: locks the account and applies the delta synchronously.
- `admin_retry_failed_financial_event_v1`: applies a failed legacy event synchronously. Withdrawal retries are guarded against active orders and pending order intents; legacy withdrawal-request retries also revalidate flat-account and balance requirements.
- All three management mutation RPCs require an active Admin. Deputy is view-only.

### Exactly-once and transaction integrity

- Account → Transaction → Financial Event is the lock order for financial mutation paths.
- The Supabase function computes balance, equity, free margin, margin level, account version, transaction status, balance history, and durable result inside one database transaction.
- RPC retries with the same request ID and identical input return the stored result. Reusing an ID with different input fails.
- Withdrawal rejection and retry cannot race past a registered local-first order intent.
- No new Supabase tables are created. Existing `financial_events`, `transactions`, and `balance_history` remain.

## Engine-side order-intent reservation

The Engine persists a `place_order` request in SQLite first, then registers the same request ID and terms in Supabase through `engine_register_order_intent_v1`. The intake worker cannot claim a place-order request until the Supabase reservation is confirmed.

- `engine_register_order_intent_v1` is service-role-only and validates active profile/account identity and order-intent shape.
- `engine_reject_order_intent_v1` is service-role-only and marks a failed local intent rejected in the existing `order_events` table.
- `sync_engine_order_result_v1` consumes the matching pending intent and converts it to a completed synchronization receipt. Exact request identity and order terms must match.
- Supabase withdrawal request and withdrawal rejection lock the same account row and check for pending place-order intents. This serializes the race with order registration.
- Failed local intake can be retried: SQLite resets its reservation state, the Engine re-registers the same request ID, and Supabase reopens the matching rejected intent idempotently.

The existing `order_events` table is reused. No new queue table is introduced.

## Account snapshot reconciliation

- `AccountBootstrapService.prepare_new_order` fetches the latest Supabase snapshot before processing a new order.
- `AccountSnapshotReconciler` polls accounts with active local orders every two seconds.
- A remote balance/version update is merged into SQLite without overwriting local floating PnL or local order state.
- The remote active-order set, identity, status, version, symbol, side, type, leverage, size, margin, commission, and price/protection terms are compared with local active orders.
- Account identity, margin, order-set, or order-term conflicts fail closed and are logged; they are not silently overwritten.
- The local account snapshot remains durable even when there are no active orders. The next order bootstrap refreshes it from Supabase.

## Legacy Engine financial RPC permissions

The migration revokes `service_role` execute access from:

- `engine_claim_financial_events_v1`
- `engine_complete_financial_event_v1`
- `engine_fail_financial_event_v1`
- `engine_renew_financial_event_v1`
- `engine_apply_financial_event_v1`

The function definitions remain for controlled rollback/history, but Engine service-role clients cannot invoke them after cutover. The internal `private.apply_financial_event_now_v1` helper is also not executable by API roles; it is called only inside Supabase SECURITY DEFINER RPCs.

Engine service-role access remains for bootstrap, order/pending-fill/liquidation synchronization, and order-intent register/reject operations.

## Verification

### Migration dry run and live apply

On 2026-12-06, the migration was executed inside a transaction with the cutover audit SQL and then rolled back. Result:

- Migration DDL and function rewrites completed without error.
- `scripts/engine_financial_removal_audit.sql` returned `PASS`.
- 5 legacy financial RPCs identified.
- 10 public tables retained.
- 8 `order_events` indexes after adding the pending place-order index.
- The dry run was rolled back without changing live schema.
- The migration was subsequently applied using the Supabase migration workflow and is recorded as `20261206112321`.
- Post-apply `scripts/engine_financial_removal_audit.sql` returned `PASS` against the live database.

### First live integration finding and correction

The first PostgREST run reached the order synchronization tests and found a PostgreSQL type mismatch: `orders.client_request_id` is `text`, while the sync function parsed the request ID as `uuid`. The comparison failed with `operator does not exist: text = uuid`.

Corrective migration `20261206112802_fix_order_intent_client_request_type` was applied. It changes both intent-match comparisons to compare `client_request_id` with `v_request_id::text`. The post-apply SQL audit verifies both casts and returns `PASS`.

The complete rerun passed: workflow `47644175627` verified bootstrap, order/pending-fill/liquidation synchronization and idempotency, direct financial request/review/adjustment/retry, Deputy restrictions, legacy Engine financial RPC revocation, tampered/orphan event guards, exact-once balance changes, and disposable-user cleanup. After cleanup, profiles, accounts, orders, order events, transactions, financial events, balance history, and wallets all returned to zero rows; seven instruments remained.

### Required final acceptance

1. Engine CI: all tests, Ruff, Mypy.
2. Real PostgREST integration:
   - direct deposit request and Admin approval/rejection;
   - synchronous withdrawal debit, approval, rejection/refund;
   - direct balance adjustment and failed-event retry;
   - idempotent replay at each public RPC boundary;
   - Deputy denial and Admin success using real JWTs;
   - service_role denied legacy Engine financial RPCs;
   - forged Deputy-requested, tampered amount, and orphan-transaction events fail without account mutation;
   - order intent versus withdrawal and withdrawal-rejection race;
   - cleanup of all disposable Auth users and rows.
3. Execute `scripts/engine_financial_removal_audit.sql` after migration.
4. Confirm no pending/processing legacy financial events remain and stop the old Engine version before deploying the new one.
5. Confirm Flutter handles synchronous RPC responses and does not wait for Engine financial-event processing.

## Verified result

- Engine CI `47643406550`: 122 tests passed, Ruff passed, Mypy passed.
- Supabase PostgREST integration `47644175627`: all three HTTP test steps passed.
- Post-apply financial cutover audit: `PASS`.
- Post-test data cleanup: zero disposable rows in profiles, accounts, orders, order_events, transactions, financial_events, balance_history, and wallets; seven instruments retained.
- PR #12 is ready for review but not merged. The new Engine runtime has not been deployed.

## Cutover safety

- Do not apply the migration while an old Engine financial worker is still running.
- Before cutover, inspect pending/processing/failed legacy `financial_events`; reconcile or explicitly resolve them. Do not silently drop them.
- Stop the old Engine, apply the reviewed migration, run the post-migration audit and PostgREST smoke, then deploy the new Engine.
- Do not delete Supabase financial tables, transaction history, or Flutter flows.
- The migration is applied, but PR #12 remains a draft until the real PostgREST integration test passes and the Flutter RPC response contract is reviewed. Do not deploy the new Engine yet.
