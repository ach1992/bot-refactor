<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Panel/ProviderStorage.php';

/** Nonblocking acquisition of existing source-owned session leases.
 * Never acquire while holding a row transaction; release in reverse order. */
function achbotRetentionAcquireLeases(mysqli $db,array $names): array {
    $locks=[];$complete=false;
    try {
        foreach ($names as $name) {
            $r=achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS acquired','s',[$name]);
            if ($r['acquired']===null) throw new RuntimeException('retention_domain_lease_unknown');
            if ((int)$r['acquired']!==1) return [];
            $locks[]=$name;
        }
        $complete=true;
        return $locks;
    } finally {if (!$complete) achbotRetentionReleaseLeases($db,$locks);}
}
function achbotRetentionReleaseLeases(mysqli $db,array $locks): void {
    $failure=null;
    foreach (array_reverse($locks) as $name) {
        try {
            $r=achbotProviderRow($db,'SELECT RELEASE_LOCK(?) AS released','s',[$name]);
            if ((int)($r['released']??0)!==1) throw new RuntimeException('retention_domain_lease_release');
        } catch (Throwable $e) {$failure??=$e;}
    }
    if ($failure!==null) throw $failure;
}
