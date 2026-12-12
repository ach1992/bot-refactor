<?php
/** AChBot canonical public checkout controller and directly includable initiation implementation. */
// Only the directly served checkout needs a new lease; internal callers
// already own the authenticated webhook/worker request lifetime.
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    require_once dirname(__DIR__).'/src/Updater/Gate.php';
    $achbotPaymentActivationLease = \AchBot\Updater\Gate::enter(dirname(__DIR__));
    if ($achbotPaymentActivationLease === false) {
        http_response_code(503);
        header('Cache-Control: no-store');
        exit;
    }
}
require __DIR__.'/Checkout.php';
