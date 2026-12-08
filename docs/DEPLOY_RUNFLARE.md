# Runflare Deployment — TrustMoney Engine V3

This document prepares the Engine container for the Runflare Docker service. It
does not authorize or perform a deployment. The test service can be disposable;
the persistent disk is only a storage mount and must be attached to the service
before the Engine starts.

## Container contract

| Setting | Value |
|---|---|
| Build method | Dockerfile in repository root |
| Container port | `3000` |
| Bind address | `0.0.0.0` |
| Persistent disk mount | `/data` |
| SQLite file | `/data/trustmoney-engine.sqlite3` |
| Health endpoint | `/health` |
| Readiness endpoint | `/ready` |
| Process model | One Engine process / one replica |

The entrypoint verifies that `TM_DATABASE_PATH` remains inside `/data`, makes
the mounted directory writable by the unprivileged `engine` user, then starts
Uvicorn. SQLite WAL files are created beside the database file and therefore
remain on the same persistent disk.

**Important:** attach the Runflare persistent disk to the application at exactly
`/data`. Do not mount it over `/app`. Do not run multiple replicas against the
same SQLite file. The Engine's SQLite process lock is designed for one active
process, not horizontally scaled replicas.

## Runflare environment variables

Set these in Runflare's secret/environment-variable UI. Never commit actual
values to Git or paste them into logs.

Required:
- `TM_ENGINE_WORKER_TOKEN`: private random value of at least 32 characters.
- `TM_SUPABASE_URL`: URL of the selected Supabase project.
- `TM_SUPABASE_SERVICE_ROLE_KEY`: server-only Supabase service-role key.
- `TM_PRICE_FEED_WS_URL`: authenticated Price Worker WebSocket URL.
- `TM_PRICE_FEED_TOKEN`: must match the Price Worker's configured
  `PRICE_FEED_TOKEN`.

Set or retain these deployment values:
- `TM_ENV=production`
- `TM_DATABASE_PATH=/data/trustmoney-engine.sqlite3`
- `TM_HTTP_HOST=0.0.0.0`
- `TM_HTTP_PORT=3000`
- `TM_PRICE_STALENESS_SECONDS=5`
- `TM_PRICE_STARTUP_TIMEOUT_SECONDS=15`
- `TM_MAX_CONCURRENT_ACCOUNTS=16`

The Docker image already supplies the database path, host and port defaults.
Explicitly setting them in Runflare makes the deployment configuration visible
and reproducible. Do not set `TM_ENGINE_WORKER_TOKEN` equal to a public/client
token. The Order Worker must receive its own server-side `ENGINE_WORKER_TOKEN`
only when its integration is approved; it must match the Engine token.

## Deployment sequence

1. Confirm the Runflare disk is attached to the Engine application with mount
   path `/data`.
2. Connect this repository and select the reviewed branch/commit.
3. Build from the repository root using the included `Dockerfile`.
4. Expose container port `3000`; do not change the internal Uvicorn port.
5. Configure the required environment variables through Runflare's secret UI.
6. Keep the service at one replica.
7. Deploy only after the release gates below are accepted.

## Health and release gates

- `/health` checks that the API process responds. Docker's health check uses
  this endpoint only.
- `/ready` is the trading-readiness gate. It can remain HTTP 503 until the
  authenticated Price Worker connection is established and all seven supported
  symbols have fresh, processable market data.
- A healthy container is not proof of trading readiness.
- Do not connect the Order Worker or accept user trading traffic until live
  Engine/Price Worker protocol acceptance, replay/reconnect recovery, and
  remaining production checklist gates are complete.
- Before deleting a disposable Runflare test service, preserve any logs or
  evidence needed for acceptance. The production service must use its own
  persistent disk; do not assume a disk attached to a deleted test service will
  be retained or transferable.

## Persistence and backup

The SQLite database, WAL and SHM files must stay under `/data`. Never place
the database in the container's writable layer. A persistent disk is not a
backup: schedule and verify a consistent backup/restore procedure before
production use. Do not copy a live SQLite database by copying only the main
`.sqlite3` file while WAL mode is active; use SQLite's backup API or a
quiesced/checkpointed backup procedure.

## Current status

Repository deployment assets are prepared on the dedicated
`deploy/runflare-engine` branch. No Runflare deployment, environment secret
configuration, Supabase change, or Cloudflare change is performed by this
documentation change.
