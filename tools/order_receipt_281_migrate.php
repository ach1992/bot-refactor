<?php
declare(strict_types=1);
/** Offline, fenced-instance receipt mirror conversion. No web ingress or raw payload output. */
if (PHP_SAPI!=='cli') {http_response_code(404);exit;}
require_once __DIR__.'/storage_migration_cli.php';
require_once __DIR__.'/order_receipt_281_migration.php';
achbotStorageMigrationCli('achbotOrderReceiptMirrorMigrate','receipt_mirror',false);
