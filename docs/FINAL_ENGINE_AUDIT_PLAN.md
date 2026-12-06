# TrustMoney Engine V3 — completion and release audit

Audit date: 2026-12-06  
Repository: \`heydarlouam/trustmoney_engine_v3\`  
Main commit: \`d321dfff979abcb08a21c7074b48d43526abc82c\`  
Supabase: \`trustmoney_tm\` (\`jjzrgbbobhpjjduegeal\`)

This checklist is based on current main code, the live Supabase catalog and successful current CI runs. It is not a production-readiness declaration.

## 1. Verified completed capabilities

### Supabase-owned financial operations

- PR #12 is merged.
- Deposit/withdrawal requests, Admin reviews, balance adjustments and failed legacy event retries are handled synchronously by Supabase RPCs.
- The current Engine has no financial-event worker, no financial-event polling/lease loop and no local financial receipt table.
- The five legacy Engine financial RPCs have no API-role EXECUTE grants.
- \`financial_events\` remains as an internal audit/idempotency/result ledger, not an Engine queue.
- Admin financial mutations are active-Admin-only; Deputy is read-only.

### Order and account integration

- Atomic account bootstrap and active-order hydration.
- Local-first place-order reservation through \`engine_register_order_intent_v1\`.
- Order, pending-fill and account-level liquidation synchronization through the three dedicated RPCs.
- Durable SQLite account snapshots, intake, idempotency receipts and Outbox.
- Terminal local order rows are removed only after matching Supabase acknowledgement.
- Supabase account-version and local-order reconciliation while active orders exist.

### Market and trading behavior

- Decimal-only calculations, bid/ask execution, commission/margin/PnL and account metrics.
- Market, limit and stop order placement; pending fills and insufficient-margin rejection.
- SL-before-TP; manual close/cancel; pending size/price and SL/TP modification.
- Seven-symbol market state, feed disconnect invalidation, mixed-market processing, closed-market deferral and first-fresh-price reopen execution.
- Atomic account-level liquidation with per-symbol quote provenance.

### Worker integration

- Worker market-state and feed-status changes are merged to Worker main.
- Engine PR #21 is merged to main.
- Live mixed-market smoke and controlled local disconnect/reconnect tests passed.

## 2. Live Supabase baseline

- 10 application tables; all 10 have RLS enabled.
- 14 SELECT policies; authenticated has no direct table DML grants.
- 28 public/private functions, 52 indexes, 89 constraints, 13 non-internal public/auth triggers.
- 33 registered migrations; 17 applied SQL sources in the repository; 16 original historical sources missing.
- Seven live instrument records match Engine static configuration.
- No Edge Functions, Storage buckets, Realtime-published tables or public/private views were found.
- Only the seven instrument rows exist; the other nine application tables were empty at audit time.
- Four advisor warnings concern multiple permissive SELECT policies; no confirmed authorization bypass was found.

## 3. Latest verification

- Main Engine CI run \`47676310913\`: completed successfully.
- Main PostgREST + management JWT/RLS run \`47676310905\`: completed successfully.
- PR #21 Engine CI run \`47675679534\`: 149 tests, Ruff and Mypy passed.
- Live Worker/Engine mixed-market smoke: \`47675679527\`.
- Controlled local Worker/Engine disconnect/reconnect: \`47675679509\`.
- PR #12 financial/order PostgREST acceptance passed; latest main workflow continues to pass financial and order integration.

## 4. Remaining release gates

### A. Engine/Supabase account-version recovery

A financial mutation can increment Supabase account_version while an Engine order-sync Outbox event is unresolved. The stale Outbox payload then conflicts. Current Outbox retries the same payload and the account reconciler skips accounts with unresolved Outbox work. There is no verified automatic recovery/rebase path. Add deterministic tests and design a safe resolution that preserves exact request idempotency and local order state.

### B. Order correctness

- Complete instrument-specific min/max/step/precision and malformed-payload decision tables across all seven instruments.
- Add a deterministic concurrent race test for pending fill versus SL/TP modification.
- Verify Supabase trigger/RPC and Engine validation reject the same invalid terms.
- Keep the live instrument configuration and Engine static definitions synchronized.

### C. Network and operational resilience

- Supabase disconnect, latency, timeout, rate-limit and recovery fault injection.
- Sustained mixed-load/soak with order ingress, market ticks, Outbox delivery and external financial changes.
- SQLite backup/restore and reconciliation drill.
- Repeatable Worker disconnect/reconnect in GitHub Actions; the local controlled test passed, but the workflow still requires \`PRICE_WORKER_TEST_TOKEN\`.
- Queue depth/backpressure: Engine market tick queue is currently unbounded; \`max_queue_size\` is a warning threshold, not an enforced capacity.
- Queue age, retry, dead-letter, lease expiry and recovery metrics/runbook.
- Multi-host fencing remains deferred; current process lock protects one host/database only.

### D. Product and deployment

- Confirm Flutter consumes synchronous Supabase financial responses and does not wait for Engine financial-event processing.
- Verify Engine runtime deployment and old-runtime shutdown; repository CI does not prove deployment.
- Complete security review and operational runbook.
- Recover 16 missing migration sources verbatim or create a clearly labelled canonical schema baseline and prove a clean isolated rebuild.
- Review PR #10 schema snapshot before merging; it is not yet part of main.
- Review PR #22 read-only security audit documentation; do not infer merge authorization from its green test.

## 5. Explicitly deferred

- Cloudflare Order Worker until Single Engine release gates close.
- Partial Close.
- Multi-Engine/horizontal scaling and distributed multi-host fencing.
- New Supabase tables without demonstrated need and explicit approval.

