# Supabase ↔ GitHub synchronization

Project: \`trustmoney_tm\` (\`jjzrgbbobhpjjduegeal\`)  
Last live catalog audit: 2026-12-06

## Current source-of-truth state

The live database catalog currently contains:
- 10 application tables;
- 28 functions across public/private;
- 52 indexes;
- 89 constraints;
- 13 non-internal triggers on public/auth tables;
- 14 RLS policies;
- 0 public/private views;
- 10/10 public tables with RLS enabled.

No deployed Edge Functions, Storage buckets or Realtime-published tables were found. The \`ensure_rls\` event trigger is enabled.

Live Supabase has **33 registered migrations**. The repository tracks **17 migration SQL files**; **16 original historical SQL sources remain missing**. One tracked migration filename differs from the live registry (`20261205121420` live versus `20261205115000` in the repository). Do not apply or rename it until provenance is confirmed.

The tracked `withdrawal_review_policy_v2` SQL also differs from the current live `engine_complete_financial_event_v1` definition (`v_request_id` in the file versus `p_request_id` live). Do not use that file as an exact replay source until its provenance is resolved. Missing SQL must not be guessed or reconstructed as original history.

## Files currently tracked

- \`supabase/config.toml\`: local Supabase CLI configuration.
- \`supabase/seed.sql\`: seven static instrument reference rows only.
- \`supabase/snapshots/migration_history.json\`: recorded migration inventory.
- \`supabase/snapshots/database.types.ts\`: generated public database types.
- \`supabase/snapshots/extensions.json\`: extension inventory.
- A complete \`supabase/snapshots/live_schema.sql\` is **not yet merged into main**. PR #10 is open with a schema-only snapshot for review.

## Snapshot workflow

The scheduled/manual schema snapshot workflow is pull-only (Supabase → GitHub review PR). It exports schema-only DDL and does not apply migrations, export table rows or copy secrets.

The first complete DDL export requires the repository secret \`SUPABASE_DB_URL\`. Use the PostgreSQL connection URI for the active project, preferably the Session Pooler URI if the direct endpoint is not reachable from GitHub-hosted runners.

The workflow must not write to the live database. Review every generated PR before merging. PR #10 remains open and should be reconciled with current main before merge; it is not evidence that the full snapshot is already part of main.

## Safe synchronization rules

- Planned schema changes belong in reviewed SQL migration files.
- Apply reviewed migrations only after isolated tests and explicit approval.
- If an emergency SQL Editor change is made, run the schema snapshot workflow immediately and review the resulting diff.
- Never run \`db reset --linked\` against the production project.
- Never export/commit table data, Auth users, account balances, orders, transactions, event payloads, wallet addresses, Vault contents or credentials.
- Do not automatically deploy GitHub migrations to production until a clean baseline rebuild is verified on a disposable database.

## Migration-history gap

The live project reports 33 migration versions. The repository contains 17 migration SQL files, one of which has a version-prefix mismatch against the live registry. Sixteen original historical SQL sources remain absent. The snapshot can preserve the current schema but cannot recover the exact historical SQL.

Do not delete or rewrite live migration history. If exact source recovery is impossible, create a clearly labelled canonical baseline from a live schema dump and prove a clean isolated rebuild before using it for future fresh environments.
