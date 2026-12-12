<?php
// Local-only secrets and deployment settings. Copy to baseInfo.php for a new
// installation and fill in privately. Never replace an existing baseInfo.php
// with this example or commit real credentials. See docs/FRESH-INSTALL.md.
error_reporting(0);

// Required bot and local MariaDB configuration.
$botToken = 'REPLACE_WITH_TELEGRAM_BOT_TOKEN';
$botUsername = 'REPLACE_WITH_BOT_USERNAME'; // Without @.
$botUrl = 'https://example.invalid/your/bot/'; // HTTPS bot root, trailing slash.
$admin = 0; // Replace with the Owner's positive numeric Telegram ID.
$dbUserName = 'REPLACE_WITH_DB_USER';
$dbPassword = 'REPLACE_WITH_DB_PASSWORD';
$dbName = 'REPLACE_WITH_DB_NAME';

// Required: generate a unique secret locally (e.g. bin2hex(random_bytes(32))).
// Use the same value as Telegram setWebhook's secret_token. The empty value
// cannot authenticate requests. Preserve the existing secret on upgrades:
// it also protects persisted financial/Native evidence.
$telegramWebhookSecret = '';

// Optional private-channel invite fallback. Configure channels in the bot UI.
$joinLink = '';

// Required only when using NOWPayments. Use the merchant's IPN secret,
// not its API key (the latter is configured in the gateway settings).
// Leave empty if NOWPayments is not used. Keep the original secret private.
$nowpaymentsIpnSecret = '';

// Optional NOWPayments settlement quote metadata. Leave UNSET unless an
// actual merchant policy is configured. It is not a second payout threshold
// for an authenticated, matching finished invoice.
// $nowpaymentsSettlementPolicy = [
//     'outcome_currency' => 'REPLACE_WITH_ACTUAL_ASSET_CODE',
//     'minimum_outcome_per_usd' => 'REPLACE_WITH_POSITIVE_DECIMAL',
// ];

// Optional per-installation updater login. Both fields are required to use
// the updater panel. Generate the hash privately using PHP password_hash;
// there is no default credential. See docs/UPDATER.md.
// $updaterUsername = '';
// $updaterPasswordHash = '';

// Optional per-installation Telegram Bot API routing; omit for Telegram's
// normal hosted API and its existing webhook source ranges. Use only a trusted
// server; the bot's token and messages are sent to this endpoint.
// $achbotTelegramTransport = [
//     'api_base_url' => 'http://127.0.0.1:18790',
//     'test_network' => false,
//     'webhook_source_cidrs' => ['127.0.0.1/32'],
// ];
// The private webhook secret remains required regardless of endpoint.

// Optional presentation policy, isolated per bot. No visible change by default.
// Use valid Custom Emoji IDs only after checking bot eligibility and Telegram.
$achbotTelegramPresentation = [
    'premium_emoji_enabled' => false,
    'premium_emoji_ids' => [],  // e.g. '✅' => 'VALID_CUSTOM_EMOJI_ID'
    'button_styles_enabled' => false,
    'button_styles' => [
        'callback_data' => [],  // e.g. 'buySubscription' => 'primary'
        'reply_text' => [],     // exact reply labels; never changes their text
    ],
];

// Optional PROCESS ENVIRONMENT overrides (NOT PHP variables). Configure
// these only in the relevant PHP/Cron execution environment when needed.
// ACHBOT_CRON_LOCK_DIR: default /var/lib/achbot/cron-locks
// ACHBOT_MYSQLDUMP_BIN: absolute dump executable; default auto-discovery
// ACHBOT_MYSQLDUMP_SOCKET: absolute database socket; default client settings
// ACHBOT_BACKUP_PART_BYTES: default 45,000,000 for split archives (50 MB cap)
// ACHBOT_BACKUP_UPLOAD_TIMEOUT_SECONDS: default size-dependent timeout
// ACHBOT_TELEGRAM_LOG_SUCCESS: 1 enables routine successful transport logs
