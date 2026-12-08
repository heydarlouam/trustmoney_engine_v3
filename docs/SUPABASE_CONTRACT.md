# Supabase contract — Engine V3 (verified live)

Last verified: 2026-12-06  
Target project: `trustmoney_tm` (`jjzrgbbobhpjjduegeal`)  
Engine main: `d321dfff979abcb08a21c7074b48d43526abc82c`

This contract is based on the live PostgreSQL catalog and the current Engine adapter/source. It supersedes earlier queue-driven financial workflow descriptions.

## Ownership boundaries

- Supabase owns users, profiles, trading accounts, instruments, financial transactions, balance mutations, balance history, and synchronized order history.
- Python Engine owns trading calculations, market execution, order lifecycle decisions, margin/PnL, and account-level liquidation decisions.
- SQLite is the Engine's durable operational store for account snapshots, active orders, intake, idempotency receipts, market valuation marks, and synchronization Outbox.
- Prices flow BiQuote → Cloudflare Price Worker / Durable Object → Engine. Supabase does not store market prices.
- Flutter calls authenticated Supabase financial RPCs directly. Financial operations do not depend on Engine availability.
- Cloudflare Order Worker remains deferred and, when implemented, is an order-only gateway.

## Current RPC contracts

### Engine service-role endpoints

The current Engine client calls exactly these six RPCs:

- `engine_bootstrap_account_v1(p_user_id)`: returns profile, account snapshot, active orders and trading eligibility.
- `engine_register_order_intent_v1(p_intent)`: records a pending `place_order` reservation in the existing `order_events` table.
- `engine_reject_order_intent_v1(p_request_id, p_user_id, p_error)`: marks an unrecoverable local intent rejected.
- `sync_engine_order_result_v1(p_sync_payload)`: placement, pending modification, protection modification, cancel, close and pending rejection synchronization.
- `sync_engine_pending_fill_v1(p_sync_payload)`: pending-to-open fill synchronization.
- `sync_engine_liquidation_result_v1(p_sync_payload)`: one atomic account-level liquidation result.

These six functions are SECURITY DEFINER with a fixed empty search_path and are executable by service_role. They are not executable by anon/authenticated.

The bootstrap response retains a legacy `unresolved_financial_events` compatibility field. Current Engine code deliberately ignores it; it does not restore a financial-event worker.

### Authenticated financial endpoints

- `request_deposit_v1`: active authenticated user creates a pending deposit transaction. Balance is unchanged until Admin review.
- `request_withdrawal_v1`: active authenticated user requests a withdrawal. The account is locked, eligibility/flatness/balance are checked, and the debit is applied synchronously within Supabase.
- `admin_review_transaction_v1`: active Admin only; deposit/withdrawal approval or rejection.
- `admin_enqueue_balance_adjustment_v1`: active Admin only; applies the signed balance adjustment synchronously.
- `admin_retry_failed_financial_event_v1`: active Admin only; retries an eligible failed legacy event under current account/order guards.

Public wrappers are SECURITY INVOKER functions. Their private SECURITY DEFINER implementations enforce caller identity, active status, and role. Deputy is read-only and cannot submit deposit/withdrawal requests or invoke administrative mutations.

## Account-version sequencing

The account version is shared by the Engine Outbox and Supabase financial workflows. Each successful `sync_engine_order_result_v1`, `sync_engine_pending_fill_v1`, and `sync_engine_liquidation_result_v1` increments it once. Direct financial mutations increment it when they change the authoritative balance snapshot; status-only transaction approval/rejection does not. Consequently, an external financial mutation can invalidate the expected version of an already queued Engine Outbox event, and the Engine must rebase the ordered local event ledger safely before retrying.

## Financial ownership after cutover

The current Engine contains no FinancialEventWorker, financial-event polling/claim/lease loop, or local financial-event receipt table.

- Deposit request creates a pending transaction; it does not change balance.
- Deposit approval applies the credit synchronously in Supabase; rejection is status-only.
- Withdrawal request creates the transaction and internal financial event, applies the debit synchronously, and returns the resulting account snapshot/version.
- Withdrawal approval is status-only; rejection refunds the exact prior debit once and is guarded against active orders at decision time.
- Admin balance adjustment is applied synchronously.
- `financial_events` remains as an internal audit/idempotency/result ledger. New financial RPCs process their internal event in the same database transaction. The current Engine does not consume this table.
- Five legacy Engine financial claim/complete/fail/renew/apply RPC definitions remain for controlled compatibility/history, but their API-role EXECUTE grants are revoked. The internal apply function is owner-only and is called inside Supabase SECURITY DEFINER functions.

Financial snapshot formulas:

- `equity = balance + floating_pnl`
- `free_margin = equity - used_margin - pending_margin`
- `margin_level = equity / used_margin * 100`, or NULL when used_margin is zero.

Supabase increments `account_version` for every successful Engine order, pending-fill, and account-level liquidation synchronization because each commits an authoritative account snapshot. Direct financial mutations also increment it when the balance snapshot changes; status-only approval/rejection operations do not increment it.

## Order intent and synchronization semantics

- The Engine first persists a local place-order request, then calls `engine_register_order_intent_v1` before returning HTTP 202 to its upstream caller or allowing the intake worker to claim it.
- `order_events` stores this pending place-order reservation. It is not a general queue polled by Engine.
- The matching sync RPC converts the reservation into a completed order synchronization receipt. Rejection uses the same existing event record.
- Supabase withdrawal request and withdrawal rejection lock the account and check the registered pending place-order reservation. The lock serializes the Supabase-visible reservation with financial mutation.
- `order_events` and `liquidation_events` are synchronization/reservation records, not user order-history tables. Durable order history is in `orders`.

Order sync event types accepted by the current Engine adapter are `place_order`, `modify_order`, `cancel_order`, `close_order`, and `reject_pending_order`; pending fills and liquidation use their dedicated RPCs.

## Trading data contract

The live seven instrument rows match Engine's static definitions:

| Symbol | Contract | Min/max/step | Precision |
|---|---:|---|---:|
| XAUUSD | 100 | 0.01 / 1.00 / 0.01 | 2 |
| XAGUSD | 100 | 0.01 / 1.00 / 0.01 | 3 |
| BTCUSD | 1 | 0.01 / 1.00 / 0.01 | 2 |
| ETHUSD | 1 | 0.01 / 1.00 / 0.01 | 2 |
| UKOIL | 1000 | 0.01 / 1.00 / 0.01 | 3 |
| USOIL | 1000 | 0.01 / 1.00 / 0.01 | 3 |
| US30 | 1 | 0.01 / 1.00 / 0.01 | 2 |

The values currently match, but they are duplicated between Supabase seed/data and Engine static configuration. Future changes must update both and include a comparison test.

Account/order monetary values are stored as `numeric(24,8)`; size as `numeric(12,4)`. Engine calculations use Decimal and serializes numeric JSON tokens without binary-float conversion.

## Market-state contract

The Worker main emits a connected handshake with a seven-symbol `marketStates` map, `feed_status` transitions, `market_state` transitions, and live ticks with `marketState: "open"`. The Worker invalidates market state while upstream SignalR is unhealthy and accepts ticks only when BiQuote REST reports the symbol open.

Engine PR #21 is merged into main. Engine consumes feed status and market state, retains per-symbol valuation marks in SQLite, defers pending triggers and SL/TP while closed/unknown, and uses the first fresh live price after reopen. Account-level liquidation remains atomic; stale/unknown open-position symbols block liquidation.

## RLS and table access

- All 10 public tables have RLS enabled.
- Authenticated has SELECT but no direct table DML grants.
- Admin and Deputy have the approved global management read scope.
- Regular users remain own-row scoped except shared instruments and active wallets.
- Financial/order/liquidation event tables are visible only to active management viewers.
- Admin financial mutations are RPC-only and active-Admin-only.
- No anon table read access was found.

## Live migration and test state

- Live Supabase has 33 registered migrations.
- The repository tracks 17 migration SQL files; 16 original historical SQL sources remain missing.
- One tracked migration filename differs from the live registry: live `20261205121420_withdrawal_review_policy_v2` versus repository `20261205115000_withdrawal_review_policy_v2.sql`. Do not apply or rename it until provenance is confirmed.

The tracked `withdrawal_review_policy_v2` file also differs from the current live `engine_complete_financial_event_v1` body (`v_request_id` in the file versus `p_request_id` live); it must not be treated as the exact applied source until provenance is confirmed.
- Engine CI on main `d321dfff`: run `47676310913`, success.
- PostgREST and management JWT/RLS integration on the same main commit: run `47676310905`, success.
- No new tables or columns were introduced by the latest Engine market-state phase.

## ## Account-version conflict recovery — implemented in Engine PR #24

PR #24 added a fail-closed recovery path for explicit Supabase `P0001` account-version conflicts:

- Engine fetches a fresh authoritative bootstrap while holding the per-account lock.
- It replays every unresolved per-user FIFO Outbox transition against the remote active-order snapshot.
- It validates identity, order versions and final states, balance deltas, margins, and account formulas.
- It atomically rebases the local SQLite account snapshot and unresolved Outbox account versions without changing request IDs or order transitions.
- Unsafe order/margin/version mismatches, malformed state, negative non-liquidation balance, and racing external balance changes during liquidation fail closed.

A dedicated live PostgREST integration run passed the single market-placement conflict path with the production Supabase client, Outbox dispatcher, and SQLite store. Multi-event FIFO and fail-closed edge cases have unit regression coverage; full regression and cross-service acceptance remain in the final test stage.

## Explicit non-goals

No price storage in Supabase, no Engine financial-event worker, no new financial tables, no multi-Engine deployment, no Partial Close, and no Cloudflare Order Worker until the Single Engine release gates are approved.
