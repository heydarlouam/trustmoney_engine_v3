# Financial balance ownership transfer — archived pre-cutover design

> **این سند شامل طرح تاریخی قبل از Cutover نهایی است و نباید مراحل اجرایی آن دنبال شود.** قرارداد فعال این است که Supabase عملیات مالی را مستقیماً و تراکنشی انجام می‌دهد؛ Engine هیچ FinancialEvent Worker، Poll، Claim، Lease یا Apply ندارد. برای قرارداد جاری به [`FINANCIAL_WORKFLOW_CUTOVER.md`](FINANCIAL_WORKFLOW_CUTOVER.md) و برای وضعیت پروژه به [`PRODUCTION_MASTER_CHECKLIST.md`](../PRODUCTION_MASTER_CHECKLIST.md) مراجعه شود.

Status: implemented and applied to live Supabase on 2026-12-05/06. The
existing financial queue and withdrawal invariants are preserved; no tables or
columns were added. The new RPC and Engine adapter passed the real PostgREST
financial smoke test (run 47570828448); expanded local-first rejection, insufficient-balance, orphan-transaction, and tampered-amount cases passed in PostgREST run 47570828448.

## Ownership boundary

- Supabase becomes the only authority that mutates `trading_accounts.balance`,
  financial transaction status, and `balance_history` for deposits, withdrawals,
  refunds, and admin adjustments.
- Python Engine remains responsible for trading calculations, order execution,
  margin/PnL, liquidation, local-first ordering checks, and durable queue orchestration.
- Engine must not calculate or apply a financial balance delta. It asks Supabase
  to apply a specific queued event and then stores the authoritative snapshot
  returned by Supabase in SQLite.
- Do not remove the current Engine financial worker until the replacement RPC,
  Engine adapter, recovery path, and live HTTP suite pass.

## Keep the existing queue

Retain the existing `financial_events`, `transactions`, `trading_accounts`,
and `balance_history` tables. The queue is still needed because the Engine must
serialize financial decisions with local-first order intake and may be offline.

Implemented flow:

1. Authenticated user/admin RPC creates the transaction decision and durable
   `financial_events` row, without directly changing balance.
2. Engine claims the event and performs the local-first ordering check.
3. Engine calls a service_role-only Supabase apply RPC with only the event
   request ID and worker identity (not a caller-computed balance snapshot).
4. Supabase locks and validates the account, transaction, and event; computes
   the balance delta itself; atomically updates balance, account metrics,
   transaction state, balance history, and the event receipt.
5. Supabase returns the authoritative account snapshot and idempotent result.
6. Engine commits that returned snapshot to SQLite. It never applies the delta
   a second time.

The applied RPC is
`public.engine_apply_financial_event_v1(p_request_id, p_worker_id,
p_expected_account_version, p_reject_reason)`. It is SECURITY DEFINER with an
empty search_path; execute is revoked from PUBLIC, anon, and authenticated and
granted only to service_role. The old
`engine_complete_financial_event_v1` remains in place for compatibility and
rollback, but the current Engine adapter no longer calls it.

## Event behavior

| Event | Supabase balance action | Transaction behavior |
|---|---|---|
| `deposit_approval` | Add approved amount | Mark completed |
| `deposit_rejection` | No balance delta | Mark rejected |
| `withdrawal_request` | Debit requested amount once | Keep pending; record debit applied |
| `withdrawal_approval` | No balance delta | Mark completed |
| `withdrawal_rejection` | Refund exact debit once | Mark rejected/refunded |
| `balance_adjustment` | Apply signed admin delta | Record completed adjustment |

The current user-visible withdrawal rules remain unchanged:

- Request is refused if any Open or Pending order exists.
- Engine never auto-closes or auto-cancels orders for a withdrawal.
- Debit is applied before admin review; trading is allowed after debit.
- Approval is balance-neutral and can occur with newer orders open.
- Rejection is allowed only if the account is flat at the admin decision.
- Refund is exactly once; orders opened after the decision are preserved.

## Atomic Supabase calculation

Inside the apply RPC, lock rows in the established order: Account → Transaction
→ Financial Event. Validate worker identity, processing state, lease, event type,
transaction ownership/status, request ID, and the current account version.

Supabase computes the post-event snapshot from the locked current row:

- `balance_after = balance_before + delta`
- `equity = balance_after + floating_pnl`
- `free_margin = equity - used_margin - pending_margin`
- `margin_level = equity / used_margin * 100`, or NULL when used_margin is zero

The account version increments only when the balance/account snapshot is changed.
A balance-history row and the event receipt are written in the same transaction.
Approval/rejection status-only events must not create a balance delta or an
unnecessary account-version increment.

Do not trust `p_account_snapshot` from Engine as the source of truth. The Engine
may send a version precondition, but Supabase calculates and returns the result.

## Concurrency and local-first ordering

- The account row lock serializes balance application with order-sync RPCs.
- Withdrawal request still needs the Engine's local-first intake timestamp check
  before calling the apply RPC. This catches an order accepted locally but not
  yet synchronized to Supabase.
- Supabase independently checks the persisted Open/Pending order set and margins
  while holding the same account lock.
- Withdrawal rejection must combine the Engine's local-first check for orders
  accepted before the admin decision with Supabase's locked persisted-order check.
  Orders accepted after the decision must not be closed or invalidated.
- Deposit approval and admin adjustment may coexist with active orders, but
  their account-version change must be reconciled before the Engine commits a
  later order/tick snapshot.
- On an account-version conflict, Engine must fetch the authoritative bootstrap
  snapshot, reconcile SQLite, and re-evaluate the pending local action. It must
  not blindly retry a stale snapshot.

## Offline and recovery behavior

- If Engine is offline, financial events remain pending in Supabase.
- On restart, Engine claims the event, checks local-first ordering metadata,
  and asks Supabase to apply it.
- If the apply response is lost after commit, exact request-ID replay returns
  the stored completed result without a second balance mutation.
- If an event fails before commit, the existing retry/lease/dead-letter lifecycle
  remains available.
- SQLite snapshot update and financial receipt persistence must be atomic locally.

## Verification and remaining safeguards

### Completed with real PostgREST HTTP

- All six financial event types: deposit approval/rejection, withdrawal request,
  withdrawal approval/rejection, and balance adjustment.
- Exact-once balance mutation and balance-history row; duplicate apply returns
  the stored result without a second mutation.
- Insufficient withdrawal balance after a prior queued debit.
- Local-first withdrawal rejection without auto-closing orders.
- Orphan transaction link and mismatched transaction amount fail closed without
  changing account balance or transaction status.
- Retry of exhausted events, account-version behavior, and cleanup of disposable
  Auth users and rows.

### Still required

- Safe isolated-environment tests for global claim, lease renewal, and lease
  expiry; live smoke does not claim the unfiltered production queue.
- True concurrent race tests for withdrawal request vs local-first order intake
  and admin rejection vs a newly accepted order.
- Engine offline queue/restart recovery and a real lost-response fault injection.
- Supabase outage/latency and account-version conflict recovery.
- Operational soak before removing the legacy
  `engine_complete_financial_event_v1` RPC.

The current Engine worker still claims/leases the queue and enforces local-first
order-intent ordering; Supabase alone calculates and mutates the financial
balance. Keep the legacy completion RPC until every deployed Engine instance
uses the new adapter and the new path completes an operational soak.
