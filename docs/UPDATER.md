# Per-installation updater

Each installation has its own HTTPS /update/ panel, private configuration,
operation state and recovery point. No central account or update service.
The web panel and PHP CLI use the same engine. An ordinary update uses the
next published Stable only; it does not automatically chain releases.

## Adopt a trusted installation

A release predating the updater cannot run it or participate in its
activation barrier. For first adoption, obtain the exact official runtime
ZIP, manifest and SHA256SUMS. Verify the actual installed predecessor with
the matching source diagnostics. Use the existing trusted local
installation procedure for the first updater-capable Stable, under a
separately authorized short ingress/Cron maintenance window; preserve
pending deliveries, the original private config and external Cron lease.
Follow the release's adjacent migration instructions if any. Do not copy a
new updater into an old runtime and assume it can fence the old code.
Thereafter adopt the exact installed Stable using the PHP CLI under the
web application's filesystem account; a manual first transition is not
an automatic legacy executor.

In the existing private baseInfo.php, add a dedicated updaterUsername and
updaterPasswordHash generated using PHP password_hash through the trusted
local administration path. Never use a default password or put the
plaintext password in shell history or a public file. The updater does not
modify baseInfo.php. Its HTTPS URL is the existing botUrl.

Run the matching PHP CLI from the actual bot root as the same application
account that owns the private updater storage, replacing VERSION with the
actual published installed tag:

```sh
php update/cli.php doctor
# From the ACTUAL configured Cron account, using its normal PHP and
# ACHBOT_CRON_LOCK_DIR (or wait for its real scheduled coordinator tick):
php settings/cronRunner.php --updater-doctor
# Return to the web application's filesystem account:
php update/cli.php doctor
php update/cli.php adopt VERSION
php update/cli.php status
php update/cli.php check
```

The doctor checks the actual HTTPS denial of non-secret static and PHP
probes under .achbot-updater and the detached PHP CLI capabilities, and
provisions the shared instance lease. The real Cron coordinator records
its participation only after acquiring that lease and its existing system
lease. The explicit Cron doctor performs no business jobs. Require
cron_participation_qualified=true before adoption; a different execution
account that cannot reach the private gate is not an unadopted bot.
Requalify after changing the scheduler account or PHP/lease arrangement.
If qualification fails, stop initial adoption and resolve the concrete
host capability in the authorized maintenance window, not by weakening
private directory or system lock permissions. Ensure
the server denies the entire private updater directory (including PHP
execution, directory indexes and aliases), not merely files with a
particular extension. The dot prefix and Unix mode alone do not protect
against a PHP/webserver account that can read the files. On a host without
a qualified private directory or independently executable CLI, do not
enable the updater. Do not weaken access permissions or restart shared
services to bypass a failed check. OLS/LSAPI, Nginx/FPM and other actual
hosting arrangements require their own qualification.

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
