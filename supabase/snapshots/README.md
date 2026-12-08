# Live Supabase inventory snapshot

Last refreshed: 2026-12-08  
Project: `trustmoney_tm` (`jjzrgbbobhpjjduegeal`)  
Region: `ap-southeast-2` · PostgreSQL 17.12

This directory contains read-only generated metadata for the live Supabase project. It is not a migration source and must never be applied as DDL.

## Current inventory

- 10 application tables in `public`; all 10 have RLS enabled.
- 28 functions across `public` and `private` (last full catalog audit: 2026-12-06).
- 14 RLS policies; all are SELECT policies (last full catalog audit: 2026-12-06).
- 51 indexes and 89 constraints (last full catalog audit: 2026-12-06).
- 13 non-internal triggers on public/auth tables and 7 event triggers (last full catalog audit: 2026-12-06).
- 33 registered migrations, verified from the live project on 2026-12-08.
- 17 migration SQL files are tracked in this repository; 16 original historical sources remain missing.
- One tracked migration filename differs from the live registry version: live `20261205121420_withdrawal_review_policy_v2` versus repository file `20261205115000_withdrawal_review_policy_v2.sql`. Do not apply or rename it until provenance is confirmed.

The body of that tracked file also differs from the current live `engine_complete_financial_event_v1` definition (`v_request_id` in the file versus `p_request_id` live). It is not safe to assume it is the exact applied source.
- No Edge Functions, Storage buckets, Realtime-published tables, or application views were present in the last full audit.
- Installed extensions: `pgcrypto`, `uuid-ossp`, `supabase_vault`, `pg_stat_statements`, and `plpgsql`.

## Application tables and observed rows

| Table | Rows |
|---|---:|
| profiles | 0 |
| trading_accounts | 0 |
| instruments | 7 |
| orders | 0 |
| order_events | 0 |
| balance_history | 0 |
| liquidation_events | 0 |
| wallets | 0 |
| transactions | 0 |
| financial_events | 0 |

The seven instrument records are the only application rows observed. The live audit also observed zero Auth users. No user records, credentials, wallet addresses, account balances, orders, financial transactions, event payloads, secrets, or other application row data are included in these generated files. `seed.sql` contains only the seven static instrument reference rows.

## Generated files

- `database.types.ts` was regenerated from the live `public` schema on 2026-12-08. It includes the current `engine_register_order_intent_v1` and `engine_reject_order_intent_v1` RPC signatures as well as the retained legacy function definitions.
- `migration_history.json` was regenerated from the live migration registry on 2026-12-08 and contains all 33 registered versions.
- `extensions.json` records the installed extension inventory.
- `live_schema.sql` is not currently committed on this branch. A separate branch contains a 10,181-line schema-only pg_dump that also includes platform-managed `auth`, `storage`, and `vault` objects and historical financial RPC definitions. It is not a deployable migration and has not been copied into this integration branch.

## Reproducibility and safety

- `../config.toml` identifies the project and local Supabase CLI configuration.
- `../seed.sql` seeds only the seven static instrument reference rows.
- The schema-sync workflow can refresh generated metadata from the configured live project.
- Never reconstruct the 16 missing historical migration sources from the current schema.
- Never apply a generated snapshot as a migration. Platform-managed schemas and extension-owned objects may have environment-specific dependencies; a clean local rebuild must be tested separately before any deployment plan is considered.
