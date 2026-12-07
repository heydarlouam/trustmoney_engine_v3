# A2 — CI Audit Report

**Audit date:** 2026-12-07  
**Repository:** `heydarlouam/trustmoney_engine_v3`  
**Audited branch:** `production-readiness`  
**Audited HEAD:** `e3b5a5f0ad21f81dadd90456f4e7c74d17129362`  
**Scope:** Read-only GitHub Actions and workflow configuration audit. No source code, workflow, secret, Supabase resource, Cloudflare resource, PR, or deployment was changed.

## Executive result

**A2 is not complete.** The pre-fix branch HEAD had no recorded Engine CI run for either the `push` or `pull_request` event. The workflow already supported `workflow_dispatch`; the missing trigger was a push to `production-readiness`. The latest successful Engine CI run associated with this branch is run [47754685574](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47754685574), on older commit `7221795c581cbdd4eef24ca6c3dac675815c523e`.

The current HEAD is 19 commits ahead of that tested commit. The comparison includes source and test changes in `api/app.py`, `marketdata/price_feed.py`, `storage/sqlite_store.py`, `trading/intake.py`, `trading/market_loop.py`, `trading/processor.py`, and their tests. Therefore the older green run cannot be treated as proof for the current HEAD.

## Engine CI workflow

File: `.github/workflows/ci.yml`

- Python: 3.11
- Install: `python -m pip install -e ".[dev]"`
- Gates: `pytest`, `ruff check .`, `mypy src`
- The workflow has a single `quality` job.
- Before the fix, push trigger targeted `main` only.
- Pull requests trigger the workflow.
- `workflow_dispatch` was already configured before the fix.

### Latest available successful run

Run: [47754685574](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47754685574)  
Tested SHA: `7221795c581cbdd4eef24ca6c3dac675815c523e`  
Conclusion: success

GitHub job-step evidence confirms the package installation, test, Ruff, and Mypy steps completed successfully. This is historical evidence only; it is not a run on the audited HEAD.

### Current HEAD run lookup

For SHA `e3b5a5f0ad21f81dadd90456f4e7c74d17129362`:
- Push-event workflow runs: none returned.
- Pull-request-event workflow runs: none returned.

## Related integration workflows and limitations

| Workflow | Current trigger / dependency | Audit finding |
|---|---|---|
| Engine Local Worker Disconnect Recovery | Push only to `work/phase-3-market-state-contract`; checks out Price Worker `main` | Does not run for `production-readiness`; Worker dependency is not pinned to a commit SHA, so the tested pair is not reproducible from this workflow alone |
| Live Price Worker Smoke Test | Push only to the same old work branch, weekday schedule, manual dispatch; secret `PRICE_WORKER_TEST_TOKEN` | No automatic run for the active branch |
| Outbox Account-Version Recovery — Live PostgREST | Push only to `fix/outbox-account-version-recovery`, or manual dispatch; secrets `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` | Manual dispatch is supported, but no run on the audited HEAD was evidenced |
| Supabase PostgREST and Management RLS Integration Tests | Manual dispatch, selected legacy branch pushes, PRs targeting `main`; first job uses Supabase secrets | Not automatically run by a push to `production-readiness`. The management-RLS job condition only permits push events or PR #15, so it is skipped on manual dispatch |
| Supabase schema snapshot sync | Manual dispatch and schedule; secret `SUPABASE_DB_URL` | Operational workflow, not a current-branch CI gate |
| Encrypted Production Database Backup | Manual dispatch; secrets `SUPABASE_DB_URL` and `BACKUP_ENCRYPTION_PASSPHRASE`; job restricted to `main` | Operational backup workflow, not an Engine CI gate |

No secret values were accessed or exposed.

## Required actions to close A2

1. **Completed:** added `production-readiness` to the Engine CI push trigger. Existing `workflow_dispatch` was preserved.
2. Run the full Engine CI against exact HEAD `e3b5a5f0ad21f81dadd90456f4e7c74d17129362`.
3. Record the exact run URL, SHA, and separate pytest/Ruff/Mypy outcomes. Do not treat skipped live workflows as passing.
4. Decide which live integration workflows must be manually dispatched against the current branch and record whether each is passed, failed, or blocked by missing configuration/secrets.
5. Keep A2 open until all mandatory gates have evidence on the same audited source revision.

## Safety record

- Initial audit was read-only; a subsequent approved change updated only `.github/workflows/ci.yml` and this report.
- No PR merge/closure.
- No secret access or modification.
- No Supabase or Cloudflare operation.
- No deployment.


## Correction and follow-up (2026-12-07)

The initial report incorrectly stated that `workflow_dispatch` was not configured. Re-reading the exact workflow file confirmed that manual dispatch was already present. The actual gap was only the missing `production-readiness` push branch filter. This was corrected in commit `2ac214628255952569bc63bd340ba61961e61306`.

The corrected workflow was re-read from GitHub and contains both `main` and `production-readiness` under `push.branches`, while preserving `pull_request` and `workflow_dispatch`. GitHub Actions did not expose a run for the new commit at the time of verification; the most recent listed Engine CI run remains on the older SHA `7221795c581cbdd4eef24ca6c3dac675815c523e`. Therefore the workflow change is committed, but the CI execution gate remains unverified and A2 stays open.


## Final verification and closure (2026-12-07)

The workflow trigger fix was committed as `2ac214628255952569bc63bd340ba61961e61306`. The latest branch HEAD was then tested by Engine CI:

- Run: [47758643621](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47758643621)
- Branch: `production-readiness`
- Tested SHA: `44401bdf62b4c3409c063bfeed09aba3a833bbae`
- Event: `push`
- Overall conclusion: `success`
- Install package and development tools: success
- `pytest`: success
- `ruff check .`: success
- `mypy src`: success

All mandatory steps in the Engine CI quality job completed successfully; none were skipped. **A2 is closed for the mandatory Engine CI gate.** This does not claim that live Supabase, Price Worker, Order Worker, Flutter, or end-to-end integration workflows passed. Those remain separate acceptance work and must not be inferred from this CI run.

No secrets were accessed or changed, and no Supabase, Cloudflare, deployment, merge, or production operation was performed.
