<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/ServiceDelivery.php';

/** Preserve the original source and packet digests. The compact AEAD body
 * authenticates the original binding, terminal parent and exact original
 * part/attempt journal, but cannot be used to send a customer packet. */
function achbotDeliveryRetentionParent(array $d): string {
    $fields=['id','service_operation_id','ordinal','effect_id','order_id','user_id','server_id',
        'source_digest','native_operation','native_target_key','payload_sha256','part_count',
        'state','attempt_count','dispatch_token','dispatched_at','acknowledged_at','last_actor',
        'last_result','created_at','updated_at','next_attempt_at'];
    $values=[];
    foreach ($fields as $field) $values[]=$d[$field]===null?null:(string)$d[$field];
    return hash('sha256',achbotServiceJson($values));
}
function achbotDeliveryRetentionTerminal(array $d): bool {
    return $d['state']==='acknowledged' && $d['dispatch_token']===null &&
        $d['next_attempt_at']===null && $d['last_result']==='acknowledged' &&
        $d['dispatched_at']!==null && $d['acknowledged_at']!==null &&
        $d['dispatched_at']<=$d['acknowledged_at'] && (int)$d['part_count']>0 &&
        (int)$d['attempt_count']>0 && preg_match('/^[a-f0-9]{64}$/D',(string)$d['source_digest'])===1 &&
        preg_match('/^[a-f0-9]{64}$/D',(string)$d['payload_sha256'])===1;
}
function achbotDeliveryRetentionPurpose(array $d): string {
    return 'delivery-terminal-retention:v1:'.$d['id'];
}
function achbotDeliveryRetainedDecode(array $d): ?array {
    if (!achbotDeliveryRetainedMarker($d) || !achbotDeliveryRetentionTerminal($d)) return null;
    $proof=achbotPaymentEvidenceUnprotect(achbotDeliveryRetentionPurpose($d),substr($d['sealed_payload'],7));
    if (!is_array($proof['binding']??null) ||
        !is_string($proof['parent']??null) || !hash_equals(achbotDeliveryRetentionParent($d),$proof['parent']) ||
        !is_string($proof['journal']??null) || !preg_match('/^[a-f0-9]{64}$/D',$proof['journal']) ||
        !hash_equals($d['source_digest'],hash('sha256',achbotServiceJson($proof['binding'])))) return null;
    return $proof;
}

/** No inferred ACKs, no prior UNKNOWN, no missing or contradictory history.
 * One ordered traversal binds every original part and attempt; no copies. */
function achbotDeliveryRetentionHistoryLocked(mysqli $db,array $d,?int $cutoff=null): ?string {
    if (!achbotDeliveryRetentionTerminal($d)) return null;
    $q=achbotProviderStatement($db,'SELECT * FROM payment_delivery_parts WHERE intent_id=? ORDER BY part_no FOR UPDATE','i',[(int)$d['id']]);
    $parts=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    if (count($parts)!==(int)$d['part_count']) return null;
    $h=hash_init('sha256');$last=[];
    foreach ($parts as $i=>$p) {
        if ((int)$p['part_no']!==$i+1 || $p['state']!=='acknowledged' ||
            $p['next_attempt_at']!==null || (int)$p['last_attempt_no']<=0 ||
            !preg_match('/^[a-f0-9]{64}$/D',(string)$p['payload_sha256'])) return null;
        $values=[];
        foreach (['intent_id','part_no','payload_sha256','state','last_attempt_no','next_attempt_at'] as $field)
            $values[]=$p[$field]===null?null:(string)$p[$field];
        hash_update($h,achbotServiceJson(['part',$values])."\n");
        $last[$i+1]=(int)$p['last_attempt_no'];
    }
    $q=achbotProviderStatement($db,'SELECT a.*,finished_at>FROM_UNIXTIME(?) AS too_new
        FROM payment_delivery_attempts a WHERE intent_id=? ORDER BY attempt_no FOR UPDATE',
        'ii',[$cutoff,(int)$d['id']]);
    $seen=0;$acked=[];$final=null;$previous=[];
    try {
        foreach ($q->get_result() as $a) {
            $part=(int)$a['part_no'];$n=(int)$a['attempt_no'];$result=$a['result'];
            if ($n!==++$seen || $seen>(int)$d['attempt_count'] || !isset($last[$part]) ||
                $n>$last[$part] || isset($acked[$part]) ||
                !preg_match('/^[a-f0-9]{32}$/D',(string)$a['dispatch_token']) ||
                $a['finished_at']===null || $a['finished_at']<$a['started_at'] || (int)$a['too_new']!==0 ||
                !in_array($result,['acknowledged','rejected','local_failed'],true)) return null;
            if ($result==='acknowledged') {
                if ($n!==$last[$part] || (int)$a['ack_chat_id']!==(int)$d['user_id'] ||
                    (int)$a['ack_message_id']<=0 || $a['telegram_error_code']!==null ||
                    $a['retry_after_seconds']!==null) return null;
                $acked[$part]=true;
            } elseif ($n===$last[$part] || $a['ack_chat_id']!==null || $a['ack_message_id']!==null)
                return null;
            // Claim transitions must be explainable by that part's own
            // preceding result. UNKNOWN history is deliberately retained.
            $expected=isset($previous[$part])?
                ($previous[$part]['retry_after_seconds']!==null?'pending':'rejected'):'pending';
            if ($a['claim_state']!==$expected ||
                ($expected==='rejected' ? (int)$a['actor_userid']<=0 : (int)$a['actor_userid']!==0)) return null;
            if ($result==='local_failed' && ($a['telegram_error_code']!==null || (int)$a['retry_after_seconds']<=0)) return null;
            if ($result==='rejected' && !in_array((int)$a['telegram_error_code'],[400,401,403,404,409,429],true)) return null;
            $values=[];
            foreach (['id','intent_id','attempt_no','dispatch_token','actor_userid','result','started_at',
                'finished_at','part_no','claim_state','telegram_error_code','retry_after_seconds','ack_chat_id','ack_message_id'] as $field)
                $values[]=$a[$field]===null?null:(string)$a[$field];
            hash_update($h,achbotServiceJson(['attempt',$values])."\n");
            $previous[$part]=$a;$final=$a;
        }
    } finally {$q->close();}
    if ($seen!==(int)$d['attempt_count'] || count($acked)!==count($parts) ||
        !$final || $final['result']!=='acknowledged' ||
        $final['started_at']<$d['dispatched_at'] || $final['finished_at']>$d['acknowledged_at'] ||
        (int)$final['actor_userid']!==(int)$d['last_actor']) return null;
    return hash_final($h);
}
function achbotDeliveryRetainedEvidenceLocked(mysqli $db,array $d): ?array {
    $proof=achbotDeliveryRetainedDecode($d);
    if (!$proof) return null;
    $journal=achbotDeliveryRetentionHistoryLocked($db,$d);
    return $journal!==null && hash_equals($proof['journal'],$journal)?$proof['binding']:null;
}

/** Historical report reader has no executable packet interface. Current
 * delivery still requires the full original packet and current owner. */
function achbotServiceDeliveryHistoricalEvidenceLocked(mysqli $db,array $op,array $quote,array $d,int $ordinal,bool $verifyDelivery): array {
    if (achbotDeliveryRetainedMarker($d)) {
        $binding=achbotDeliveryRetainedEvidenceLocked($db,$d);
        if ($binding===null) throw new RuntimeException('service_delivery_retained_evidence_conflict');
        achbotServiceDeliveryOriginalBinding($op,$quote,$d,$ordinal,$binding);
        return ['binding'=>$binding,'acknowledged'=>true];
    }
    $body=achbotServiceDeliveryOriginalBody($op,$quote,$d,$ordinal);
    return ['binding'=>$body['binding'],'acknowledged'=>$verifyDelivery &&
        achbotServiceDeliveryAcknowledgedLocked($db,$d,$body)];
}

function achbotDeliveryRetentionNext(mysqli $db,int $cutoff,int $ceiling,int $after): ?array {
    if ($cutoff<=0) return null;
    return achbotProviderRow($db,"SELECT id,service_operation_id,user_id,effect_id FROM payment_delivery_intents
        WHERE id>? AND id<=? AND service_operation_id IS NOT NULL AND state='acknowledged'
        AND updated_at<=FROM_UNIXTIME(?) AND acknowledged_at<=FROM_UNIXTIME(?)
        AND sealed_payload NOT LIKE 'achdr1:%' ORDER BY id LIMIT 1",
        'iiii',[$after,$ceiling,$cutoff,$cutoff]);
}
/** The original dispatch lease, then service execution lease; acquisition
 * is outside SQL transactions, nonblocking, and never calls a provider. */
function achbotDeliveryRetentionLeases(mysqli $db,array $target): array {
    require_once __DIR__.'/../Services/Execution.php';
    $locks=[];$complete=false;
    try {
        foreach ([achbotServiceDeliveryLeaseName($db,(int)$target['id']),
            achbotServiceExecutionLock($db,(int)$target['service_operation_id'])] as $name) {
            $r=achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS acquired','s',[$name]);
            if ($r['acquired']===null) throw new RuntimeException('delivery_retention_lease_unknown');
            if ((int)$r['acquired']!==1) return [];
            $locks[]=$name;
        }
        $complete=true;
        return $locks;
    } finally {if (!$complete) achbotDeliveryRetentionRelease($db,$locks);}
}
function achbotDeliveryRetentionRelease(mysqli $db,array $locks): void {
    $failure=null;
    foreach (array_reverse($locks) as $name) {
        try {
            $r=achbotProviderRow($db,'SELECT RELEASE_LOCK(?) AS released','s',[$name]);
            if ((int)($r['released']??0)!==1) throw new RuntimeException('delivery_retention_lease_release');
        } catch (Throwable $e) {$failure??=$e;}
    }
    if ($failure!==null) throw $failure;
}
/** Paid service delivery: original quote/funding and complete historical
 * ACK, independent of a later legitimate change to the live account. */
function achbotDeliveryRetentionFactLocked(mysqli $db,array $target,int $cutoff,bool $preview): array {
    $skip=['eligible'=>false,'payload_bytes'=>0,'reason'=>null];
    $blocked=$skip;$blocked['reason']='delivery_evidence_unconfirmed';
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS n')['n']!==1)
        throw new LogicException('delivery_retention_transaction');
    foreach ([achbotServiceDeliveryLeaseName($db,(int)$target['id']),
        achbotServiceExecutionLock($db,(int)$target['service_operation_id'])] as $name)
        if ((int)(achbotProviderRow($db,'SELECT IS_USED_LOCK(?)=CONNECTION_ID() AS owned','s',[$name])['owned']??0)!==1)
            throw new LogicException('delivery_retention_lease_missing');
    try {
        [$op,$quote,$owner]=achbotServiceReadLocked($db,(int)$target['user_id'],(int)$target['service_operation_id']);
        if ($op['stage']!=='completed' || $op['claim_token']!==null || $op['claim_until']!==null ||
            $op['next_attempt_at']!==null ||
            !achbotProviderRow($db,'SELECT id FROM service_operations WHERE id=? AND updated_at<=FROM_UNIXTIME(?)
                AND (resolved_at IS NULL OR resolved_at<=FROM_UNIXTIME(?))','iii',[(int)$op['id'],$cutoff,$cutoff])) return $skip;
        if ($op['resolution_kind']!==null) {
            require_once __DIR__.'/ServiceReports.php';
            $resolution=achbotServiceResolutionEvidenceLocked($db,$op,$quote);
            if ($resolution['retained']<=0) return $skip;
        } else {
            achbotServiceVerifyFundingLocked($db,$op,$owner);
            achbotDiscountVerifyStateLocked($db,$op,$quote,'consumed');
        }
        $d=achbotProviderRow($db,'SELECT * FROM payment_delivery_intents WHERE id=? AND updated_at<=FROM_UNIXTIME(?)
            AND acknowledged_at<=FROM_UNIXTIME(?) FOR UPDATE','iii',[(int)$target['id'],$cutoff,$cutoff]);
        if (!$d || $d['state']!=='acknowledged' || achbotDeliveryRetainedMarker($d)) return $skip;
        if (!achbotDeliveryRetentionTerminal($d)) return $blocked;
        foreach ($target as $field=>$value) if ($d[$field]!==$value) return $blocked;
        $body=achbotServiceDeliveryOriginalBody($op,$quote,$d,(int)$d['ordinal']);
        // Validate the immutable original edit audit. BUY proof already
        // binds the exact original effect and account in the authenticated
        // packet; never require today's credentials or entitlement here.
        if ($op['kind']!=='BUY') {
            $m=achbotProviderRow($db,'SELECT * FROM service_mutations WHERE service_operation_id=? FOR UPDATE','i',[(int)$op['id']]);
            if (!$m || achbotServiceEditDeliveryBindingLocked($db,$op,$quote,$m)!==$body['binding']) return $blocked;
        }
        if (!achbotServiceDeliveryAcknowledgedLocked($db,$d,$body)) return $blocked;
        $history=achbotDeliveryRetentionHistoryLocked($db,$d,$cutoff);
        if ($history===null) return $blocked;
        $proof='achdr1:'.achbotPaymentEvidenceProtect(achbotDeliveryRetentionPurpose($d),
            ['binding'=>$body['binding'],'parent'=>achbotDeliveryRetentionParent($d),'journal'=>$history]);
        $bytes=strlen($d['sealed_payload'])-strlen($proof);
        if ($bytes<=0) return $skip;
        if (!$preview) {
            $q=achbotProviderStatement($db,'UPDATE payment_delivery_intents SET sealed_payload=?,updated_at=updated_at WHERE id=?',
                'si',[$proof,(int)$d['id']]);
            $n=$q->affected_rows;$q->close();
            if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('delivery_retention_write');
        }
        return ['eligible'=>true,'payload_bytes'=>$bytes,'reason'=>null];
    } catch (DomainException|JsonException $e) {return $blocked;}
    catch (RuntimeException $e) {
        if (in_array($e->getMessage(),['service_operation_owner','service_quote_integrity','service_quote_inconsistent',
            'wallet_owner_not_unique','service_debit_finality_conflict','service_zero_debit_conflict',
            'service_delivery_original_line_conflict','service_delivery_original_binding_conflict',
            'service_delivery_original_account_conflict','service_delivery_ack_projection_conflict',
            'service_delivery_edit_result_invalid','service_delivery_edit_evidence_conflict','service_delivery_edit_audit_invalid',
            'discount_original_rule_missing','discount_original_state_conflict',
            'service_resolution_evidence_invalid','service_resolution_refund_evidence','service_resolution_unexpected_credit',
            'service_delivery_ack_part_conflict','delivery_parts_manifest_invalid','delivery_parts_count_conflict',
            'delivery_part_identity_conflict','delivery_part_attempt_history_conflict','delivery_part_projection_conflict'],true))
            return $blocked;
        throw $e;
    }
}
