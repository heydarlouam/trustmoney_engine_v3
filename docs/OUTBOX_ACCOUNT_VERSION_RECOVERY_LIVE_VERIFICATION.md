# Outbox account-version conflict recovery — live verification

Date: 2026-12-07  
Project: Supabase `trustmoney_tm` (`jjzrgbbobhpjjduegeal`)  
Engine branch: `fix/outbox-account-version-recovery`  
PR: #24 (draft; not merged or deployed)

## Scope and safety

The user explicitly authorized one isolated disposable test user/account in the main Supabase project for this verification. The probe created only that fixture and its own order records. It did not create tables, alter schema, change policies/functions, or modify any pre-existing user/account/order data.

The fixture was removed after testing. Final verification returned zero rows for its Auth user, profile, trading account, order, order event, balance-history row, financial event, and transaction. Existing project data was not targeted by cleanup.

## Live database probe

1. Created one disposable Auth user. The existing `on_auth_user_created_v2` trigger created its profile and trading account.
2. Seeded only that account with a test balance of 10,000 and verified `engine_bootstrap_account_v1` returned:
   - `schema_contract=engine_first_v1`
   - active user/account and `can_trade=true`
   - leverage 300, account version 1, no active orders.
3. Registered a market-order intent through `engine_register_order_intent_v1`; Supabase returned `status=pending`.
4. Simulated a concurrent external balance mutation on this disposable account (+100) and incremented its remote account version from 1 to 2.
5. Submitted the original sync payload with expected account version 1. The actual `sync_engine_order_result_v1` RPC rejected it with PostgreSQL `P0001` and the exact supported prefix:
   `Account version conflict: expected 1, current 2`.
6. Replayed the same logical order using the freshly bootstrapped remote version 2 and a correctly rebased account snapshot preserving the +100 external balance delta. The RPC succeeded, returned account version 3, and persisted exactly one open order.
7. Replayed the exact same request ID and payload. The RPC returned `idempotent=true` and retained account version 3; no duplicate order or second balance mutation occurred.
8. Called `engine_bootstrap_account_v1` again and verified it returned the open order and the matching account snapshot.
9. Deleted only the disposable fixture's own balance-history row, order event, order, account, profile, and Auth user. A final scoped count query returned zero for every one of those records and for the fixture's financial-event/transaction rows.

## What this proves

- The live Supabase bootstrap, order-intent registration, order-sync conflict detection, successful version-rebased order sync, idempotent replay, and active-order bootstrap contracts are operational against the current database.
- The exact version-conflict error shape used by the Engine recovery classifier is produced by the live RPC.
- A rebase that advances the expected version and carries forward an external balance delta is accepted by the database's financial snapshot validation.
- Exact-payload retry remains idempotent.
- The disposable test data was fully cleaned up.

## What this does not prove

A second, dedicated GitHub Actions test closed the HTTP and Engine/SQLite integration gaps for the single-order market-placement recovery path.

- Workflow: `.github/workflows/outbox-account-version-recovery-live.yml`
- Runner: `scripts/outbox_account_version_recovery_postgrest_smoke.py`
- Run: `47703335738` — success
- Engine CI on the same final code head `7b58c18b04537fb6c3ad93fd3de623f792d338e2`: `47703335742` — success (158 tests, Ruff, Mypy); PR CI `47703340891` — success.

The Action used the actual HTTP PostgREST API, the production `SupabaseEngineClient`, `OutboxDispatcher`, and a real temporary SQLite database. It created a disposable Auth user/account, registered a market-order intent, committed the corresponding local order and version-1 Outbox payload, then independently changed the remote balance by +100 and advanced the remote account version to 2. The real dispatcher received the explicit HTTP `P0001 Account version conflict:`, fetched the fresh bootstrap over HTTP, rebased the SQLite snapshot and Outbox payload, retried the unchanged request ID, and synchronized exactly one open order. Final Supabase account version was 3 and balance was 10099.60.

The Action verified cleanup of the disposable user's Auth record and rows in `order_events`, `liquidation_events`, `balance_history`, `orders`, `trading_accounts`, and `profiles`. The earlier direct-SQL probe also passed. This live Action does not exercise every multi-event FIFO or fail-closed branch; those remain covered by the Engine unit tests.

No migration, schema change, Worker change, deployment, or merge was performed. PR #24 remains draft pending explicit review/approval.
