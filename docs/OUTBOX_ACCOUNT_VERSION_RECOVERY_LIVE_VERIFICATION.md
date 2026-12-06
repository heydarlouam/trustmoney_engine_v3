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

This was a direct database-function probe through the Supabase SQL integration, not an HTTP PostgREST round trip and not a live Python Engine process executing its SQLite Outbox dispatcher against the project. The Engine-side recovery algorithm and dispatcher integration are covered by the branch's automated tests. Latest Engine CI on commit `ae2d10d49ecc5a0b935c69eebf09736114484ad6` passed all steps: 158 tests, Ruff, and Mypy across 26 source files (run `47701884714`). HTTP PostgREST and live Engine/SQLite dispatcher verification remain outstanding.

No migration, schema change, Worker change, deployment, or merge was performed. PR #24 remains draft pending explicit review/approval.
