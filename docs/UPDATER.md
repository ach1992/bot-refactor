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

Example for aaPanel with verified web owner `www`, PHP CLI
`/www/server/php/85/bin/php` and scheduler account `root`. Use a trusted
administrator terminal, replacing paths/account with actual values.
If the scheduler is not root, run the Cron doctor as its actual account,
using its normal PHP and ACHBOT_CRON_LOCK_DIR environment. When already
using the web account, omit runuser for its commands.

```sh
cd /absolute/bot/path
PHP_BIN=/www/server/php/85/bin/php
WEB_USER=www

runuser -u "$WEB_USER" -- "$PHP_BIN" update/cli.php doctor
"$PHP_BIN" settings/cronRunner.php --updater-doctor
runuser -u "$WEB_USER" -- "$PHP_BIN" update/cli.php doctor
```

The first doctor prepares private storage and the shared lease. Cron
doctor records participation after acquiring the existing system lease;
it runs no business jobs. A real scheduled coordinator tick can also
record this proof, but do not start business Cron just as a test.
The second doctor must report:

- `storage_http_denied: true`
- `credentials_configured: true`
- `detached_worker_capability: true`
- `cron_participation_qualified: true`

The HTTPS probes test both static and PHP files. For
`private_storage_http_unproven:http_200`, check the real HTTPS route and
Nginx precedence in [private-path denial](FRESH-INSTALL.md#protect-private-paths).
For unproven Cron participation, check the real account, PHP and lock
path. Requalify after a host/scheduler/PHP/lease change; an inaccessible
gate does not mean unadopted. Never weaken permissions or restart shared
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

CLI equivalents (the commands return a status or launch receipt, not
a guarantee that activation completed):

```sh
php update/cli.php update
php update/cli.php status
php update/cli.php recover
php update/cli.php rollback
```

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
previous CLI from that operation directory:

```sh
php .achbot-updater/operation-OPERATION_ID/backup/update/cli.php status
php .achbot-updater/operation-OPERATION_ID/backup/update/cli.php recover
```

Use the actual ID from durable operation state. Never expose the private
directory or its backups/logs over HTTP. Rollback is a separate operation:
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
