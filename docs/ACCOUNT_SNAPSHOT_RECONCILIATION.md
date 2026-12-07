# Account Snapshot Reconciliation — TrustMoney Engine V3

Date: 2026-12-07  
Branch: fix/account-snapshot-reconciliation  
Review: Draft PR #25, stacked on Draft PR #24  
Status: Automated verification passed; not merged or deployed

## Ownership and invariants

- Supabase is authoritative for account balance, Supabase account version, account/profile eligibility metadata, and the active-order set.
- SQLite remains the Engine's durable local account snapshot and operational active-order store.
- The Engine's live floating_pnl is local market-derived state. Periodic reconciliation must not replace it while positions are active.
- Active orders are never replaced with an empty or mismatched remote set. Terminal order history remains in Supabase; this phase does not change terminal-order cleanup.
- Accounts with unresolved Intake or Outbox work are not reconciled until their FIFO work is resolved.
- All account metrics use Decimal; margin-level rounding uses ROUND_HALF_UP.

## Scheduling

| Account state | Reconciliation cadence |
|---|---:|
| At least one local open/pending order | 2 seconds |
| Durable local account snapshot with no local active orders | 30 seconds |

The first idle-account pass runs when the reconciler starts. Both paths share the same per-account lock and validation logic.

## Reconciliation sequence

1. Acquire the per-account Runtime lock.
2. Check for unresolved Intake or Outbox work; if present, skip without mutation.
3. Fetch engine_bootstrap_account_v1 only after acquiring the lock.
4. Validate profile/account presence, account identity, integer account version, active-order collection shape, account formulas, and order-margin totals.
5. If local active orders exist, require an exact remote active-order identity/state/terms match. Update remote balance/version and account eligibility metadata while retaining local orders and local floating PnL.
6. If no local active orders exist, atomically hydrate the remote snapshot and any remote active orders into SQLite. This covers flat accounts and recovery where remote active orders are missing locally.
7. Refresh the RAM Runtime from the committed SQLite state.

## Financial validation

The remote bootstrap account snapshot must satisfy:

- equity = money(balance + floating_pnl)
- free_margin = money(equity - used_margin - pending_margin)
- margin_level = NULL when used margin is zero; otherwise money(equity / used_margin * 100)
- used_margin equals the sum of margins for remote open orders.
- pending_margin equals the sum of margins for remote pending orders.
- A bootstrap with no active orders must not report non-zero floating PnL.

During active-order reconciliation, the remote account's stored floating PnL is validated as part of its own snapshot but is not copied over the Engine's local live floating PnL. The local metrics are recalculated from remote balance plus local floating PnL and the already-validated local margins.

## Fail-closed conditions

- Missing or malformed account snapshot fields.
- Account identity mismatch or malformed/regressing account version.
- Active-order set, identity, status, version, or terms mismatch.
- Account equity/free-margin/margin-level formula mismatch.
- Used/pending margin does not match the active-order margins.
- Same account version with a changed balance.
- Remote margin state differs from local margin state.
- Unresolved Intake or Outbox work (skip; do not overwrite local operational state).

A failure is logged per account and does not prevent other accounts from being reconciled.

## Verification

GitHub Actions Engine CI:

- Run: 47704771555
- Commit: 3c6e26146f59017d28ac6b571ff779a8219d9835
- Tests: **164 passed**
- Ruff: passed
- Mypy: passed (26 source files)

Coverage includes active and idle account reconciliation, remote-order hydration, unresolved-work blocking, lock-before-bootstrap ordering, account formula/margin mismatch, and preservation of local floating PnL and active orders.

The Supabase engine_bootstrap_account_v1 function was inspected read-only to confirm the response contract. No live mutating Supabase test was run for this phase. Tests use the production SQLiteStore with deterministic bootstrap fixtures.

## Change boundaries

- No Supabase schema, migration, policy, RPC, or production row was changed.
- No SQLite schema/table change was introduced.
- No Cloudflare Worker was changed.
- No deployment or merge was performed.
- PR #25 is stacked on PR #24; merge order must remain #24 then #25, with separate approval for each.
