<?php
declare(strict_types=1);
if (PHP_SAPI!=='cli') {http_response_code(404);exit;}
require_once __DIR__.'/storage_migration_cli.php';
require_once __DIR__.'/message_storage_migration.php';
achbotStorageMigrationCli('achbotMessageStorageMigrate','message_migration');
