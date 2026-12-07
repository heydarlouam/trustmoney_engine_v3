# Supabase contract — Engine-first V3

Target project: `trustmoney_tm` (`jjzrgbbobhpjjduegeal`).

## Engine-only RPCs

- `engine_bootstrap_account_v1(p_user_id)`: cold-start reconciliation. Returns
  profile, account, open/pending orders, and trading eligibility in one
  statement snapshot. A legacy `unresolved_financial_events` response field may
  remain for compatibility; the current Engine deliberately ignores it.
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

- `request_deposit_v1`: authenticated user creates a pending deposit request.
- `request_withdrawal_v1`: authenticated user creates a withdrawal request and
  durable `withdrawal_request` event only if no Open or Pending order exists.
- `admin_review_transaction_v1`: active admin/deputy queues approval or rejection.
- `admin_enqueue_balance_adjustment_v1`: active admin/deputy queues a balance adjustment.
- `admin_retry_failed_financial_event_v1`: active admin/deputy requeues a failed event.

**Current implementation:** `financial_events` remains the durable Supabase
queue. The Engine claims/leases events and checks local-first order intent, but
does not calculate or submit a balance delta or account snapshot. It calls
`engine_apply_financial_event_v1` with request ID, worker lease owner, expected
account version, and (only for a pre-request local order) a rejection reason.
Supabase locks Account → Transaction → Event, validates the lease and event,
calculates balance/equity/free margin/margin level, writes balance history and
transaction status, increments account version only for a balance mutation, and
stores an idempotent result in one transaction. The authoritative snapshot is
returned to Engine for SQLite reconciliation.

The new RPC is applied as migrations `20261205205746`, `20261205210421`, and
`20261205211011`, SECURITY DEFINER with an
empty search_path, and executable only by `service_role`. The legacy
`engine_complete_financial_event_v1` remains temporarily for rollback and older
deployed instances; the current adapter uses only the new RPC.

Direct authenticated writes to accounts, orders, financial events, and transactions
are not part of this contract.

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
