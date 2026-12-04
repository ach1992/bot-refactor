<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/ImportPreview.php';

/** Old unused cache, not an import deadline. A current preview can stay
 * usable indefinitely. Only source-owned supersession, successful attach
 * or the locked absence of a current matching preview makes a row obsolete. */
function achbotImportRetentionNext(mysqli $db,int $cutoff,int $ceiling,int $after): ?array {
    if ($cutoff<=0) return null;
    return achbotProviderRow($db,'SELECT id,added_by FROM add_link
        WHERE id>? AND id<=? AND (created_at IS NULL OR created_at<=FROM_UNIXTIME(?))
        ORDER BY id LIMIT 1','iii',[$after,$ceiling,$cutoff]);
}
function achbotImportRetentionFactLocked(mysqli $db,array $target,int $cutoff,bool $preview): array {
    if ($cutoff<=0 || (int)achbotProviderRow($db,'SELECT @@in_transaction AS n')['n']!==1)
        throw new LogicException('import_retention_transaction');
    $skip=['eligible'=>false,'payload_bytes'=>0,'reason'=>null];
    $blocked=$skip;$blocked['reason']='import_preview_evidence_unconfirmed';
    $actor=(int)$target['added_by'];$id=(int)$target['id'];
    if ($actor<=0 || $id<=0) return $blocked;
    // Same owner-first lock as preview publication/recipient CAS/adoption.
    // The unique userid range also protects the absent actor until commit.
    $q=achbotProviderStatement($db,'SELECT id,temp FROM users WHERE userid=? LIMIT 2 FOR UPDATE','i',[$actor]);
    $users=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    if (count($users)>1) return $blocked;
    $row=achbotProviderRow($db,'SELECT id,added_by,created_at,
        OCTET_LENGTH(remark)+OCTET_LENGTH(token) AS payload_bytes
        FROM add_link WHERE id=? AND (created_at IS NULL OR created_at<=FROM_UNIXTIME(?)) FOR UPDATE','ii',[$id,$cutoff]);
    if (!$row) return $skip;
    if ((int)$row['added_by']!==$actor || $row['created_at']===null) return $blocked;
    $temp=$users[0]['temp']??null;
    $keeper=null;
    if (is_string($temp) && $temp!=='') {
        $p=json_decode($temp,true);
        if (is_array($p) && array_key_exists('import_url',$p)) {
            // Mirror the existing route's token/remark lookup. Do not
            // introduce a provider/status/role/age restriction to import.
            if (!is_string($p['import_url']) || !is_string($p['remark']??null) ||
                trim($p['remark'])==='') return $blocked;
            $parts=achbotExternalSubscriptionParts($p['import_url']);
            if (!$parts) return $blocked;
            // Same collation and binary bearer comparison as adoption.
            // One exact matching credential is sufficient even if its
            // original cache contains duplicates. Preserve the oldest.
            $keeper=achbotProviderRow($db,'SELECT id FROM add_link WHERE added_by=?
                AND remark=? AND BINARY token=BINARY ? ORDER BY id LIMIT 1 FOR UPDATE',
                'iss',[$actor,trim($p['remark']),$parts['token']]);
            if (!$keeper) return $blocked;
        } elseif (json_last_error()!==JSON_ERROR_NONE && str_contains($temp,'import_url')) {
            // Damaged import-shaped state must not be guessed away.
            return $blocked;
        }
    }
    if ($keeper && (int)$keeper['id']===$id) return $skip;
    if (!$preview) {
        $q=achbotProviderStatement($db,'DELETE FROM add_link WHERE id=? AND added_by=?','ii',[$id,$actor]);
        $n=$q->affected_rows;$q->close();
        if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('import_retention_write');
    }
    return ['eligible'=>true,'payload_bytes'=>(int)$row['payload_bytes'],'reason'=>null];
}
