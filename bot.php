<?php

// ACHBOT_WEBHOOK_INGRESS_BEGIN
// All webhook-driven mutations must be authenticated BEFORE loading config.php:
// config.php initializes routes and may read request-derived state.
// Load only this installation's trusted private variables in global scope.
// config.php later uses require_once, so these bindings must not be function-local.
if (is_file(__DIR__ . '/baseInfo.php')) {
    require_once __DIR__ . '/baseInfo.php';
}
function achbotWebhookIngressAuthenticated(): bool {
    $secret=$GLOBALS['telegramWebhookSecret']??null;
    $received=$_SERVER['HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN']??null;
    return ($_SERVER['REQUEST_METHOD']??null)==='POST' &&
        is_string($secret) && strlen($secret)>=16 && strlen($secret)<=256 &&
        preg_match('/\A[A-Za-z0-9_-]+\z/D',$secret)===1 &&
        is_string($received) && hash_equals($secret,$received);
}
if (!achbotWebhookIngressAuthenticated()) {
    http_response_code(403);
    error_log('achbot_webhook_ingress_unverified');
    return;
}
// ACHBOT_WEBHOOK_INGRESS_END
// The per-instance updater only fences authenticated requests while replacing
// runtime. Non-2xx leaves unaccepted Telegram updates with their sender.
require_once __DIR__.'/src/Updater/Gate.php';
$achbotActivationLease = \AchBot\Updater\Gate::enter(__DIR__);
if ($achbotActivationLease === false) {
    http_response_code(503);
    header('Cache-Control: no-store');
    return;
}
require __DIR__.'/botRuntime.php';
