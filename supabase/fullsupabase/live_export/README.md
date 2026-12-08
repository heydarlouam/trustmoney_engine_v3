# Live Supabase snapshot

Captured directly from **trustmoney_tm** (`jjzrgbbobhpjjduegeal`) at `2026-12-08T03:29:08.549Z`.

- Region: `ap-southeast-2`; PostgreSQL: `17.12.0.002`; status: `ACTIVE_HEALTHY`.

## Files
- `inventory.json`: all discovered non-system schemas/relations, complete verbose metadata for public/private tables, migrations, extension catalog, Edge Functions, and Storage bucket count.
- `database.types.ts`: generated from live public/private schemas.
- `routines.sql`: all 28 custom routines in public/private.
- `catalog.sql`: 89 constraints, 52 indexes, 14 RLS policies and 25 non-internal triggers.
- `reference_data.sql`: 7 live instrument reference rows.

## Sensitive-data exclusions
Customer/profile/account/transaction/order/event rows, Auth user records, password hashes, refresh/session tokens, MFA material, Vault secret values and credentials are intentionally not copied into GitHub. Supabase-managed internal schemas are inventoried but not recreated as portable DDL. Binary Storage objects are not included. Storage buckets: 0; Edge Functions: 0.

## Backup limitation
The live connection does not provide a physical pg_dump of provider-managed internals, WAL, binary Storage objects or secret values. This is a live schema/catalog snapshot plus safe reference data, **not a restorable full-project backup**.
