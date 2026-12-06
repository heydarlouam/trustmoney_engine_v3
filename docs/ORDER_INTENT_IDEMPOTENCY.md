# Order Intent Idempotency

## Contract

- A new user action must receive a new UUID `request_id`. Three intentional Buy actions are three independent requests when they carry three distinct IDs, even if every other field is identical.
- A network retry of one action must reuse the original `request_id` and the exact original payload.
- Reusing a request ID with a different user, operation, or payload is rejected with HTTP 409.
- A replay of an already accepted request returns its durable original acceptance receipt before mutable market-state checks.
- Replays do not create another SQLite intake row and do not repeat the initial Supabase order-intent reservation.
- The API serializes receipt lookup and first acceptance within the Engine process. The SQLite database's process lock continues to prevent multiple Engine processes from owning the same database.

## Processing semantics

HTTP 202 means the intent was durably accepted for processing; it does not mean the order was filled. The existing intake worker and outbox remain responsible for processing and synchronization. If the initial Supabase reservation fails after local acceptance, the durable unregistered intent remains available to the existing reconciliation path.

## Scope

This change affects only request receipt lookup and API acceptance ordering. It does not deduplicate by symbol, side, size, account, or time window. It does not limit the number of intentional orders, change trading calculations, add Supabase schema, or alter the Worker API contract. The concurrency regression uses eight simultaneous HTTP retries for one ID.

## Verification

The API regression tests submit three identical Buy intents with distinct IDs and confirm all three are accepted and reserved; replay one after the market changes to closed and confirm the original 202 response is returned without another reservation; reject a changed payload that reuses an ID; and submit concurrent retries of one ID to confirm only one durable intake row and one initial Supabase reservation.


## CI evidence

- GitHub Actions push run: `47711072250` — success.
- GitHub Actions pull request run: `47711076632` — success.
- Test suite: `152 passed`.
- Ruff: all checks passed.
- Mypy: no issues found in 25 source files.
- CI code head: `451f59cdfb7a0fc41b97106625c1a39b6436b149`. The subsequent branch update only amended this documentation file.
