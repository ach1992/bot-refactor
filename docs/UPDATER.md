# Per-installation updater

Each installation has its own HTTPS /update/ panel, private configuration,
operation state and recovery point. No central account or update service.
The web panel and PHP CLI use the same engine. An ordinary update uses the
next published Stable only; it does not automatically chain releases.

## Adopt a trusted installation

For a fresh bot, complete the [host/runtime/DB setup](FRESH-INSTALL.md)
first. For a moved bot, use [Server migration](SERVER-MIGRATION.md).
This is initial setup and host qualification, not a version upgrade.

For a bot predating the updater, verify its actual predecessor with
matching [release diagnostics](INSTALL-DIAGNOSTICS.md). Follow the
trusted local transition to the first updater-capable Stable under a
coordinated ingress/Cron maintenance window; preserve original private
config, pending deliveries and external Cron lease. Follow applicable
adjacent migration instructions. Do not copy a new updater into an old
runtime and assume its old writers can be fenced.

### 1. Configure login and HTTPS privacy

Use the actual HTTPS `$botUrl` and configure
[private-path denial](FRESH-INSTALL.md#protect-private-paths).
Generate a password hash in a trusted local Bash terminal using the
actual PHP CLI, without putting the password in command history/argv:

```bash
read -rsp 'Updater password: ' pw
echo
printf '%s' "$pw" | php -r 'echo password_hash(stream_get_contents(STDIN), PASSWORD_DEFAULT), PHP_EOL;'
unset pw
```

Add these inside the existing private `baseInfo.php`:

```php
$updaterUsername = 'YOUR_PRIVATE_USERNAME';
$updaterPasswordHash = 'GENERATED_PASSWORD_HASH';
```

Do not overwrite other settings or use default credentials. The updater
does not modify baseInfo.php. Preserve these values when moving a bot.

### 2. Qualify the host

Example for aaPanel with web filesystem owner `www` and scheduler account
`root`. Use a trusted administrator terminal, substituting the actual
bot root, web account and PHP CLI. Every `update/cli.php` invocation,
including recovery from a saved runtime, runs as the **web filesystem
owner** with its qualified PHP CLI, not as the scheduler account. If
already logged in as the web owner, omit the `runuser -u "$WEB_USER" --`
prefix.

```sh
cd /absolute/bot/path
PHP_BIN=/www/server/php/85/bin/php
WEB_USER=www
CRON_PHP_BIN=/www/server/php/85/bin/php

runuser -u "$WEB_USER" -- "$PHP_BIN" update/cli.php doctor
```

Next, run **Cron doctor as the actual scheduler account**, using its
normal PHP binary, bot-root working directory and lock environment,
regardless of whether that account is root. Use the same lock arrangement
as the real one-minute Cron task in [Cron setup](FRESH-INSTALL.md#6-configure-cron-and-its-private-lock).
Choose just the matching invocation below. For root Cron
using the default `/var/lib/achbot/cron-locks` with no override:

```sh
env -u ACHBOT_CRON_LOCK_DIR "$CRON_PHP_BIN" settings/cronRunner.php --updater-doctor
```

For root Cron configured with a custom lock directory, use the actual
configured value instead:

```sh
ACHBOT_CRON_LOCK_DIR=/private/cron-user/bot-locks "$CRON_PHP_BIN" settings/cronRunner.php --updater-doctor
```

For a different scheduler user, run the same command in that user's
actual execution context. For example, from the administrator terminal
with a custom lock directory:

```sh
CRON_USER=YOUR_CRON_ACCOUNT
runuser -u "$CRON_USER" -- env ACHBOT_CRON_LOCK_DIR=/private/cron-user/bot-locks "$CRON_PHP_BIN" settings/cronRunner.php --updater-doctor
```

For that account's default-lock arrangement use `env -u ACHBOT_CRON_LOCK_DIR`
instead of the custom assignment. Set `CRON_PHP_BIN` to the actual scheduled
PHP binary in every case (it may differ from `PHP_BIN`); preserve any other
relevant scheduler environment. The first doctor prepares the private
storage and shared lease. Cron doctor records participation after acquiring
both leases; it exits before business jobs. Require the message
`AChBot Cron: updater participation qualified`. A busy Cron tick may skip
rather than issue proof; retry the doctor when the scheduler is idle.
A real scheduled coordinator tick can also record proof, but do not start
business Cron just as a test. Finally, return to the web-account command:

```sh
runuser -u "$WEB_USER" -- "$PHP_BIN" update/cli.php doctor
```

The second doctor must report:

- `storage_http_denied: true`
- `credentials_configured: true`
- `detached_worker_capability: true`
- `cron_participation_qualified: true`

The HTTPS probes test both static and PHP files. For
`private_storage_http_unproven:http_200`, check the real HTTPS route and
Nginx precedence in [private-path denial](FRESH-INSTALL.md#protect-private-paths).
For unproven Cron participation, check the real account, PHP and lock
path. The stored receipt identifies the instance gate, scheduler UID and
PHP binary; it does not establish the external lock-directory path. Always
use the actual scheduler environment above. Requalify after a host,
scheduler, PHP or lease change; an inaccessible gate does not mean
unadopted. Never weaken permissions or restart shared
services to bypass a check. Qualify the actual OLS/LSAPI, Nginx/FPM or
other hosting arrangement.

### 3. Adopt or resume

For first adoption, use the **actual installed published tag**, not
merely the latest available tag. Adoption verifies official installed
members, actual storage and serving handler, and Cron participation
before recording the baseline. In the same terminal:

```sh
runuser -u "$WEB_USER" -- "$PHP_BIN" update/cli.php adopt VERSION
runuser -u "$WEB_USER" -- "$PHP_BIN" update/cli.php status
runuser -u "$WEB_USER" -- "$PHP_BIN" update/cli.php check
```

If already adopted, including coherent restored state, skip adopt; run
status and check after qualification. Do not delete state to repeat
adoption. Expect the actual installed tag/commit, `legacy:false`,
`can_update:true` and no incomplete operation/pending activation. Check
reports latest and next Stable (next is null when up to date).
Rollback is available only when a compatible recovery point exists.

### 4. Open the panel

Open `https://YOUR_HOST/YOUR_BOT_DIRECTORY/update/` and log in.
Routine later updates use this panel, without repeating adoption.

## Update and recovery

Open /update/ under the existing HTTPS bot root, log in, check releases
and select the displayed next Stable. The private detached worker records
the release and asset identity before downloading and stages the verified
runtime. Refreshing, logging out or closing the browser does not cancel it.

CLI equivalents: use the same qualified bot root, web filesystem account
and PHP CLI from [host qualification](#2-qualify-the-host). In a new
administrator terminal, set those values again, for example:

```sh
cd /absolute/bot/path
PHP_BIN=/www/server/php/85/bin/php
WEB_USER=www
```

Choose the command for the intended action; these are alternatives, not
an update/recovery sequence. The result is a status or launch receipt,
not a guarantee that activation completed.

```sh
runuser -u "$WEB_USER" -- "$PHP_BIN" update/cli.php update
runuser -u "$WEB_USER" -- "$PHP_BIN" update/cli.php status
runuser -u "$WEB_USER" -- "$PHP_BIN" update/cli.php recover
runuser -u "$WEB_USER" -- "$PHP_BIN" update/cli.php rollback
```

Do not run updater commands as root just because the scheduler runs as
root. The Cron doctor is the scheduler-owned exception, not an updater
CLI command.

Only actual activation holds the temporary per-instance barrier. Telegram,
the existing four-job Cron coordinator and direct payment entrypoints
share that barrier. The original private system Cron lock, inode and
schedule remain unchanged. A callback rejected during maintenance is not
acknowledged as accepted. Qualify actual payment-provider retry settings
and first/late callback delivery before using this on a live installation;
a local retry test does not guarantee external provider redelivery.
No new broker or independent payment lock is installed. Protocol 1 keeps
the small admission dispatchers and Gate unchanged across an adjacent
activation: requests already executing a dispatcher cannot load
replaceable business compositions until admitted. A change to that
boundary requires a separately qualified protocol handoff, not an ordinary
business-runtime migration. The original public routes and the four-job
Cron schedule remain the same.

Recovery reuses the recorded operation ID, prior runtime and pinned staged
target. A partial/unknown migration remains recovery-required; do not
delete the activation marker to bypass this condition. Use the published
release-owned migration inspection and supported operator recovery path.
No old database snapshot is automatically restored over newer or unknown
payment effects. The runtime is reopened only after exact managed files,
required storage, actual HTTPS health and targeted web-handler OPcache
invalidation are verified. A fresh web request executes the generated
package identity marker (candidate and tree); it does not echo the
operation's requested identity. The receipt is for the tested handler; separate
pools/hosts and actual provider/Cron delivery must be qualified as applicable.

While activation is pending, the browser panel uses the known-good prior
runtime from private recovery storage. If the serving updater entrypoint
itself is unavailable, the trusted local operator can use its verified
previous CLI from that operation directory. Stay in the actual bot root
with the same qualified `WEB_USER` and `PHP_BIN` as above:

```sh
runuser -u "$WEB_USER" -- "$PHP_BIN" .achbot-updater/operation-OPERATION_ID/backup/update/cli.php status
runuser -u "$WEB_USER" -- "$PHP_BIN" .achbot-updater/operation-OPERATION_ID/backup/update/cli.php recover
```

Use the actual ID from durable operation state. The storage owner and PHP
execution convention still apply when the live updater is unavailable.
Never expose the private directory or its backups/logs over HTTP. Rollback is a separate operation:
the immediate previous release must be compatible with current data and
schema. A failed update may return to its exact predecessor before an
incompatible migration took effect, even when post-success rollback
would be unavailable. The engine proves the actual before state again
under the fence. Runtime rollback does not undo a committed payment or
restore an old database. A proven compatible migrated rollback retains
only the exact adjacent migration identity needed for a later forward
update; an unexplained already-applied state is refused before maintenance. The prior recovery point is retained until a newer verified
update replaces it. Failed/incomplete operation evidence is not removed
as if it were a verified successful recovery.

### Private artifact lifecycle

After durable activation, the Updater verifies the installed target and
retained predecessor, then retires redundant managed stage and download
members. The recovery record keeps the exact manifests, transition and
retirement intent. Each remaining file must match its recorded size and
SHA-256 immediately before removal, including resumed and superseded
cleanup. Unproven partial bytes and changed files remain in place with
a specific cleanup reason; exact completed members of an interrupted
preparation can still be retired. Before a normal rollback, the current
Updater rebuilds, verifies and synchronizes the exact target stage and
its directory entries from the installed managed files under the
operation lease; the prior known-good worker therefore still
has both identities for an interrupted rollback. Never manually remove
the stage or backup from a pending operation. Use the installed Updater
for normal rollback; the saved CLI remains the recovery route while
activation is pending.

The first transition into a lifecycle-aware release is still performed
by its predecessor's worker. Complete the one-time evidence preservation
below before that transition. Reconciliation runs automatically on the
first authenticated normal panel load or the next CLI check/update.
CLI status remains passive. Later lifecycle-aware workers also reconcile
after completion. No time-based retention limit is imposed. Abandoned
download/stage phases are reconciled only when the operation lease and
exact installed identity prove preparation stopped; queued workers are
not assumed abandoned. A valid recovery point, pending operation,
migration dumps, useful diagnostics and unrecognized local files are
preserved. Superseded recorded managed runtime members are retired
when their references have been released; the just-completed rollback
worker's backup is retained until superseded. A rollback into a release
without lifecycle support may leave its reconstructed stage until the
next lifecycle-aware installation; the current engine records the
retirement receipt before dispatch. Terminal operation errors are retained
before replacement of either operation or recovery pointers, even if a
worker never created its log. A later terminal outcome updates the receipt
without erasing distinct earlier errors. If the optional receipt cannot
be written, compact evidence and a cleanup warning travel in durable
operation state until reconciliation succeeds. Unclassified nonempty
legacy operation directories remain available for diagnosis. Cleanup
failures are separately reported and can be retried without changing a
verified activation result. Private configuration and the original Cron
lease are never managed by this cleanup.

#### One-time transition from v0.18.2

The published v0.18.2 worker recursively removes its superseded recovery
directory after successful activation. The incoming runtime cannot
intercept that behavior. Before updating a v0.18.2 installation (also
after rolling back into that older engine), preserve its unique local
recovery and terminal-operation evidence using the **incoming release's
verified matching source archive**, extracted outside the served root.
Use the existing web filesystem owner and qualified PHP CLI:

```sh
BOT_ROOT=/absolute/bot/path
SOURCE_ROOT=/private/verified/incoming-release-source
runuser -u "$WEB_USER" -- "$PHP_BIN" \
  "$SOURCE_ROOT/tools/preserve_updater_predecessor.php" "$BOT_ROOT"
```

The source-only helper uses the installation operation lease, verifies
the installed managed identity, copies the current recovery/terminal
metadata and unique local files (including diagnostics and migration
dumps), and excludes byte-identical managed stage, backup and pinned
download duplicates. It neither patches the published predecessor nor
changes its live recovery pointer or managed files. A successful result
names a private `preserved-...` directory with a verified inventory in
`receipt.json`; a fresh installation without previous operations returns
`no_previous_operation`. The saved directory is diagnostic/recovery
evidence, **not** a directly executable rollback point.

Run immediately before the ordinary update, with no intervening
update/rollback or manual artifact changes; if the referenced operation
changes, repeat preservation for the new state. Keep the existing
private-path denial. If preservation fails, resolve the reported issue
or manually preserve the needed evidence before proceeding; an incomplete
`preserving-...` directory is not a completed receipt. Never remove the
original active recovery directory yourself. Once the new installation
is verified, use its normal Updater. This procedure is not a recurring
runtime dependency, a new updater admission gate, or a database restore.

## Release-owned transition

Maintain update/transition.json in the matching source for each new
Stable: predecessor (the immediate preceding published Stable tag),
predecessor_schema_sha256 (SHA256 of its exact database/current-schema.sql),
migration (null or update/migration.php), rollback_compatible (boolean).
The existing packager binds this metadata to the exact candidate/tree and
target schema digest and generates the executable update/identity.php
member from those exact commit/tree identities. A changed schema requires its adjacent migration;
a data-only migration may also be declared. Do not package private
config, customer SQL or historical migration chains. Never import the
fresh consolidated schema over an existing database.

An optional migration.php is release-owned PHP, returns a contract with
inspect(mysqli): string and apply(mysqli): void, and rejects direct web
or standalone execution. Its inspect function proves the actual affected
structure AND data, classifying before, after, partial or incompatible.
Apply runs only when before is proven, after a consistent private database
snapshot. Inspect after verifies the transition. For genuinely
backward-compatible migrated data, the release may additionally declare
rollbackCompatible(mysqli): bool; it must prove actual current-data
compatibility, not assume a stale snapshot can safely be restored.
DDL implicit commits must be reflected in the inspection and recovery
instructions. Test exact restore in isolation; a dump integrity check
is not itself a restore proof. A no-migration update does not dump the DB.

Use the official GitHub repository ID (1414837380) for release metadata,
tags and binary asset downloads by asset ID. Owner/repository names and
browser download URLs are display links, not package identity. A rename
or transfer of the same public repository needs no instance configuration
change. The existing checksum, tag and manifest contract remains in force.
Do not use arbitrary download URLs or signing infrastructure. Qualification includes
the current CI updater foundation and database cases, plus the actual
HTTPS handler/OPcache and isolated populated adjacent activation test
when the host provides Nginx/PHP-FPM:

```sh
php tools/test_updater_foundation.php
python3 tools/test_updater_activation.py
python3 tools/test_updater_activation.py --http
```

The optional HTTP test uses synthetic version identities, a disposable
socket-only DB and local TLS; it never publishes a fixture release or
operates a real bot or merchant. Source qualification, independent review,
release publication and actual production adoption are distinct.
