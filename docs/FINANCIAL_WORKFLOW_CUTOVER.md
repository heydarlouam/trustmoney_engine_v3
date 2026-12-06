# Supabase-owned financial workflow — current cutover record

Status: **implemented and merged** through PR #12. Live migrations are applied.  
Main commit: \`d321dfff\` · Last verified: 2026-12-06  
Engine runtime deployment and Flutter consumer confirmation remain separate release gates.

Applied migrations:
- \`20261206112321_supabase_direct_financial_and_order_intents\`
- \`20261206112802_fix_order_intent_client_request_type\`

## Ownership after cutover

| Operation | Owner | Engine responsibility |
|---|---|---|
| Deposit request | Flutter → Supabase | None |
| Deposit approval/rejection | Admin → Supabase | None |
| Withdrawal request/debit | Flutter → Supabase | None |
| Withdrawal approval/rejection/refund | Admin → Supabase | None |
| Admin balance adjustment | Admin → Supabase | None |
| Failed legacy financial event retry | Admin → Supabase | None |
| Account bootstrap | Supabase → Engine | Load authoritative profile/account/active orders |
| Balance/version reconciliation | Supabase → Engine | Merge remote balance/version while preserving local live PnL and active orders |
| Order intent registration | Engine → Supabase | Reserve local-first place-order intent |
| Order execution and sync | Engine → Supabase | Calculate, persist locally, synchronize order result |

Supabase is the only financial balance mutation authority. Engine is not a financial-event queue consumer.

## Financial RPC behavior

### User requests

- \`request_deposit_v1\`: validates active user/account and wallet; creates a pending deposit transaction without changing balance.
- \`request_withdrawal_v1\`: validates active user/account, available balance, flat account/margin conditions, no open/pending orders and no registered pending place-order intent. It creates the transaction and applies the debit synchronously in the same Supabase transaction.
- Withdrawal response indicates Engine processing is not required and returns the authoritative account result/version.
- A rejected withdrawal does not leave a partially applied debit or an orphan pending transaction.

### Admin actions

- \`admin_review_transaction_v1\`: active Admin only. Deposit approval changes balance; deposit rejection is status-only; withdrawal approval is status-only after the debit; withdrawal rejection refunds once and is guarded against active positions/orders and registered pending order intents at decision time.
- \`admin_enqueue_balance_adjustment_v1\`: active Admin only; locks the account and applies the signed delta synchronously.
- \`admin_retry_failed_financial_event_v1\`: active Admin only; revalidates eligible failed legacy events and processes them synchronously.
- Deputy is read-only and is denied all three mutation RPCs and both user financial request RPCs.

### Exactly-once and transaction integrity

- Account → Transaction → Financial Event is the lock order for financial mutation paths.
- Supabase computes balance, equity, free margin, margin level, account version, transaction status, balance history and the durable result inside one database transaction.
- Same-request replay returns the stored result without a second balance mutation. Reusing an ID with conflicting input is rejected.
- The existing \`financial_events\` table is an internal audit/result ledger. The current Engine does not poll, claim, lease, retry or apply its events.
- Five legacy Engine financial RPC definitions remain for compatibility/history but have no API-role EXECUTE grants.

## Engine-side order-intent reservation

- The Engine persists a \`place_order\` request in SQLite, then calls \`engine_register_order_intent_v1\` before returning HTTP 202 and before the Intake worker can claim it.
- The reservation is stored in the existing \`order_events\` table as a pending place-order intent.
- \`engine_reject_order_intent_v1\` marks an unrecoverable local intent rejected.
- \`sync_engine_order_result_v1\` consumes the matching pending intent and converts it to a completed synchronization receipt.
- Withdrawal request and withdrawal rejection lock the same account row and check registered pending place-order intents. This serializes the Supabase-visible reservation with financial mutation.
- The reservation is not a general queue that Engine polls.

## Account snapshot reconciliation

- \`AccountBootstrapService.prepare_new_order\` fetches the latest Supabase snapshot before processing a new order.
- \`AccountSnapshotReconciler\` polls accounts with active local orders every two seconds.
- Remote balance/version updates are merged into SQLite without overwriting local floating PnL or local order state.
- Remote active-order identity, status, version, symbol, side, type, leverage, size, margin, commission and price/protection terms are compared with local active orders.
- Account identity, order-set, order-term and version conflicts fail closed.
- Local account snapshots remain durable when no active orders exist; the next order bootstrap refreshes the snapshot.

## Legacy Engine financial RPC permissions

The live database revokes API-role execution from:
- \`engine_claim_financial_events_v1\`
- \`engine_complete_financial_event_v1\`
- \`engine_fail_financial_event_v1\`
- \`engine_renew_financial_event_v1\`
- \`engine_apply_financial_event_v1\`

The definitions remain in PostgreSQL for controlled compatibility/history. The internal financial apply function is owner-only and is called from Supabase SECURITY DEFINER functions. Current Engine service-role access remains limited to bootstrap, order-intent register/reject, and order/pending-fill/liquidation synchronization.

## Verification evidence

- PR #12 merged: 2026-12-06 12:53 UTC.
- Engine CI on current main commit \`d321dfff\`: run \`47676310913\`, success.
- Current main PostgREST + management JWT/RLS integration: run \`47676310905\`, success.
- The latest PostgREST workflow passed bootstrap, order/pending-fill/liquidation synchronization and idempotency, direct financial request/review/adjustment/retry, and Admin/Deputy/User RLS checks.
- No disposable test rows remained after the integration workflow; seven instrument rows remain.
- No production schema or data changes were made during the current read-only audit.

## Remaining release gates

1. Confirm Flutter consumes synchronous financial RPC response fields and does not wait for Engine processing.
2. Confirm the new Engine runtime is deployed and the old runtime is stopped; deployment is not verified by this repository audit.
3. Add deterministic concurrent tests for withdrawal/order-intent registration and Admin withdrawal rejection versus a newly registered order intent.
4. Add account-version conflict recovery for an external financial mutation racing an unresolved Engine Outbox event. Current Outbox retries the exact old payload while the reconciler blocks on unresolved Outbox work; automatic recovery is not complete.
5. Keep the existing financial tables and history. Do not restore Engine financial queue access or add new tables.

