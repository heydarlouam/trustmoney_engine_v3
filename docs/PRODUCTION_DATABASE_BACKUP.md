# Production Database Backup Runbook

## Purpose

Create an encrypted PostgreSQL custom-format dump of TrustMoney production before the next approved schema change.

The Admin/Deputy global management-read migration `20261206143317_admin_deputy_management_read_access` has already been applied. A backup created now is a post-change backup; it cannot serve as a pre-migration rollback point for that migration.

Approved Supabase project ref: `jjzrgbbobhpjjduegeal` (region: ap-southeast-2).

## Security model

- The workflow is manual only and can run only from the `main` branch.
- The workflow supports either Public or Private repository visibility. Visibility
  is not used as a run gate.
- In a Public repository, GitHub Actions artifacts may be downloadable by anyone
  who can read the repository. In a Private repository, artifact access is limited
  to users with repository access. Treat the uploaded artifact as public ciphertext
  regardless of visibility; do not rely on GitHub artifact privacy for confidentiality.
- The dump is encrypted with GnuPG symmetric AES-256 using the repository secret
  `BACKUP_ENCRYPTION_PASSPHRASE`. Modern GnuPG enforces authenticated MDC integrity.
- A temporary passphrase file is created with restrictive permissions on the ephemeral
  hosted runner, used only for encryption/decryption validation, and deleted afterward.
- Only the encrypted `.gpg` file and its SHA-256 checksum are uploaded. The plaintext
  dump and decrypted validation copy are removed from the runner.
- Confidentiality therefore depends on keeping
  `BACKUP_ENCRYPTION_PASSPHRASE` secret and using a long, unique random value.
  Never place the passphrase in the repository, workflow logs, issues, or PRs.
- The workflow refuses to run unless `SUPABASE_DB_URL` contains the approved
  production project ref and the passphrase contains at least 32 bytes.
- No database schema or data is changed by this backup workflow.
- This is a logical PostgreSQL dump, not a Supabase-managed point-in-time snapshot.
  It does not replace a tested restore to a separate Supabase project.

## Required GitHub Actions secrets

Configure these in **Settings → Secrets and variables → Actions → Repository secrets**:

1. `SUPABASE_DB_URL`: PostgreSQL connection URI for the approved production project.
   Use the database connection string, not the anon or service-role API key.
2. `BACKUP_ENCRYPTION_PASSPHRASE`: a long, unique random passphrase (at least 32
   random bytes). Store it outside GitHub as well; without it the encrypted dump
   cannot be decrypted. Never put it in this repository, workflow logs, or PR comments.

## Run

1. Open **Actions → Encrypted Production Database Backup**.
2. Choose **Run workflow** with branch `main`.
3. Confirm the job reports:
   - target project reference verified;
   - encrypted archive created and cryptographically verified;
   - artifact upload succeeded.
4. Download the artifact and retain it securely with the passphrase stored separately.
   Remember that the encrypted artifact itself may be publicly downloadable.

Artifact contains:
- `trustmoney-production.dump.gpg`: GnuPG AES-256 encrypted PostgreSQL custom dump.
- `SHA256SUMS`: checksum of the encrypted archive.

## Restore procedure (separate, controlled environment)

Never restore over production as a test. First download the encrypted artifact into a
trusted machine and verify it:

```bash
sha256sum -c SHA256SUMS
gpg --batch --yes --pinentry-mode loopback \
  --passphrase-file /secure/path/backup-passphrase \
  --output trustmoney-production.dump \
  --decrypt trustmoney-production.dump.gpg
pg_restore --list trustmoney-production.dump
```

The passphrase file should contain the value of `BACKUP_ENCRYPTION_PASSPHRASE`,
be readable only by the restoring operator, and must never be committed.
A successful `pg_restore --list` confirms archive readability, not a successful
database restore. A real restore drill must target a separate disposable PostgreSQL /
Supabase project and be reviewed independently.

## Migration gate

The Admin/Deputy global management-read migration `20261206143317_admin_deputy_management_read_access.sql` is already applied; do not reapply it. Before any future schema migration:
- this workflow has completed successfully;
- the encrypted artifact and checksum have been downloaded and retained securely;
- the exact migration SHA/commit has been rechecked against the isolated RLS test;
- the existing Production policies and the two earlier access migrations have been
  audited to rule out duplicate/conflicting changes.

This backup workflow does not authorize merging PR #10 or PR #22, deploying Engine, or applying any migration. Those are separate reviewed release gates.
