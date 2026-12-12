# AChBot fresh installation

For a **new bot with a new, empty database**. For an existing bot use
[Server migration](SERVER-MIGRATION.md) or [Backup and restore](BACKUP-RESTORE.md).
Select the published Stable and its exact matching source and assets.

## 1. Prepare the installation

- Linux, HTTPS, MariaDB, and PHP web/CLI. PHP 8.5 is the current source
  CI version; verify the actual handler and CLI.
- PHP extensions: mysqli/mysqlnd, curl, zip, gd, mbstring and openssl
  (including AES-256-GCM); SOAP only if using Zarinpal.
- CLI posix_geteuid, flock, proc_open, executable PHP_BINARY and Linux
  /proc. The updater needs HTTPS access to the bot URL and official GitHub
  releases. Git, Python 3, unzip and MariaDB client/dump tools are needed
  for setup/verification/recovery.

**aaPanel example:**

1. In Website, create the site, choose PHP, configure DNS and SSL. Create
   an empty bot directory, e.g. `/bot/` below the document root.
2. In Database, create a dedicated MariaDB database and scoped user
   (utf8mb4, utf8mb4_unicode_ci).
3. In PHP, enable the extensions. Identify the actual web filesystem
   user, CLI path and scheduler account. Typical aaPanel values are
   `www`, `/www/server/php/85/bin/php` and `root`; verify yours.
4. Keep business Cron disabled until setup/readiness is complete. Create
   the bot in BotFather; retain its token, username and Owner's numeric
   Telegram ID privately.

A plain Nginx/PHP-FPM or another hosting setup uses the same requirements;
aaPanel is not required.

### Protect private paths

Keep source checkout, downloaded archives, SQL, backups and private logs
outside all served paths. The app requires `baseInfo.php` in the bot
root: protect it with appropriate ownership/mode (normally 0600) and
deny direct HTTP access. Deny the entire private updater directory,
including PHP files, indexes and aliases.

For Nginx, put these rules in the actual HTTPS vhost (aaPanel **URL Rewrite**
is suitable). Replace `/bot` with the actual URL path prefix, or omit it
for a bot at the domain root. Repeat for each bot in a shared vhost and
preserve unrelated rules.

```nginx
location = /bot/baseInfo.php { return 404; }
location = /bot/full_log.txt { return 404; }
location = /bot/.achbot-updater { return 404; }
location ^~ /bot/.achbot-updater/ { return 404; }
```

Exact and `^~` locations take precedence over a regex PHP handler even
when the handler is declared earlier. A later ordinary regex deny can
lose to PHP. Test the Nginx configuration before applying it. The
[updater doctor](UPDATER.md#2-qualify-the-host) verifies actual HTTPS
denial of static and PHP probes. For other handlers configure equivalent
denial and qualify the actual environment. Dot-prefix/Unix permissions
alone are not HTTP access control. Never use blanket chmod 777.

## 2. Match and verify the package

Download the intended published Stable's runtime ZIP, matching ZIP
manifest and SHA256SUMS from
[GitHub Releases](https://github.com/ach1992/freedom-shop/releases).
The GitHub source archive/full checkout is not a runtime installer.

Obtain a clean private checkout of the same tag (replace VERSION and
the private path):

```sh
git clone --branch VERSION --single-branch \
  https://github.com/ach1992/freedom-shop.git /private/setup/source
```

In the private directory containing the assets, verify the official
release checksum list:

```sh
sha256sum --ignore-missing -c SHA256SUMS
```

Both the runtime ZIP and its manifest must exist and report OK. From
the matching clean source checkout, verify the exact package (replace
these example file paths with the actual names):

```sh
python3 tools/package_current.py verify \
  --zip /private/setup/runtime.zip \
  --manifest /private/setup/runtime.zip.manifest.json
```

Expected: `verified:true` and the intended candidate. Extract only the
verified runtime ZIP into the empty bot directory:

```sh
unzip /private/setup/runtime.zip -d /absolute/bot/path
```

Set ownership/modes for the actual required web/Cron accounts. Retain
the root LICENSE and matching private source, including source-only
license materials. The runtime excludes baseInfo.php, installer SQL and
development tools. Verify extracted files with
[installed-runtime diagnostics](INSTALL-DIAGNOSTICS.md).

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

Set `$telegramWebhookSecret` (add it if absent from the selected tagged
example) to a unique random secret generated locally from 32 random bytes:

```sh
php -r 'echo bin2hex(random_bytes(32)), PHP_EOL;'
```

Use the actual PHP CLI. AChBot requires 16–256 ASCII letters, digits, `_` or `-`; no shared PHP
environment fallback is read. Keep the secret and token out of public outputs,
Git and shared logs. Preserve the existing secret during upgrades because it
also protects persisted evidence. Run PHP syntax checking locally without
printing the file (`php -l baseInfo.php`). Restrict file access to the accounts
that actually need it. If installing under aaPanel as root, for example,
with a verified www:www web owner and root-run Cron, set the ownership of
**only the newly prepared bot directory** and protect the private config:

```sh
chown -R www:www /absolute/bot/path
chmod 600 /absolute/bot/path/baseInfo.php
```

Use the actual account/group and path. An updater-enabled bot's filesystem
account must be able to replace its managed runtime files. Do not apply
these commands to a shared parent or unrelated installation.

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

For example, from the bot root using its actual PHP CLI/application account,
the existing private configuration and Telegram transport can register and
verify the webhook without printing the bot token or secret:

```sh
cd /absolute/bot/path
php <<'PHP'
<?php
require __DIR__ . '/baseInfo.php';
require __DIR__ . '/src/Telegram/Transport.php';
$url = rtrim($botUrl, '/') . '/bot.php';
$r = \AchBot\Telegram\Transport\requestOnce($botToken, __DIR__, 'setWebhook', [
    'url' => $url,
    'secret_token' => $telegramWebhookSecret,
    'drop_pending_updates' => false,
]);
if (($r->ok ?? false) !== true || ($r->result ?? false) !== true) {
    fwrite(STDERR, "Webhook registration not confirmed.\n");
    exit(1);
}
$i = \AchBot\Telegram\Transport\requestOnce($botToken, __DIR__, 'getWebhookInfo');
if (($i->ok ?? false) !== true || ($i->result->url ?? null) !== $url) {
    fwrite(STDERR, "Webhook verification not confirmed.\n");
    exit(1);
}
echo "Webhook URL verified.\n";
PHP
```

Execute registration only for the intended bot and cutover. If confirmation
fails, inspect private getWebhookInfo and transport diagnostics rather than
assuming the previous webhook was unchanged.

Telegram sends HTTPS POST updates with `X-Telegram-Bot-Api-Secret-Token`. AChBot checks that header before database initialization. Keep the HTTP header intact through any proxy and preserve the actual trusted sender IP for the configured ingress allowlist (Telegram's existing ranges by default); do not disable authentication/IP checks to make a proxy work. Ensure delivery includes `message` and `callback_query` updates. Keep drop_pending_updates false during a move; never share this bot token with another running deployment.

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

Prepare **one invocation per minute**. In aaPanel Cron use a one-minute shell script task with the actual command below. Leave it disabled until the readiness and optional updater setup are complete. In a normal crontab, prefix the command with `* * * * *`. Replace paths with this installation's actual paths and pre-create its private writable log directory:

```sh
cd /absolute/bot/path && /absolute/path/to/php /absolute/bot/path/settings/cronRunner.php >> /private/log/path/cron.log 2>&1
```

For a custom lock directory (root or non-root scheduler), the command form is:

```sh
cd /absolute/bot/path && ACHBOT_CRON_LOCK_DIR=/private/cron-user/bot-locks /absolute/path/to/php /absolute/bot/path/settings/cronRunner.php >> /private/log/path/cron.log 2>&1
```

The CLI working directory must be that bot's root. Verify the actual scheduled account, PHP extensions/functions and private path/log permissions. For [Updater qualification](UPDATER.md#2-qualify-the-host), use the scheduler's same account, PHP, working directory and lock environment, including any `ACHBOT_CRON_LOCK_DIR` override. An unavailable or unsafe lock stops before workers with exit `78`; the current coordinator includes the failing path and reason in its private Cron diagnostic. Do not run the real runner manually as a harmless readiness check: its workers have service, reward and financial effects.

The coordinator runs four separate processes, in order: `gift2all.php`, admitted `broadcast`, `rewardReport.php`, admitted `services`. Schedule none of those separately alongside it. Retired scheduler entrypoints are not part of the runtime. Do not rely on aaPanel's saved `flock` checkbox as evidence that external locking is active; the coordinator enforces its own lease.

**Multiple bots:** same server + same effective OS user may share one private lock directory. Each canonical absolute bot directory hashes to its own `achbot-cron-<hash>.lock`, so bots do not block each other's Cron. Different OS users need separate owned directories. On a new server the coordinator creates missing paths when its OS user has permission. An overlapping invocation of the same bot is skipped, not queued. Never delete, rotate or recreate its lock file while any coordinator/child is active. Moving an active installation or changing its lock directory requires a coordinated stop/cutover so old and new paths cannot run together. The lease prevents overlapping batches, not every duplicate financial effect after an uncertain partial operation.

### Telegram database backup delivery

See [Backup and restore](BACKUP-RESTORE.md#4-scheduled-telegram-database-backup-delivery).

## 7. Verify and start the bot

For an updater-capable release, optionally set up the per-instance
[Updater](UPDATER.md) now. Doctor and Cron doctor can qualify the host
with business Cron disabled. Complete adoption before relying on the panel.

Check the actual public HTTPS health endpoint (replace the URL):

```sh
curl -fsS https://example.invalid/bot/health.php
```

Expected: HTTP 200, `app: ok` and `checks.db: ok`. This is local health,
not proof of Telegram or merchant connectivity.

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

On the selected isolated bot, verify Owner access, ordinary-user restrictions, current server/config display, explicit QR actions, cancellation and safe invalid-input behavior. When ready, enable the single one-minute Cron task and observe its private logs and absence of overlapping batches. Use a separately authorized representative provider/payment acceptance plan with controlled accounts and funds; this source guide does not execute or approve live tests. A successful browser payment return is not settlement proof; never automatically retry a transaction or provider mutation after an ambiguous result.

Keep a private installation record: release/source/tree, manifest/checksum, database initialization results, PHP web/CLI identities, webhook URL (no token/secret), Cron user/command/lock path, verification results and recovery location. Real source/config/database backups need protected storage and a rehearsed restore; do not publish them in GitHub.

Existing installations preserve financial/native history and private configuration. Do not replay old open workflows. Reconcile actual money, capacity holds and Native effects separately; never run a fresh schema against an existing database.
