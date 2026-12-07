# Supabase contract — Engine-first V3

Target project: `trustmoney_tm` (`jjzrgbbobhpjjduegeal`).

## Engine-only RPCs

- `engine_bootstrap_account_v1(p_user_id)`: cold-start reconciliation. Returns
  profile, account, open/pending orders, and trading eligibility in one
  statement snapshot. A legacy `unresolved_financial_events` response field may
  remain for compatibility; the current Engine deliberately ignores it.
- `engine_register_order_intent_v1(p_intent)` and
  `engine_reject_order_intent_v1(p_request_id, p_user_id, p_error)`: durable
  local-first place-order intent registration and rejection. These use the
  existing `order_events` table; the subsequent order-sync RPC consumes the
  matching pending intent after validating its identity and exact terms.
- `sync_engine_order_result_v1(p_sync_payload)`: placement, pending modification,
  protection modification, cancel, close, and pending rejection synchronization.
- `sync_engine_pending_fill_v1(p_sync_payload)`: pending-to-open fill synchronization.
- `sync_engine_liquidation_result_v1(p_sync_payload)`: one atomic account-level
  liquidation result.
- Financial mutations are handled by authenticated Supabase RPCs and execute
  synchronously inside Supabase transactions. Legacy Engine financial claim,
  renew, fail, complete, and apply RPC definitions may remain for compatibility,
  but their API-role EXECUTE grants are revoked; the current Engine does not
  consume `financial_events`.

All Engine RPCs require the server-side `service_role` key. It must never be
present in Flutter or Cloudflare Worker code.

## Order synchronization invariants

- A pending order may change `size` and/or `pending_price`. Supabase validates
  instrument min/max/step, persists the new size, and validates the recalculated
  pending-margin snapshot.
- An open order cannot change size or entry price through `modify_order`.
- Size remains immutable during pending fill, cancel, rejection, and close.
- Stop Loss/Take Profit modification remains supported for open and pending orders.
- The Engine checks free margin before changing a pending reservation. Supabase
  independently checks the new size bounds and expected margin/account snapshot.
- Order identity, side, type, leverage, account, and user remain immutable.

## Engine sync event payload rules

- `sync_order` outbox rows call `sync_engine_order_result_v1` with
  `place_order`, `modify_order`, `cancel_order`, `close_order`, or
  `reject_pending_order`.
- `sync_pending_fill` rows call `sync_engine_pending_fill_v1`; the order retains
  its original pending price and client request ID, and carries a unique execution
  request ID plus filled timestamp.
- `sync_liquidation` rows call `sync_engine_liquidation_result_v1` once per
  account. The payload contains every active order exactly once, one liquidation
  UUID, one numeric account snapshot, and quote provenance. For closed markets,
  provenance records `last_known_closed_market`, bid/ask, source, quote timestamp,
  Worker receive timestamp, and Engine receive timestamp.
- The liquidation RPC persists the submitted JSON payload in the existing
  liquidation event record. No additional table or column is required.
- Account snapshot monetary fields are JSON numbers, not quoted decimal strings.
  The Engine serializes Decimal values as exact JSON numeric tokens.
- An Outbox event is marked delivered only after validating request ID, account
  version, event type, order/account identity, and terminal status. An ambiguous
  timeout retries the exact same request ID and payload.

## User/admin financial RPCs — current ownership

Authenticated financial entry points are handled synchronously by Supabase:

- `request_deposit_v1`: creates the authenticated user's pending deposit
  transaction.
- `request_withdrawal_v1`: creates the withdrawal transaction and its
  `withdrawal_request` financial-event receipt, then applies the request
  synchronously inside the same Supabase transaction. It does not hand work to
  the Engine. The withdrawal debit is applied only when the flat-account,
  available-balance, and pending-order-intent checks pass; otherwise the
  request is rejected without a debit.
- `admin_review_transaction_v1`: applies deposit approval/rejection and
  withdrawal approval/rejection synchronously. Withdrawal approval is
  balance-neutral after the earlier debit; rejection applies the permitted
  refund under the withdrawal lifecycle rules below.
- `admin_enqueue_balance_adjustment_v1`: records and applies an Admin balance
  adjustment synchronously.
- `admin_retry_failed_financial_event_v1`: revalidates and retries an eligible
  legacy failed financial event synchronously in Supabase.

**Current implementation:** `financial_events` is a durable Supabase
financial audit, idempotency, and result ledger. It is not an asynchronous
Engine work queue. The authenticated Supabase RPC creates or reuses the event
record and invokes the private `apply_financial_event_now_v1` helper within
the same database transaction. That helper performs the internal transition
through the legacy apply implementation; the legacy Engine-facing claim,
complete, fail, renew, and apply RPCs have their EXECUTE grants revoked for
`PUBLIC`, `anon`, `authenticated`, and `service_role`. The current Engine
does not poll, claim, lease, retry, or consume `financial_events`, and it has
no financial-event processing worker or SQLite financial receipt flow.

Supabase locks and validates the relevant account, transaction, and financial
event; applies the authoritative balance mutation; recalculates the account
snapshot; writes balance history and transaction/event results; and returns
the committed outcome and account snapshot to the caller. Exact request-ID
replays return the stored result rather than applying a second debit, refund,
or adjustment. Admin retry of legacy failed withdrawal events rechecks the
current flat-account, pending-order-intent, and balance requirements before
applying.

The cutover was introduced by migration
`20261206112321_supabase_direct_financial_and_order_intents`; the follow-up
migration `20261206112802_fix_order_intent_client_request_type` corrected the
text/UUID comparison in order-intent synchronization. The cutover audit
`scripts/engine_financial_removal_audit.sql` verifies that the retired
Engine-facing financial RPCs are not executable by API roles, the private
synchronous helper is not externally executable, required Engine trading and
bootstrap RPCs remain executable, and financial history tables remain in
place. These changes do not add a table or column.

Direct authenticated writes to accounts, orders, financial events, and
transactions are not part of this contract.

## Withdrawal lifecycle invariants

- A request is refused if even one Open or Pending order exists at registration.
  Engine never auto-closes or auto-cancels orders for withdrawal.
- The request-time check runs under the `trading_accounts` row lock, the same
  serialization boundary used by Engine order-sync RPCs. Engine also checks
  local-first order-intent timestamps so a previously accepted but unsynchronized
  order cannot slip through.
- The Supabase apply RPC applies the debit before admin review. Trading is
  allowed after the debit; there is no review-period trading hold.
- Admin approval is status-only and balance-neutral. It is allowed even if the
  user opened new orders after the withdrawal request.
- Admin rejection is allowed only when no Open or Pending order exists at the
  decision point. The exact debited amount is refunded once. Orders accepted
  after the rejection decision are preserved and never auto-closed.
- Financial completion replay cannot apply a second debit or refund. Retrying a
  failed rejection rechecks flatness under the account lock and uses a new
  decision timestamp.

## Market state contract

The Engine now consumes `market_state` events and requires a live tick to declare
`marketState: "open"`. It retains the last valid quote for a closed market, defers
that symbol's Pending triggers and SL/TP, and uses the retained quote only for
account valuation and account-wide liquidation. Market orders and manual close
requests are rejected for closed/unknown markets; pending placement and
cancellation/protection changes can continue.

The Price Worker has not yet been updated to emit this contract. Do not deploy the
current Engine branch until the Worker sends the handshake `marketStates` map,
`market_state` events, and `marketState: "open"` on live ticks. See
`docs/MARKET_STATE_CONTRACT.md`.

## Applied migrations and live tests

Live Supabase has 28 registered migrations. Migrations 22–23 fix financial
completion request-id references; migrations 24–25 enable pending-order
size/entry-price modification; migrations 26–28 add and harden the
Supabase-owned financial apply RPC. Their SQL sources are committed under `supabase/migrations`.
No new tables or columns were added.

Latest verification:
- Engine CI: 138 tests passed, Ruff passed, Mypy passed (run `47570828507`).
- PostgREST HTTP integration: order and financial lifecycle, pending size/price
  modification, protection modification, stale-version rejection, manual close,
  cancel, liquidation, exact replay, history query, financial retries, payload
  validation, and cleanup passed (run `47570828448`).
- Live Supabase has 28 registered migrations; repository contains 12 migration
  SQL sources and 16 original historical sources remain missing.
- Post-test row counts: profiles 0, accounts 0, orders 0, transactions 0,
  financial_events 0, order_events 0, liquidation_events 0, balance_history 0,
  wallets 0; instruments remains 7.
- Latest Supabase warning-threshold scan returned no Warning-level issues.
- The full schema-only DDL export awaits the GitHub repository secret
  `SUPABASE_DB_URL`.
## Ownership rules

- Order ingress: Flutter → future Cloudflare Order Worker → Engine HTTP API → SQLite.
- Prices: BiQuote → Cloudflare Price Worker → Engine.
- Supabase is not an order-intake queue and does not calculate trades.
- `order_events` and `liquidation_events` are completed synchronization receipts.
- `financial_events` is an internal Supabase financial audit/idempotency/result
  ledger; it is not polled or consumed by the Engine.
- SQLite account snapshots persist after RAM Runtime eviction.
- Closed/cancelled/rejected local order rows are deleted only after matching
  Supabase synchronization acknowledgement; idempotency receipts remain.
