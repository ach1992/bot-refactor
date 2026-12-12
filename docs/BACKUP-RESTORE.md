# Backup and restore

A Telegram backup contains the **database**, not the whole bot. Keep the
matching runtime, original private configuration and recovery state
separately. Use [Server migration](SERVER-MIGRATION.md) for a planned move.

## 1. What to keep

| Item | Purpose |
| --- | --- |
| Complete per-bot MariaDB dump | Users, wallets, orders, settings, original payment/Native evidence and pending work |
| Original private `baseInfo.php` | Bot identity, webhook/encryption secret, merchant secrets, DB access and updater credentials |
| Installed Stable tag, commit, manifest and checksums | Reinstall the exact matching runtime |
| Private `.achbot-updater/` (if present) | Installed identity, operation evidence and any recovery point |
| Actual host settings and other required private/custom files | Domain/TLS, PHP/web/Cron accounts, scheduler command/environment, private logs needed for unresolved effects and provider routing |

Keep these materials in protected storage outside the served directory,
including a recoverable copy outside the server. Protect the private Telegram
backup chat too. Retain the release identity with each complete snapshot and
keep the saved configuration current. Never commit real backup data or
credentials.

**Preserve the original `$telegramWebhookSecret`.** It also protects persisted
financial/Native evidence. A new host or database password does not require
regenerating it. Preserve the original bot token and applicable merchant
secrets. Remote payments and Native accounts are not rolled back by a DB
restore.

## 2. Make a complete planned backup

For a planned move, prepare the destination and [stop/drain the old writers](SERVER-MIGRATION.md#2-stop-the-old-instance)
before taking the final backup. Do not copy an active updater operation as
though it were a consistent installed version.

Run the following on the old server after writers are stopped. Replace
the paths, database name and authorized dump account. Use an existing
trusted private backup parent outside all webroots. The DB password is
requested interactively.

```sh
(
set -e
umask 077
BOT_ROOT=/absolute/bot/path
DB_NAME=YOUR_DATABASE
DB_USER=YOUR_DUMP_ACCOUNT
BACKUP=$(mktemp -d /private/backup-root/achbot.XXXXXXXX)

mariadb-dump --user="$DB_USER" --password \
  --single-transaction --quick --skip-lock-tables \
  --default-character-set=utf8mb4 --routines --events --triggers \
  -- "$DB_NAME" > "$BACKUP/bot_backup.sql"
test -s "$BACKUP/bot_backup.sql"

cp -p "$BOT_ROOT/baseInfo.php" "$BACKUP/baseInfo.php"
chmod 600 "$BACKUP/baseInfo.php"
if test -d "$BOT_ROOT/.achbot-updater"; then
  tar -C "$BOT_ROOT" -czf "$BACKUP/updater-state.tar.gz" .achbot-updater
fi

cd "$BACKUP"
if test -f updater-state.tar.gz; then
  sha256sum bot_backup.sql baseInfo.php updater-state.tar.gz > SHA256SUMS.private
else
  sha256sum bot_backup.sql baseInfo.php > SHA256SUMS.private
fi
printf 'Backup directory: %s\n' "$BACKUP"
)
```

Use the actual local DB socket if necessary (add `--socket=/actual/socket`
to the dump command). The dump account needs appropriate privileges for
the selected DB's objects. Never ignore dump errors. Keep the matching
release files and host record from step 1 with this backup; the example
copies the core private components, not unrelated host files. Preserve
pending multipart backup evidence if needed, but an incomplete delivery
is not a complete backup.

Transfer the backup securely. In the destination's private backup
directory, run `sha256sum -c SHA256SUMS.private`. All listed files must
report OK. A checksum alone does not prove SQL restorability.

## 3. Restore the database

Rehearse restoration in an isolated empty MariaDB database first.
Determine which release/schema the backup represents. On the new host,
create a dedicated **empty** database and scoped application account
(utf8mb4, utf8mb4_unicode_ci). Import the complete verified dump:

```sh
mariadb --user=YOUR_RESTORE_ACCOUNT --password YOUR_EMPTY_DATABASE \
  < /private/backup/bot_backup.sql
```

Do not also import database/current-schema.sql, use --force, or import
over a running database. If the import fails, inspect the error and
restore into a new empty isolated DB. Compare the expected schema and
representative original data, including money and order identities.
Compare data counts/checksums where the original is available.

Use [installed diagnostics](INSTALL-DIAGNOSTICS.md) and
[read-only readiness](PAYMENT-READINESS-PREFLIGHT.md); these do not certify
all row contents or remote effects. Follow
[Server migration: restore](SERVER-MIGRATION.md#3-restore-the-new-instance)
for runtime, config and updater state. Never restore stale data over
newer production effects.

## 4. Scheduled Telegram database backup delivery

The backup worker automatically discovers a supported dump executable and uses
the database client's default socket. If the actual host requires overrides,
set `ACHBOT_MYSQLDUMP_BIN` to the absolute executable path and/or
`ACHBOT_MYSQLDUMP_SOCKET` to the absolute existing database socket in the
Cron process environment. Do not define these as ordinary PHP variables.

The existing backup worker sends a verified ZIP to the configured backup chat.
The public Telegram Bot API supports uploads up to 50 MB; ZIPs up to 50,000,000
bytes remain single-file backups. Larger archives are split into 45,000,000-byte
parts by default, with the same backup ID, sequence and complete ZIP SHA-256 in
each caption. Set `ACHBOT_BACKUP_PART_BYTES` in the Cron environment to a smaller
positive byte limit if necessary (for example 19,000,000 for bot-based retrieval
under the separate 20 MB public getFile limit). This is a part-size limit, not
a total backup-size limit.

The worker keeps at most one incomplete archive and its progress manifest in
the installation's private backup-state directory, outside the served paths
(directory 0700, files 0600). SQL and dump credentials are not retained there.
One part is attempted per existing Cron invocation, with a minimum 60-second
retry interval and Telegram retry_after respected. A backup is recorded
successful only after all parts are acknowledged. An uncertain acknowledgement
may cause a duplicate identical part; the same ID and file name identify it.
A lost/corrupt archive or changed destination starts a new ID, never mixing
snapshots. A confirmed malformed manifest or invalid checkpoint structure is
retired with its verified owned spool, then a new backup ID is staged. An
uncertain/short read or failed checkpoint write preserves the existing archive
and last durable progress; after acknowledgement uncertainty the identical part
may be repeated. Unknown children, symlinks or unsafe ownership block cleanup
without deleting them. Inspect the private reason logs and resolve the specific
ownership/path issue before retry; never manually advance the due timestamp.
A slow upload may extend a Cron run and delay the next batch.
The backup upload timeout defaults to 20 seconds plus one second per 512 KiB
of transmitted file size (rounded up); `ACHBOT_BACKUP_UPLOAD_TIMEOUT_SECONDS`
overrides it for slow hosts. Ordinary Telegram request timeouts are unchanged.

Restore only a complete set of parts with one matching ID. Download them with
their original names, order by the zero-padded part number, discard identical
duplicates, concatenate and verify the caption's complete SHA-256 before
extracting (replace ID with the actual backup ID):

```sh
cat backup-ID.zip.part* > backup.zip
sha256sum backup.zip
unzip -t backup.zip
```

Never restore a partial set or a mismatched checksum. Verify the archive
integrity and trusted provenance of a single ZIP as well. Extract only the
expected SQL member into a new private file:

```sh
umask 077
unzip -t backup.zip && unzip -p backup.zip bot_backup.sql > bot_backup.sql
```

Use an empty private directory; verify that extraction succeeded and SQL is
nonempty. Follow [database restore](#3-restore-the-database).

## Disaster recovery

If the old server is unavailable:

1. Establish that the old instance cannot still process requests or run
   Cron. A temporarily unreachable host is not necessarily stopped.
2. Retrieve the newest coherent complete backup and its exact matching
   release from protected storage. Restore the original private config,
   DB and any known-good private updater state. A Telegram ZIP alone
   cannot recover missing secrets or a lost rollback point.
3. If the backup contains an interrupted or unknown updater operation,
   retain the complete original operation/recovery evidence and reconcile
   the actual runtime/schema using [Updater recovery](UPDATER.md#update-and-recovery).
   Do not remove a pending activation marker or assume a clean release.
4. Reconcile effects after the backup: payment callbacks and Wallet
   journals, pending deliveries and actual remote Native account changes.
   Do not blindly replay old jobs. Keep the new bot isolated from business
   writers until the recovery boundary is understood.
5. Follow [Server migration](SERVER-MIGRATION.md) for destination setup,
   verification and traffic/Cron activation. With a known consistent
   release and DB but no updater state, adopt the exact installed release
   once. Adoption does not reconstruct a lost recovery point.

A successful SQL import is not proof of complete financial recovery.
Recovery is limited by the backup's age, contents and external effects.
