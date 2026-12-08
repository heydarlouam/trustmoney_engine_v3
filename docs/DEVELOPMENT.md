# TrustMoney Engine V3 — Development Setup

This guide describes a clean, reproducible development setup for the Engine on the
`production-readiness` branch.

## Supported Python versions

The project supports Python **3.11, 3.12, and 3.13** (`>=3.11,<3.14`).
The CI quality gate runs the test suite, Ruff, and Mypy on all three versions.

## Prerequisites

- Git
- [uv](https://docs.astral.sh/uv/) for Python installation, dependency resolution,
  virtual environments, and locked installs

Install uv using the official instructions:
https://docs.astral.sh/uv/getting-started/installation/

Install the supported Python interpreters:

```bash
uv python install 3.11 3.12 3.13
```

## Clone and install

```bash
git clone https://github.com/heydarlouam/trustmoney_engine_v3.git
cd trustmoney_engine_v3
git switch production-readiness
uv sync --locked --extra dev
```

The committed `uv.lock` pins the resolved dependency graph, including development
tools. `--locked` makes the command fail rather than silently changing the lockfile
when `pyproject.toml` and `uv.lock` disagree.

To intentionally refresh dependency resolution after editing `pyproject.toml`, run:

```bash
uv lock
```

The repository's **Refresh uv lock** workflow also regenerates and commits
`uv.lock` when `pyproject.toml` changes on `production-readiness`.

## Environment configuration

Create a local environment file:

```bash
cp .env.example .env
```

At minimum, replace `TM_ENGINE_WORKER_TOKEN` with a private random value of at
least 32 characters. Keep `.env` out of Git; it is ignored by `.gitignore`.

For full integration operation, configure the actual server-side values for:

- `TM_SUPABASE_URL`
- `TM_SUPABASE_SERVICE_ROLE_KEY`
- `TM_PRICE_FEED_WS_URL`

Never put the Supabase service-role key or Engine worker token in Flutter, a
browser, a public repository, or client-side configuration. Do not use production
secrets in local development.

Without valid Supabase and Price Worker configuration, the API can be started for
limited local inspection, but order intake and market readiness are not fully
available. A successful `/health` response is not proof that the Engine is ready
to accept trading traffic; inspect `/ready` separately.

## Run the Engine API

With `.env` configured:

```bash
uv run --locked uvicorn trustmoney_engine.main:app --host 127.0.0.1 --port 8080
```

In another terminal:

```bash
curl --fail http://127.0.0.1:8080/health
curl --fail http://127.0.0.1:8080/ready
```

- `/health` reports process-level health.
- `/ready` reports market-feed readiness and per-symbol tick-processing state.
  A non-ready response (HTTP 503) must not be treated as tradable readiness.

The default bind address is loopback. Do not expose the Engine directly to the
public Internet; production origin isolation and deployment are separate release
gates.

## Run quality checks

Run the same checks used by CI:

```bash
uv run --locked pytest
uv run --locked ruff check .
uv run --locked mypy src
```

To run the checks under each supported Python version locally:

```bash
uv run --python 3.11 --locked pytest
uv run --python 3.12 --locked pytest
uv run --python 3.13 --locked pytest
```

The GitHub Actions matrix additionally runs Ruff and Mypy on each version.

## Audit dependencies

Export the full locked runtime and development dependency set, then scan it for
known published vulnerabilities:

```bash
uv export --locked --all-extras --no-hashes --format requirements-txt --output-file /tmp/requirements-audit.txt
uvx --from pip-audit pip-audit --strict -r /tmp/requirements-audit.txt
```

The CI dependency-audit job runs this check on every applicable push and pull
request. Review findings before upgrading dependencies; do not blindly apply
major-version updates.

## Reproducibility rules

- Commit `pyproject.toml` and the generated `uv.lock` together whenever dependency
  declarations change.
- Use `uv sync --locked` in CI and documented clean installs.
- Do not hand-edit package versions or hashes in `uv.lock`.
- Do not commit `.env`, local SQLite databases, tokens, or service-role keys.
- Keep live Supabase, Cloudflare, and Production acceptance separate from local
  unit tests and CI quality checks.
