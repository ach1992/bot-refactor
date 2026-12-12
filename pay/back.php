<?php

// The same short per-instance activation barrier also protects settlement.
require_once dirname(__DIR__).'/src/Updater/Gate.php';
$achbotPaymentActivationLease = \AchBot\Updater\Gate::enter(dirname(__DIR__));
if ($achbotPaymentActivationLease === false) {
    http_response_code(503);
    header('Cache-Control: no-store');
    exit;
}

require __DIR__.'/Return.php';
