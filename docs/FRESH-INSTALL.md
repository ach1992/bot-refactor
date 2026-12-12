# AChBot fresh installation

This guide is for a **new bot with a new, empty database**. Select a published
Stable release and its exact tagged runtime manifest and setup source.
Existing instances continue on their current database; this guide is not
an upgrade or data repair procedure. For updater-capable Stable releases, see
[per-instance adoption and adjacent upgrades](UPDATER.md).

## 1. Prepare the installation

Prepare a dedicated HTTPS bot URL, a private setup directory outside the webroot, and a dedicated MariaDB database/account. PHP web and CLI must have the bot's existing extensions (`mysqli`/mysqlnd, `curl`, `zip`, `gd`, `mbstring`, `openssl`). Text/editor handling and Telegram presentation use `mbstring`; bulk/trial identifiers and encrypted financial evidence/delivery use OpenSSL, including AES-256-GCM. The Zarinpal hosted method also needs the `soap` extension (`SoapClient`) in the PHP handler executing that method; it is not a prerequisite for other payment methods. Current-source CI runs under PHP 8.5 only (this does not establish the installed web/CLI version or live PHP compatibility). The CLI Cron additionally needs `posix_geteuid`, `flock`, `proc_open`, an executable `PHP_BINARY` and Linux `/proc` descriptor information. Choose the actual CLI binary explicitly; it may differ from the web handler.

Create a Telegram bot through BotFather and privately retain its token, username and the Owner's numeric Telegram ID. Use separate identities and databases for separate installations. Keep Cron disabled while preparing the database and files; register the webhook only after that preparation is complete.

Extract **only the verified runtime ZIP** into the chosen bot directory. Keep the matching repository setup checkout, SQL, verification tools, credentials, dumps, backups and Cron logs outside served paths. Configure HTTPS and restrict private/internal files in the webserver; do not publish the complete development checkout. Use permissions appropriate to the actual PHP/Cron accounts, never a blanket `chmod 777`.

## 2. Match and verify the package

Obtain the release's runtime ZIP, manifest and checksum list from [GitHub Releases](https://github.com/ach1992/freedom-shop/releases). GitHub's automatic Source code archive is a setup-source snapshot, not the verified runtime ZIP. Obtain a private repository checkout at the manifest's exact `candidate` commit for schema files and verification tools; do not use latest main with an older runtime.

Verify the trusted checksum list and run the matching verifier from that private checkout:

```sh
python3 tools/package_current.py verify \
  --zip /private/setup/runtime.zip \
  --manifest /private/setup/runtime.zip.manifest.json
```

Expected: `verified:true`, the intended candidate/tree and the archive member count declared by that exact source manifest (do not rely on a historical fixed count). Verify every extracted member against the same manifest using the [installed-runtime verifier](INSTALL-DIAGNOSTICS.md), not just a file count. Keep the consolidated root `LICENSE` accompanying the runtime. The runtime ZIP excludes the separate `LICENSES/` directory, `THIRD-PARTY-NOTICES.md`, `baseInfo.php` and database installer. The matching source revision retains the original license documents, editable third-party source and build materials; retain it separately from the served runtime.

## 3. Initialize only the new empty database

From the **matching private setup checkout**, have the database administrator create a dedicated empty database with CHARACTER SET `utf8mb4` and COLLATE `utf8mb4_unicode_ci`. The schema uses that default for every table; explicit binary/ASCII columns preserve exact identity semantics. Use an account scoped to that database; schema preparation needs DDL privileges. Do not use a global database administrator credential in the bot's runtime configuration.

Import **only** `database/current-schema.sql` once into the new empty database:

```sh
mariadb --user=INSTALL_DB_USER --password NEW_EMPTY_DB < database/current-schema.sql
```

Replace both placeholders. The consolidated schema contains no customer data,
credentials, migrations, import decisions or automatic upgrade code.
It contains the complete current InnoDB schema, excluding five
unused historical tables (`admins`, `black_list`, `servers`,
`bank_buy_invoice_claims`, `automatic_renewal_attempts`). Never apply it to an existing database.
The disposable [fresh-schema proof](../tools/test_wallet_first_fresh_schema.py)
validates the exact current schema, mandatory money, identity, delivery,
service constraints and current settings defaults. Support history permits
nullable original chat/message and content-kind fields without fabricating
missing identity. Bot and gateway settings menus work on empty or partially
configured documents; payment methods remain off until configured. Native
connection configuration belongs to the provider adapter.

See [current storage and isolation](CURRENT-STORAGE-HYGIENE.md) for retained
evidence and database isolation. New users and requests are created by the
current runtime. Investigate a failed initialization statement and prepare a
clean empty database; never use force or replay partly completed imports.

## 4. Create private per-bot configuration

Copy the selected runtime's `baseInfo.example.php` to `baseInfo.php` **only for this new installation**. Existing installations preserve their own private file. Fill in:

| Field | Required value |
| --- | --- |
| `$botToken` | This bot's private BotFather token |
| `$botUsername` | This bot's username without `@` |
| `$botUrl` | Its absolute HTTPS bot-root URL, without `/bot.php` and **with a trailing `/`**, e.g. `https://example.invalid/bot-a/` |
| `$admin` | Owner's positive numeric Telegram ID |
| `$dbUserName`, `$dbPassword`, `$dbName` | This installation's dedicated MariaDB credentials/database; runtime connects to `localhost` |
| `$telegramWebhookSecret` | A unique random per-bot secret matching Telegram webhook registration |

Replace the empty `$telegramWebhookSecret` in the example with a unique
random secret generated locally from 32 random bytes encoded as hexadecimal.
AChBot requires 16–256 ASCII letters, digits, `_` or `-`; no shared PHP
environment fallback is read. Keep the secret and token out of public outputs,
Git and shared logs. Preserve the existing secret during upgrades because it
also protects persisted evidence. Run PHP syntax checking locally without
printing the file. Restrict file access to the accounts that actually need it.

The example documents optional per-instance settings as well. If using
NOWPayments, set `$nowpaymentsIpnSecret` to the merchant's IPN secret in
the private file; the gateway API key is separate and configured in the
bot UI. Without the IPN secret, new NOWPayments checkout is unavailable.
Leave `$nowpaymentsSettlementPolicy` unset unless an actual merchant
settlement quote policy is configured. It is optional quote metadata, not a
secondary deposit or payout requirement for an authenticated matching
finished invoice. For updater access, configure both private login fields
as described in [Updater](UPDATER.md).

Only primary `$admin` belongs in private staff configuration; use the administrator list for other staff. Use the gateway/channel UI for destinations, credentials and rates. `$joinLink` is an optional private-channel join fallback; leave it empty if not used. Private `$inviteReward` is ignored: configure invitation gifts after Wallet in gateway/channel settings; unset/invalid/zero disables future gifts.

### Optional Telegram transport routing

No change is required for ordinary Telegram installations. The optional
private `$achbotTelegramTransport` array in `baseInfo.php` controls the
Bot API origin (methods, multipart uploads and relative file downloads),
the Telegram test-network path, and the trusted webhook source addresses.

For an independently authorized official Test Network bot, the test path
can be selected in that installation's private configuration:

```php
$achbotTelegramTransport = [
    'test_network' => true,
];
```

Use the actual trusted API origin and sender CIDRs when a non-default
transport is necessary. Do not copy test routing into another installation.

Omitting these settings preserves the existing official API origin and
Telegram source ranges. An explicit source list replaces, rather than
extends, the default ranges. Use the actual trusted sender address or CIDR
(IPv4 or IPv6); the application does not trust caller-supplied forwarding
headers. The per-installation webhook secret remains mandatory. Malformed
configuration fails before database initialization; it never silently
falls back to the production endpoint. Configure only a trusted API server:
it receives the bot token and message payloads. Use HTTPS for remote
connections, and isolate test endpoints from real bots.

`test_network: true` inserts the test-network path segment in method and
file URLs. URL construction is regression-tested; authenticated real
Telegram Test Network acceptance is separate. The current file contract
uses relative downloadable file paths; an absolute filesystem path from
Telegram's local-server `--local` mode has not been qualified. Do not
interpret configurable routing as a completed Local Bot API Server migration.

## 5. Register the webhook and configure the bot

Using a trusted private Bot API client, call Telegram [`setWebhook`](https://core.telegram.org/bots/api#setwebhook) for this exact bot:

| Parameter | Value |
| --- | --- |
| `url` | `https://YOUR_HOST/YOUR_BOT_DIRECTORY/bot.php` |
| `secret_token` | Exactly the private `$telegramWebhookSecret` value |

Telegram sends HTTPS POST updates with `X-Telegram-Bot-Api-Secret-Token`. AChBot checks that header before database initialization. Keep the HTTP header intact through any proxy and preserve the actual trusted sender IP for the configured ingress allowlist (Telegram's existing ranges by default); do not disable authentication/IP checks to make a proxy work. Ensure delivery includes `message` and `callback_query` updates. Do not casually drop pending updates or share this bot token with another running deployment.

Expected: `setWebhook` succeeds; private `getWebhookInfo` reports the exact intended URL and no continuing delivery error; Owner sends `/start` and receives the ordinary menu. A browser GET or a request without the secret should return 403, not a setup page. If delivery fails, inspect the actual web PHP handler, file provenance and private logs using [installation diagnostics](INSTALL-DIAGNOSTICS.md). Never post token-bearing API URLs or secrets in an Issue.

Before public use, configure:

- Owner's administrator list, intended levels and message-receiving preferences.
- Bot Settings instance messages and explicit config/subscription QR switches; gateway/channel support, reports, membership and optional private invite URL.
- Supported servers and plans. Native PasarGuard requires actual Groups/Hosts, scoped API access and a verified absolute subscription URL prefix before account admission; see its [contract](PASARGUARD-CONTRACT.md).
- Each server's purchase-delivery and order-page display choices. Current runtime supports subscription/config/auxiliary toggles, ordered exact-name selections (default 3/max 10 inline), purchase-only QR cycling and separate explicit order QR actions; see [presentation](SUBSCRIPTION-PRESENTATION.md).
- Intended payment credentials, destinations, rates and eligibility before enabling a method. Shared `manualUsdtRateToman` covers USDT/NOWPayments; TRX has its own rate. Manual crypto still needs human receipt verification. The managed invitation gift starts disabled until deliberately set in the same gateway/channel editor.
- Keep `smsApiVerifyState` and `giftApiVerifyState` OFF until the complete current schema, OpenSSL AES-256-GCM support and the existing per-bot webhook secret are verified. Then configure the actual SMS API URL/token and positive monitoring horizon, or gift API URL/key ID/secret and explicit rial/toman unit, through the administrator UI. Optional filters remain optional. See [API setup](API-PAYMENT-EVIDENCE.md#configuration-before-api-enablement); configuration alone does not test a remote credential or consume evidence.

## 6. Configure Cron and its private lock

First identify the effective OS account that will run Cron and the correct PHP CLI. The private local lock directory must stay **outside all served webroots and the bot installation**, owned by that exact account with mode `0700`.

**Current stable source:** the first top-level CLI coordinator run creates missing components with mode `0700` under trusted existing parents. Concurrent first runs still admit only one batch for that bot. An existing valid directory/file is reused without chmod, chown or inode replacement; unsafe paths stop with a diagnostic before any worker. There is no privileged creation or fallback inside the bot: a non-root Cron user unable to create `/var/lib/achbot/cron-locks` must select an external path beneath a trusted writable parent with `ACHBOT_CRON_LOCK_DIR`, or use administrator provisioning. Child modes, HTTP requests and includes do not create these directories.

The following commands also provide an explicit administrator-provisioning option when needed.

The default is `/var/lib/achbot/cron-locks`. For a **fresh host with verified root-run Cron**, inspect existing paths/owners/symlinks first. Only when these directories are absent and their parents trusted, a system administrator can provision:

```sh
sudo install -d -m 0755 -o root -g root /var/lib/achbot
sudo install -d -m 0700 -o root -g root /var/lib/achbot/cron-locks
sudo stat -c '%U:%G %a %n' /var/lib/achbot /var/lib/achbot/cron-locks
```

Expected lock-directory ownership/mode: `root:root 700`. Do not overwrite or change an unexpected existing path. For non-root Cron, use a separate private directory owned by its user and set `ACHBOT_CRON_LOCK_DIR` in that Cron command. A root-owned 0700 directory cannot be reused by another UID. Do not make it 0777. Use an absolute canonical path without symlink aliases; ancestors must be root- or scheduler-owned, without untrusted write access (a root-owned sticky ancestor is permitted).

For aaPanel-managed Cron logs, configure log rotation in the **host scheduler** using that installation's actual log path and Owner-approved retention. The bot does not rotate aaPanel-managed files; avoid copying identifiers from another tenant or suppressing useful diagnostics.

Cron diagnostics should remain enabled. The corrected shared `config.php` does not perform Telegram membership lookups or use unbound callback variables during CLI runs. An unsynchronized customer payment message emits `achbot_payment_telegram_edit_deferred` with `pay_id`, `ref_id`, `kind`, `category`, bounded `tg_code` and `markup_only` (a repaired keyboard does **not** prove the old text was changed). Definite missing/non-editable originals are retired without an ACK; forbidden originals retry no sooner than six hours, transient failures after three minutes, and Telegram retry_after is honored. These are per-attempt failure signals, not routine success prints. Native diagnostics use the current PasarGuard adapter and original account identity. Never log credentials or token-bearing links. Preserve financial and provider failure logs; investigate persistent categories instead of muting them or clearing the log.

After settings/readiness preparation, schedule **one invocation per minute**. In aaPanel select the one-minute schedule and put only the command below in its command field. In a normal crontab, prefix the command with `* * * * *`. Replace paths with this installation's actual paths and pre-create its private writable log directory:

```sh
cd /absolute/bot/path && /absolute/path/to/php /absolute/bot/path/settings/cronRunner.php >> /private/log/path/cron.log 2>&1
```

For a custom lock directory, the command form is:

```sh
cd /absolute/bot/path && ACHBOT_CRON_LOCK_DIR=/private/cron-user/bot-locks /absolute/path/to/php /absolute/bot/path/settings/cronRunner.php >> /private/log/path/cron.log 2>&1
```

The CLI working directory must be that bot's root. Verify the actual scheduled account, PHP extensions/functions and private path/log permissions. An unavailable or unsafe lock stops before workers with exit `78`; the current coordinator includes the failing path and reason in its private Cron diagnostic. Do not run the real runner manually as a harmless readiness check: its workers have service, reward and financial effects.

The coordinator runs four separate processes, in order: `gift2all.php`, admitted `broadcast`, `rewardReport.php`, admitted `services`. Schedule none of those separately alongside it. Retired scheduler entrypoints are not part of the runtime. Do not rely on aaPanel's saved `flock` checkbox as evidence that external locking is active; the coordinator enforces its own lease.

**Multiple bots:** same server + same effective OS user may share one private lock directory. Each canonical absolute bot directory hashes to its own `achbot-cron-<hash>.lock`, so bots do not block each other's Cron. Different OS users need separate owned directories. On a new server the coordinator creates missing paths when its OS user has permission. An overlapping invocation of the same bot is skipped, not queued. Never delete, rotate or recreate its lock file while any coordinator/child is active. Moving an active installation or changing its lock directory requires a coordinated stop/cutover so old and new paths cannot run together. The lease prevents overlapping batches, not every duplicate financial effect after an uncertain partial operation.

### Telegram database backup delivery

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

Never restore a partial set or a mismatched checksum. Actual DB restoration
must first be rehearsed on an isolated database.

## 7. Verify before customer use

Confirm the exact runtime/manifest, expected schema and intended settings with the
[read-only readiness preflight](PAYMENT-READINESS-PREFLIGHT.md). It binds the trusted
manifest to the clean release checkout and installed source, derives required
database metadata from the consolidated current schema, and uses current runtime
storage guards with a SELECT-only account. Exit 3 on an untouched database
means the structure is ready but payment configuration is not yet complete.
It does not decrypt credentials, verify the private encryption key, execute
workers or certify live provider access. Validate actual Native plan groups,
private configuration and real operational acceptance separately. See the
[current automatic renewal contract](AUTOMATIC-RENEWAL-SAFETY.md).

On the selected isolated bot, verify Owner access, ordinary-user restrictions, current server/config display, explicit QR actions, cancellation and safe invalid-input behavior. Observe the actual scheduler's private logs and absence of overlapping batches. Use a separately authorized representative provider/payment acceptance plan with controlled accounts and funds; this source guide does not execute or approve live tests. A successful browser payment return is not settlement proof; never automatically retry a transaction or provider mutation after an ambiguous result.

Keep a private installation record: release/source/tree, manifest/checksum, database initialization results, PHP web/CLI identities, webhook URL (no token/secret), Cron user/command/lock path, verification results and recovery location. Real source/config/database backups need protected storage and a rehearsed restore; do not publish them in GitHub.

Existing installations preserve financial/native history and private configuration. Do not replay old open workflows. Reconcile actual money, capacity holds and Native effects separately; never run a fresh schema against an existing database.
