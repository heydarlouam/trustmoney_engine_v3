# TrustMoney Engine V3 — Project Goals & Live Progress

Last reviewed: 2026-12-06  
Repository: \`heydarlouam/trustmoney_engine_v3\`  
Current main: \`d321dfff979abcb08a21c7074b48d43526abc82c\`  
Operating target: **Single Engine instance**

This dashboard is reconciled against the live Supabase catalog and current main code. Historical phase notes remain in \`docs/IMPLEMENTATION_STATUS.md\`.

## 1. Product goal

Finish and verify one reliable Python demo-trading Engine. Supabase remains the system of record for users, accounts, instruments, financial transactions and synchronized order history. Engine owns market-driven trading decisions and durable order state.

## 2. Scope decisions

| Area | Current decision |
|---|---|
| Engine deployment | One active Engine process using one durable SQLite database |
| Multi-Engine / horizontal scaling | Deferred |
| Multi-host distributed fencing | Deferred |
| Trading calculations and order lifecycle | Python Engine |
| Market prices | BiQuote → Cloudflare Price Worker / Durable Object → Engine; never stored in Supabase |
| Deposits, withdrawals and Admin financial changes | Flutter ↔ Supabase directly |
| Account balance used by trading | Engine bootstraps/reconciles authoritative Supabase snapshot |
| Order intent | Engine SQLite intake plus Supabase reservation in existing \`order_events\` |
| Cloudflare Order Worker | Deferred until Single Engine release gates close |
| Partial Close | Deferred |

## 3. Verified baseline

| Item | Current verified state |
|---|---|
| Main commit | \`d321dfff\` |
| PR #12 financial cutover | Merged |
| PR #21 market-state integration | Merged |
| Engine CI on main | Run \`47676310913\`, success |
| Supabase PostgREST + management JWT/RLS | Run \`47676310905\`, success |
| PR #21 Engine test suite | 149 tests, Ruff and Mypy passed |
| Live Supabase migrations | 33 |
| Migration SQL sources in repository | 17 |
| Original migration sources missing | 16 |
| Live instruments | 7; values match Engine static definitions |
| Public application tables | 10; all RLS enabled |

## 4. Capability status

| Capability | Status | Notes |
|---|---|---|
| Decimal trading calculations | Implemented/tested | PnL, commission, margin and account metrics |
| Market/pending orders | Implemented/tested | Market, limit, stop, fill and insufficient-margin rejection |
| Order modification | Implemented/tested | Pending size/price and open-order SL/TP |
| Manual close/cancel | Implemented/tested | Durable intake and Supabase sync |
| Order history synchronization | Implemented/tested | Terminal history retained in Supabase |
| Account-level liquidation | Implemented/tested | Atomic operation and idempotent Supabase receipt |
| SQLite crash recovery | Implemented/tested | Hard process-kill tests for intake, Outbox and uncommitted transaction |
| Capacity stress | Implemented/tested | 32 accounts, 96 open orders, bounded account worker concurrency |
| Market open/closed protocol | Merged/tested | Worker protocol and Engine PR #21 are in main |
| Financial workflow removal | Merged/tested | PR #12; Supabase owns financial mutations |
| Admin/Deputy access | Applied/tested | Admin mutation, Deputy global read-only |
| Engine production deployment | Not verified | Deployment cutover remains open |
| Flutter synchronous financial response | Not verified | External consumer confirmation remains open |

## 5. Completed phases

### Phase A — Financial ownership cutover

Completed in main through PR #12. Engine financial-event worker and receipt orchestration were removed. Supabase direct financial RPCs, role restrictions, idempotency and PostgREST acceptance passed. Existing financial tables remain. No new tables were added.

### Phase B — Market-state integration

Completed in main through PR #21. Worker PRs #2/#3 and Engine PR #21 are merged. Worker publishes feed transitions and authoritative per-symbol market state; Engine invalidates stale sessions, supports mixed market states, persists valuation marks and gates atomic liquidation.

Evidence:
- Worker + Engine live mixed-market smoke: \`47675679527\`.
- Controlled local Worker + Engine disconnect/reconnect: \`47675679509\`.
- Engine CI for PR #21: \`47675679534\`, 149 tests, Ruff and Mypy passed.
- Latest main CI and PostgREST/RLS: \`47676310913\` and \`47676310905\`, both success.

## 6. Remaining Single Engine release gates

1. **External balance / Outbox conflict recovery:** an external financial mutation can increment account_version while an order-sync Outbox event is unresolved. The stale payload is retried and reconciliation is blocked by unresolved Outbox. Design and test safe recovery.
2. **Instrument boundaries:** complete min/max/step/precision and malformed-payload decision tables across all seven instruments; compare Supabase live values with Engine static definitions.
3. **Concurrency:** deterministic race test for pending fill versus SL/TP modification.
4. **Network resilience:** Supabase outage, timeout, rate limit, reconnect and ambiguous response fault injection.
5. **Restore and soak:** SQLite backup/restore reconciliation and sustained mixed-load/soak tests.
6. **Market queue capacity:** Engine queue is currently unbounded; \`max_queue_size\` only triggers a warning. Add backpressure/capacity enforcement.
7. **Security and operations:** final SECURITY DEFINER/request-boundary review, monitoring, queue-age visibility and operational runbook.
8. **Flutter/deployment:** confirm synchronous financial response handling; verify Engine deployment and old-runtime shutdown.
9. **Migration reproducibility:** recover 16 missing original migration SQL sources verbatim or prove a canonical schema baseline on an isolated database.
10. **Schema snapshot:** PR #10 remains open and must be reconciled with current main before merge. PR #22 is an open read-only audit/documentation PR; no merge is implied here.

## 7. Explicitly deferred

- Cloudflare Order Worker until Single Engine gates close.
- Partial Close.
- Multiple Engine instances, horizontal scaling and distributed multi-host fencing.
- New Supabase tables without demonstrated need and explicit approval.

## 8. Trading invariants to preserve

- Decimal-only financial calculations.
- Leverage comes from the account snapshot (default 300).
- \`equity = balance + floating_pnl\`.
- \`free_margin = equity - used_margin - pending_margin\`.
- \`margin_level = equity / used_margin * 100\`, or NULL when used margin is zero.
- Market buy uses ask; market sell uses bid. Closing buy uses bid; closing sell uses ask.
- Stop Loss is evaluated before Take Profit.
- Closed/unknown markets reject market execution/manual close and defer pending triggers/SLTP until first fresh tick after reopen.
- Liquidation is account-wide and atomic; stale/unknown open-position symbols block the entire operation.
- Terminal order history remains durable in Supabase; local operational rows are deleted only after confirmed synchronization acknowledgement.

## 9. Progress update rules

For every completed phase, record exact commit/PR, CI run IDs, Supabase evidence, cleanup result, what changed, what did not change and remaining blockers. Never mark a task complete based only on code presence.
