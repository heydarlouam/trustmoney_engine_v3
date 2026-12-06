# Financial balance ownership — implemented Supabase contract

Status: implemented in live Supabase and merged into Engine main through PR #12.  
Last verified: 2026-12-06 · Main commit: \`d321dfff\`

This document records the current implementation. Earlier queue-driven Engine designs are superseded.

## Ownership boundary

- Supabase is the only authority that mutates \`trading_accounts.balance\`, financial transaction status, and \`balance_history\` for deposits, withdrawals, refunds, and Admin balance adjustments.
- Python Engine owns trading calculations, order execution, margin/PnL, liquidation decisions, account bootstrap, balance/version reconciliation, and order synchronization.
- Engine must not calculate or apply financial balance deltas.
- Engine has no financial-event consumer, no financial-event polling/lease lifecycle, and no local financial receipt table.
- No new Supabase tables were added.

## Current synchronous financial flows

1. Deposit request: authenticated active user calls \`request_deposit_v1\`; Supabase creates a pending transaction and does not change balance.
2. Deposit review: active Admin calls \`admin_review_transaction_v1\`; Supabase applies approval credit or status-only rejection atomically.
3. Withdrawal request: authenticated active user calls \`request_withdrawal_v1\`; Supabase validates account flatness, available balance and pending registered order intents, then debits the account synchronously.
4. Withdrawal review: active Admin approves status-only or rejects with an exact-once refund, subject to the rejection-time flatness/order-intent guard.
5. Admin adjustment: active Admin calls \`admin_enqueue_balance_adjustment_v1\`; the signed delta is applied synchronously.
6. Failed legacy event retry: active Admin calls \`admin_retry_failed_financial_event_v1\`; the legacy record is revalidated and processed synchronously.

Deputy may read the approved management data but cannot request deposits/withdrawals, review transactions, adjust balances, retry events, or trade.

## Internal financial event ledger

The existing \`financial_events\` table remains. The current direct RPC path creates or uses an internal event, marks it processing, applies it through the owner-only \`engine_apply_financial_event_v1\` implementation, and commits the completed result in the same Supabase transaction.

This table is an audit/idempotency/result ledger after cutover. It is not a queue consumed by Engine. The legacy Engine claim/complete/fail/renew/apply RPC definitions remain for compatibility/history but have no API-role EXECUTE grants.

## Atomic calculation rules

Supabase locks Account → Transaction → Financial Event and validates request identity, account version, transaction linkage, amount, event type, and authorization.

For a balance mutation:

- \`balance_after = balance_before + delta\`
- \`equity = balance_after + floating_pnl\`
- \`free_margin = equity - used_margin - pending_margin\`
- \`margin_level = equity / used_margin * 100\`, or NULL when used_margin is zero.

Supabase writes the account snapshot, increments account version, writes balance history and stores the idempotent event result in the same transaction. Status-only approval/rejection operations do not create an unnecessary balance/version mutation. Negative balance is rejected by this financial path; account liquidation is a separate Engine-owned path.

## Engine reconciliation

- Before a new order, Engine bootstraps the latest authoritative profile/account/active-order snapshot.
- While local active orders exist, the periodic reconciler refreshes the authoritative account version/balance and preserves local floating PnL and local active-order state.
- Account identity, remote active-order set, order identity/terms, and version conflicts fail closed.
- The durable SQLite account snapshot remains after RAM Runtime eviction and after the user has no active orders.

## Verification

- PR #12 is merged.
- Live migrations \`20261206112321\` and \`20261206112802\` are applied.
- The post-apply SQL audit passed.
- Latest mainline Engine CI: \`47676310913\`, success.
- Latest mainline PostgREST financial and order integration: \`47676310905\`, success.
- The integration workflow covers direct deposit/withdrawal requests, Admin review/adjustment/retry, order/pending-fill/liquidation synchronization, idempotency, authorization and disposable-row cleanup.

## Remaining recovery gap

If an external financial mutation increments account_version while an order-sync Outbox event is unresolved, the stale Outbox payload can repeatedly conflict. Current Outbox retries the exact payload and the account reconciler blocks while unresolved Outbox work exists. A deterministic recovery/rebase path is not yet implemented or tested. This is a release gate; do not claim all external-balance reconciliation races are solved.

## Preserved scope

Do not remove financial tables, transaction history, or Flutter financial RPCs. Do not restore Engine access to the legacy financial queue. Do not create new tables without demonstrated need and explicit approval.
