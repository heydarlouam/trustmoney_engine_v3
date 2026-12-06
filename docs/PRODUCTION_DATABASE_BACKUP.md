# Production Database Backup Runbook

## Purpose

Create a one-time, encrypted PostgreSQL custom-format dump of TrustMoney production
before applying the Admin/Deputy read-access migration.

Approved Supabase project ref: `jjzrgbbobhpjjduegeal` (region: ap-southeast-2).

## Important safety gates

- The workflow is manual only; it does not run on push or pull request events.
- It checks that this GitHub repository is **Private before it accesses the database**.
  If the repository is still Public, the workflow stops before using the DB URL.
- It refuses to run unless `SUPABASE_DB_URL` contains the approved project ref.
- The plaintext dump is never uploaded as an artifact and is removed after encryption.
- The encrypted artifact and SHA-256 checksum are retained for 90 days.
- No database schema or data is changed by this backup workflow.
- This is a logical PostgreSQL dump, not a Supabase-managed point-in-time snapshot.
  It does not replace a tested restore to a separate Supabase project.

## Required GitHub Actions secrets

Configure these in **Settings → Secrets and variables → Actions → Repository secrets**:

1. `SUPABASE_DB_URL`: PostgreSQL connection URI for the approved production project.
   Use the database connection string, not the anon or service-role API key.
2. `BACKUP_ENCRYPTION_PASSPHRASE`: a long, unique random passphrase (at least 32 random
   bytes). Store it outside GitHub as well; without it the encrypted dump cannot be
   decrypted. Never put it in this repository, workflow logs, or PR comments.

Do not run the workflow while the repository is Public. First change repository
visibility to **Private**, then confirm the two secrets exist.

## Run

1. Open **Actions → Encrypted Production Database Backup**.
2. Choose **Run workflow** on the approved backup branch.
3. Confirm the job reports:
   - repository visibility verified: private;
   - target project reference verified;
   - encrypted archive created and cryptographically verified;
   - artifact upload succeeded.
4. Download the artifact and retain it securely with the passphrase stored separately.

Artifact contains:
- `trustmoney-production.dump.enc`: AES-256-CBC/PBKDF2 encrypted PostgreSQL custom dump.
- `SHA256SUMS`: checksum of the encrypted archive.

## Restore procedure (separate, controlled environment)

Never restore over production as a test. First download the encrypted artifact into a
trusted machine and verify it:

```bash
sha256sum -c SHA256SUMS
openssl enc -d -aes-256-cbc -pbkdf2 \
  -in trustmoney-production.dump.enc \
  -out trustmoney-production.dump \
  -pass env:BACKUP_ENCRYPTION_PASSPHRASE
pg_restore --list trustmoney-production.dump
```

A successful `pg_restore --list` confirms archive readability, not a successful
database restore. A real restore drill must target a separate disposable PostgreSQL /
Supabase project and be reviewed independently.

## Migration gate

Do not apply `20261206120000_admin_deputy_management_read_access.sql` until:
- this workflow has completed successfully after the repository is Private;
- the encrypted artifact and checksum have been downloaded and retained;
- the exact migration SHA/commit has been rechecked against the isolated RLS test;
- the existing Production policies and the two earlier access migrations have been
  audited to rule out duplicate/conflicting changes.

Do not merge PR #15 or start Phase 3 from this backup workflow. Those remain separate
release gates.
