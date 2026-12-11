<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/FollowupRetention.php';

/** Exact duplicate original operational content only. A unique event
 * may be the only surviving proof of a deleted or changed business object. */
function achbotOperationalRetentionScope(array $r): bool {
    return is_string($r['operational_ref']??null) && $r['operational_ref']!=='' &&
        $r['pay_row_id']===null && $r['service_operation_id']===null && $r['wallet_entry_id']===null &&
        $r['kind']==='send' && $r['message_id']===null &&
        achbotFollowupOperationalStage($r['stage']) &&
        in_array($r['role'],['service_admin','report_actor','service_channel','customer'],true) &&
        ($r['state']??'acknowledged')==='acknowledged';
}
function achbotOperationalRetentionNext(mysqli $db,int $cutoff,int $ceiling,int $after): ?array {
    if ($cutoff<=0) return null;
    return achbotProviderRow($db,"SELECT id,service_operation_id,wallet_entry_id,pay_row_id,operational_ref,stage,
        kind,role,recipient,message_id FROM payment_followup_intents
        WHERE id>? AND id<=? AND operational_ref IS NOT NULL AND state='acknowledged'
        AND updated_at<=FROM_UNIXTIME(?) AND acknowledged_at<=FROM_UNIXTIME(?)
        AND body_source_intent_id IS NULL AND kind='send' AND message_id IS NULL
        ORDER BY id LIMIT 1",'iiii',[$after,$ceiling,$cutoff,$cutoff]);
}
function achbotFollowupDuplicateProof(array $r,string $history,array $source,string $sourceHistory,bool $service): string {
    return ($service?'achfs1:':'achfo1:').hash_hmac('sha256',json_encode([$service?'AChBot/service-report-duplicate/v1':'AChBot/operational-duplicate/v1',
        achbotFollowupRetentionProof($r,$history),(string)$source['id'],
        achbotFollowupRetentionProof($source,$sourceHistory)],JSON_THROW_ON_ERROR),achbotPaymentEvidenceKey());
}
/** Historical evidence only: never use this reader to claim or deliver a
 * packet. Both original journals, identities and immutable source digest
 * are authenticated; the original wire recipient remains on the target.
 * Nonlocking readers of immutable terminal evidence (agency generations)
 * may use the same validator without taking a conflicting recipient lock. */
function achbotOperationalRetainedEvidence(mysqli $db,array $r,bool $locking=true): ?array {
    return achbotFollowupDuplicateRetainedEvidence($db,$r,false,$locking);
}
function achbotFollowupDuplicateRetainedEvidence(mysqli $db,array $r,bool $service,bool $locking=true): ?array {
    $scope=$service?'achbotServiceReportDuplicateScope':'achbotOperationalRetentionScope';
    if (!$scope($r) || $r['state']!=='acknowledged' ||
        !preg_match($service?'/^achfs1:[a-f0-9]{64}$/D':'/^achfo1:[a-f0-9]{64}$/D',(string)$r['sealed_payload']) ||
        (int)$r['body_source_intent_id']<=0 || (int)$r['body_source_intent_id']>=(int)$r['id']) return null;
    $source=achbotProviderRow($db,'SELECT * FROM payment_followup_intents WHERE id=?'.($locking?' FOR UPDATE':''),
        'i',[(int)$r['body_source_intent_id']]);
    if (!$source || !$scope($source) || $source['state']!=='acknowledged' || $source['body_source_intent_id']!==null ||
        $source['service_operation_id']!==$r['service_operation_id'] ||
        $source['operational_ref']!==$r['operational_ref'] || $source['stage']!==$r['stage'] ||
        $source['pay_fingerprint']!==$r['pay_fingerprint']) return null;
    $history=achbotFollowupRetentionHistoryLocked($db,$r,null,!$service,$locking);
    $sourceHistory=achbotFollowupRetentionHistoryLocked($db,$source,null,!$service,$locking);
    if ($history===null || $sourceHistory===null ||
        !hash_equals($r['sealed_payload'],achbotFollowupDuplicateProof($r,$history,$source,$sourceHistory,$service))) return null;
    $event=null;$packet=achbotFollowupDecodePacket($db,null,$source,$source['pay_fingerprint'],$event);
    return ($service?$event===null:$event!==null) && $packet!==null?['event'=>$event,'content'=>$packet]:null;
}
/** Caller owns the same original recipient session lease and atomic
 * maintenance checkpoint as ordinary followup retention. The earlier ACK
 * original cannot be modified by the unattempted-only bulk compactor. */
function achbotOperationalRetentionFactLocked(mysqli $db,array $target,int $cutoff,bool $preview): array {
    $skip=['eligible'=>false,'payload_bytes'=>0,'reason'=>null];
    $blocked=$skip;$blocked['reason']='operational_evidence_unconfirmed';
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS n')['n']!==1 ||
        (int)achbotProviderRow($db,'SELECT IS_USED_LOCK(?)=CONNECTION_ID() AS n','s',
            [achbotFollowupLeaseName($db,$target)])['n']!==1)
        throw new LogicException('operational_retention_lease_missing');
    $r=achbotProviderRow($db,"SELECT * FROM payment_followup_intents WHERE id=? AND state='acknowledged'
        AND updated_at<=FROM_UNIXTIME(?) AND acknowledged_at<=FROM_UNIXTIME(?) FOR UPDATE",
        'iii',[(int)$target['id'],$cutoff,$cutoff]);
    if (!$r || $r['body_source_intent_id']!==null || achbotFollowupRetentionMarker($r)) return $skip;
    if (!achbotOperationalRetentionScope($r)) return $blocked;
    foreach ($target as $field=>$value) if ($r[$field]!==$value) return $blocked;
    $history=achbotFollowupRetentionHistoryLocked($db,$r,$cutoff,true);
    $event=null;$packet=achbotFollowupDecodePacket($db,null,$r,$r['pay_fingerprint'],$event);
    if ($history===null || $event===null || $packet===null) return $blocked;
    return achbotFollowupDuplicateBodyLocked($db,$r,$history,$packet,$event,$preview);
}
/** The caller has already validated the target and holds its source
 * transaction/lease. Reuse the same direct, earlier-original algorithm
 * across operational events and service report continuation pages. */
function achbotFollowupDuplicateBodyLocked(mysqli $db,array $r,string $history,array $packet,?array $event,
    bool $preview,?callable $validateService=null): array {
    $skip=['eligible'=>false,'payload_bytes'=>0,'reason'=>null];
    $service=$validateService!==null;
    $scope=$service?'achbotServiceReportDuplicateScope':'achbotOperationalRetentionScope';
    if (!$scope($r) || $r['state']!=='acknowledged' || $r['body_source_intent_id']!==null) return $skip;
    // An original with dependants must remain a direct source forever.
    if (achbotProviderRow($db,'SELECT id FROM payment_followup_intents WHERE body_source_intent_id=? LIMIT 1 FOR UPDATE',
        'i',[(int)$r['id']])) return $skip;
    $after=0;
    // The original operational_ref/intent_key index owns the event range.
    // Walk only original earlier ACK siblings, in bounded keyset pages.
    do {
        $q=achbotProviderStatement($db,"SELECT * FROM payment_followup_intents WHERE ".($service?"service_operation_id=?":"operational_ref=?")." AND stage=?
            AND pay_fingerprint=? AND id>? AND id<? AND state='acknowledged'
            AND body_source_intent_id IS NULL ORDER BY id LIMIT 32 FOR UPDATE",
            ($service?'issii':'sssii'),[$service?(int)$r['service_operation_id']:$r['operational_ref'],$r['stage'],$r['pay_fingerprint'],$after,(int)$r['id']]);
        $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
        foreach ($rows as $source) {
            $after=(int)$source['id'];
            if (!$scope($source) || achbotFollowupRetentionMarker($source)) continue;
            $originalEvent=null;$original=$service?$validateService($source):achbotFollowupDecodePacket($db,null,$source,$source['pay_fingerprint'],$originalEvent);
            if ($originalEvent!==$event || $original!==$packet) continue;
            $sourceHistory=achbotFollowupRetentionHistoryLocked($db,$source,null,!$service);
            if ($sourceHistory===null) continue;
            $proof=achbotFollowupDuplicateProof($r,$history,$source,$sourceHistory,$service);
            $bytes=strlen($r['sealed_payload'])-strlen($proof);
            if ($bytes<=0) return $skip;
            if (!$preview) {
                $s=achbotProviderStatement($db,'UPDATE payment_followup_intents SET sealed_payload=?,
                    body_source_intent_id=?,updated_at=updated_at WHERE id=? AND body_source_intent_id IS NULL',
                    'sii',[$proof,(int)$source['id'],(int)$r['id']]);
                $n=$s->affected_rows;$s->close();
                if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('operational_retention_write');
            }
            return ['eligible'=>true,'payload_bytes'=>$bytes,'reason'=>null];
        }
    } while(count($rows)===32);
    return $skip;
}
