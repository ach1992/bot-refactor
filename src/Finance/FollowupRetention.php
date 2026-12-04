<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/FollowupAttempts.php';

/** A compact proof is not an original encrypted packet. Keep its original
 * payload_sha256, source fingerprint, routing and attempt journal exactly.
 * Only source-owned terminal readers may accept this representation. */
function achbotFollowupRetentionMarker(array $r): bool {
    return str_starts_with((string)$r['sealed_payload'],'achfr1:') ||
        str_starts_with((string)$r['sealed_payload'],'achfo1:');
}
function achbotFollowupRetentionScope(array $r): bool {
    if ($r['operational_ref']!==null) return false;
    // A paid-credit notice is a projection of canonical financial facts,
    // not the original invoice, receipt, rejection or provider proof.
    if ($r['pay_row_id']!==null)
        return (int)$r['pay_row_id']>0 && $r['wallet_entry_id']===null &&
            $r['service_operation_id']===null && $r['stage']==='wallet_credit' &&
            (($r['kind']==='send' && $r['message_id']===null &&
                in_array($r['role'],['customer','service_admin','report_actor','service_channel'],true)) ||
             ($r['kind']==='edit' && (int)$r['message_id']>0 &&
                in_array($r['role'],['receipt_primary','receipt_mirror'],true)));
    return ((int)$r['wallet_entry_id']>0 && $r['service_operation_id']===null &&
            $r['stage']==='wallet_movement' && $r['kind']==='send') ||
        ($r['wallet_entry_id']===null && (int)$r['service_operation_id']>0 && achbotFollowupRevisionRank($r)>0);
}
/** Validate the terminal projection against its original last attempt. */
function achbotFollowupRetentionLast(array $r,?array $last,bool $operational=false): bool {
    if (!($operational?achbotOperationalRetentionScope($r):achbotFollowupRetentionScope($r)) || $r['dispatch_token']!==null ||
        $r['next_attempt_at']!==null || !preg_match('/^[a-f0-9]{64}$/D',(string)$r['payload_sha256']) ||
        !preg_match('/^[a-f0-9]{64}$/D',(string)$r['pay_fingerprint']) ||
        !hash_equals((string)$r['intent_key'],achbotFollowupIntentKey($r['stage'],$r['role'],$r['kind'],
            $r['recipient'],$r['message_id']===null?null:(int)$r['message_id']))) return false;
    $count=(int)$r['attempt_count'];
    if ($r['state']==='acknowledged') {
        if ($count<=0 || $r['acknowledged_at']===null || $r['last_result']!=='acknowledged') return false;
    } elseif ($r['state']==='superseded') {
        if (achbotFollowupRevisionRank($r)===0 || $r['acknowledged_at']!==null || $r['last_result']!=='superseded') return false;
    } else return false;
    if ($count===0) return $last===null && $r['dispatched_at']===null;
    if (!$last || $last['finished_at']===null || $last['finished_at']<$last['started_at'] ||
        $r['dispatched_at']===null || !preg_match('/^[a-f0-9]{32}$/D',$last['dispatch_token'])) return false;
    if ($r['state']==='superseded')
        return $last['result']==='rejected' && $last['ack_chat_id']===null && $last['ack_message_id']===null;
    if ($last['result']!=='acknowledged' || (int)$last['ack_chat_id']===0 || (int)$last['ack_message_id']<=0 ||
        (!str_starts_with($last['wire_recipient'],'@') && (string)$last['ack_chat_id']!==$last['wire_recipient']) ||
        ($last['wire_action']!=='send' && (int)$last['wire_message_id']!==(int)$last['ack_message_id']) ||
        !in_array($last['wire_action'],['send','edit_keys','edit_text'],true) ||
        (achbotFollowupRevisionRank($r)===0 && achbotFollowupRecordedWire($last)!==achbotFollowupDefaultWire($r)))
        return false;
    return true;
}
/** One indexed, locked traversal of the original attempt journal. Bind
 * every attempt (including rejected predecessor metadata) without copying
 * any rows into the retention proof. UNKNOWN is never compactable. */
function achbotFollowupRetentionHistoryLocked(mysqli $db,array $r,?int $cutoff=null,bool $operational=false,bool $locking=true): ?string {
    $s=achbotProviderStatement($db,'SELECT a.*,finished_at>FROM_UNIXTIME(?) AS too_new
        FROM payment_followup_attempts a WHERE intent_id=? ORDER BY attempt_no'.($locking?' FOR UPDATE':''),
        'ii',[$cutoff,(int)$r['id']]);
    $count=(int)$r['attempt_count'];$seen=0;$last=null;
    $hash=hash_init('sha256');
    try {
        foreach ($s->get_result() as $a) {
            if ((int)$a['attempt_no']!==++$seen || $seen>$count ||
                $a['finished_at']===null || $a['finished_at']<$a['started_at'] || (int)$a['too_new']!==0 ||
                !in_array($a['result'],['acknowledged','rejected'],true) ||
                ($seen<$count && $a['result']!=='rejected') ||
                ($a['result']==='rejected' && ($a['ack_chat_id']!==null || $a['ack_message_id']!==null)))
                return null;
            if ($operational) {
                // An operational send has no revision wire or edit fallback.
                // Verify its complete original attempt chain, not just the
                // last ACK and a digest of whatever earlier rows exist.
                if (!preg_match('/^[a-f0-9]{32}$/D',(string)$a['dispatch_token']) ||
                    achbotFollowupRecordedWire($a)!==achbotFollowupDefaultWire($r) ||
                    ($a['result']==='acknowledged' && ($a['telegram_error_code']!==null ||
                        $a['retry_after_seconds']!==null || $a['failure_reason']!==null)) ||
                    ($a['result']==='rejected' && $a['failure_reason']===null) ||
                    $a['started_at']<$r['created_at'] ||
                    ($last!==null && $a['started_at']<$last['finished_at'])) return null;
                $expected=$last===null?'pending':
                    (achbotFollowupRetryDelay($last,['result'=>$last['result'],
                        'code'=>$last['telegram_error_code']===null?null:(int)$last['telegram_error_code'],
                        'retry_after'=>$last['retry_after_seconds']===null?null:(int)$last['retry_after_seconds'],
                        'reason'=>$last['failure_reason']])===null?'rejected':'pending');
                if ($a['claim_state']!==$expected ||
                    ($expected==='pending'?(int)$a['actor_userid']!==0:(int)$a['actor_userid']<=0)) return null;
            }
            $attempt=[];
            foreach (['id','intent_id','attempt_no','dispatch_token','actor_userid','claim_state','wire_action',
                'wire_recipient','wire_message_id','result','telegram_error_code','retry_after_seconds','failure_reason',
                'ack_chat_id','ack_message_id','started_at','finished_at'] as $field)
                $attempt[]=$a[$field]===null?null:(string)$a[$field];
            hash_update($hash,json_encode($attempt,JSON_THROW_ON_ERROR)."\n");
            $last=$a;
        }
    } finally {$s->close();}
    if ($seen!==$count || !achbotFollowupRetentionLast($r,$last,$operational)) return null;
    if ($operational && ($last===null || $r['dispatched_at']>$last['started_at'] ||
        substr($last['finished_at'],0,19)>$r['acknowledged_at'] ||
        $r['acknowledged_at']>$r['updated_at'])) return null;
    return hash_final($hash);
}

/** Bind the attestation to immutable original identity, original digest,
 * terminal projection and the exact ordered attempt journal. */
function achbotFollowupRetentionProof(array $r,string $history): string {
    $fields=['id','pay_row_id','service_operation_id','wallet_entry_id','operational_ref','intent_key','stage',
        'kind','role','recipient','message_id','pay_fingerprint','payload_sha256','state','attempt_count',
        'dispatch_token','dispatched_at','acknowledged_at','last_result','created_at','updated_at','next_attempt_at'];
    $values=[];
    foreach ($fields as $field) $values[]=$r[$field]===null?null:(string)$r[$field];
    return 'achfr1:'.hash_hmac('sha256',json_encode(['AChBot/followup-terminal-retention/v1',$values,$history],
        JSON_THROW_ON_ERROR),achbotPaymentEvidenceKey());
}
function achbotFollowupRetainedValidLocked(mysqli $db,array $r): bool {
    if (str_starts_with((string)$r['sealed_payload'],'achfo1:')) {
        require_once __DIR__.'/OperationalRetention.php';
        return achbotOperationalRetainedEvidence($db,$r)!==null;
    }
    if (!preg_match('/^achfr1:[a-f0-9]{64}$/D',(string)$r['sealed_payload'])) return false;
    $history=achbotFollowupRetentionHistoryLocked($db,$r);
    return $history!==null && hash_equals($r['sealed_payload'],achbotFollowupRetentionProof($r,$history));
}

/** The original outbox owns the per-destination session lease. Acquire
 * it before a SQL transaction, in the same order as normal dispatch. */
function achbotFollowupRetentionNext(mysqli $db,int $cutoff,int $ceiling,int $after,bool $paidCredit=false): ?array {
    if ($cutoff<=0) return null;
    $family=$paidCredit?
        "pay_row_id IS NOT NULL AND wallet_entry_id IS NULL AND service_operation_id IS NULL
            AND stage='wallet_credit' AND state='acknowledged' AND
            ((kind='send' AND message_id IS NULL AND role IN ('customer','service_admin','report_actor','service_channel'))
             OR (kind='edit' AND message_id>0 AND role IN ('receipt_primary','receipt_mirror')))":
        "pay_row_id IS NULL AND
            ((wallet_entry_id IS NOT NULL AND service_operation_id IS NULL AND stage='wallet_movement' AND kind='send')
             OR (wallet_entry_id IS NULL AND service_operation_id IS NOT NULL AND kind='send'
                 AND role IN ('service_admin','report_actor','service_channel')
                 AND stage IN ('service_funded','service_completed','service_delivered','service_resolution')))";
    return achbotProviderRow($db,"SELECT id,service_operation_id,wallet_entry_id,pay_row_id,operational_ref,stage,
        kind,role,recipient,message_id FROM payment_followup_intents
        WHERE id>? AND id<=? AND state IN ('acknowledged','superseded') AND updated_at<=FROM_UNIXTIME(?)
          AND operational_ref IS NULL AND ($family)
          AND sealed_payload NOT LIKE 'achfr1:%' ORDER BY id LIMIT 1",'iii',[$after,$ceiling,$cutoff]);
}
/** Read and lock the same original source as dispatch; no wire, no
 * settlement and no source mutation. Preview runs the very same proof
 * but does not replace the payload. */
function achbotFollowupRetentionFactLocked(mysqli $db,array $target,int $cutoff,bool $preview): array {
    $skip=['eligible'=>false,'payload_bytes'=>0,'reason'=>null];
    $blocked=$skip;$blocked['reason']='followup_evidence_unconfirmed';
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS n')['n']!==1)
        throw new LogicException('followup_retention_requires_transaction');
    $name=achbotFollowupLeaseName($db,$target);
    $owned=achbotProviderRow($db,'SELECT IS_USED_LOCK(?)=CONNECTION_ID() AS n','s',[$name]);
    if ((int)($owned['n']??0)!==1) throw new LogicException('followup_retention_lease_missing');
    $op=null;$quote=null;$wallet=null;$pay=null;
    // Preserve source-owned lock ordering even for already-finalized
    // history; a missing/deleted owner is not proof of finality.
    try {
        if (!achbotFollowupRetentionScope($target)) return $skip;
        if ($target['pay_row_id']!==null) {
            require_once __DIR__.'/ReceiptReports.php';
            // Use the dispatcher's owner -> original pay -> intent order.
            // The existing receipt validator then locks the original attempt,
            // ledger and any required promotion/receipt evidence.
            $loc=achbotProviderRow($db,'SELECT user_id FROM pays WHERE id=?','i',[(int)$target['pay_row_id']]);
            if (!$loc) return $blocked;
            achbotWalletLockOwnerLocked($db,(int)$loc['user_id']);
            $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=? FOR UPDATE','i',[(int)$target['pay_row_id']]);
            if (!$pay || (int)$pay['user_id']!==(int)$loc['user_id']) return $blocked;
            if ($pay['state']!=='paid') return $skip;
        } elseif ($target['wallet_entry_id']!==null) {
            require_once __DIR__.'/WalletReports.php';
            $wallet=achbotWalletReportEntryLocked($db,(int)$target['wallet_entry_id']);
        } else {
            require_once __DIR__.'/../Services/Funding.php';
            require_once __DIR__.'/ServiceReports.php';
            $loc=achbotProviderRow($db,'SELECT userid FROM service_operations WHERE id=?','i',[(int)$target['service_operation_id']]);
            if (!$loc) return $blocked;
            [$op,$quote]=achbotServiceReadLocked($db,(int)$loc['userid'],(int)$target['service_operation_id']);
            if (!in_array($op['stage'],['completed','cancelled'],true) || $op['claim_token']!==null ||
                $op['claim_until']!==null || $op['next_attempt_at']!==null ||
                !achbotProviderRow($db,'SELECT id FROM service_operations WHERE id=? AND UNIX_TIMESTAMP(updated_at)<=?',
                    'ii',[(int)$op['id'],$cutoff])) return $skip;
        }
        $r=achbotProviderRow($db,'SELECT * FROM payment_followup_intents WHERE id=? AND UNIX_TIMESTAMP(updated_at)<=? FOR UPDATE',
            'ii',[(int)$target['id'],$cutoff]);
        if (!$r || !achbotFollowupRetentionScope($r) || achbotFollowupRetentionMarker($r)) return $skip;
        foreach ($target as $field=>$value) if ($r[$field]!==$value) return $blocked;
        $history=achbotFollowupRetentionHistoryLocked($db,$r,$cutoff);
        if ($history===null) return $blocked;
        if ($r['acknowledged_at']!==null && !achbotProviderRow($db,
            'SELECT id FROM payment_followup_intents WHERE id=? AND UNIX_TIMESTAMP(acknowledged_at)<=?',
            'ii',[(int)$r['id'],$cutoff])) return $skip;
        // Check original authenticated bytes, then the actual canonical
        // financial/report binding rather than inventing an old packet.
        if ($pay!==null) {
            $packet=achbotReceiptReportValidateLocked($db,$pay,$r);
            if (!$packet) return $blocked;
            // A promotion can remain held or be recovered after the original
            // notice was staged. The immutable pending body is not necessarily
            // the final verified projection. Never compact that unique evidence.
            if ($r['role']==='customer' && $pay['type']==='INCREASE_WALLET') {
                $bonus=achbotWalletTopupResultLocked($db,$pay);
                if ($bonus!==null) {
                    if ($bonus['state']==='held') return $skip;
                    $original=achbotFollowupDecodePacket($pay,$r,$r['pay_fingerprint']);
                    if (!$original) return $blocked;
                    if ($original!==$packet) return $skip;
                }
            }
            // Operator credit reports can retain a finer original disposition
            // (service_superseded vs another request_invalidated case) than the
            // current canonical funding result. Preserve those original bodies.
            if ($r['kind']==='send' && $r['role']!=='customer') {
                $a=achbotProviderRow($db,'SELECT wallet_funding_result FROM payment_attempts WHERE pay_row_id=? FOR UPDATE',
                    'i',[(int)$pay['id']]);
                if (!$a) return $blocked;
                if ($a['wallet_funding_result']==='request_invalidated') return $skip;
            }
        } elseif ($wallet!==null) {
            if (!achbotWalletReportValidateLocked($db,$wallet,$r)) return $blocked;
        } else {
            if (!achbotServiceReportValidateLocked($db,$op,$quote,$r)) return $blocked;
            if ($r['state']==='superseded') {
                $rows=achbotFollowupRevisionRowsLocked($db,$r);
                if (!array_filter(array_keys($rows),static fn(int $rank):bool=>$rank>achbotFollowupRevisionRank($r)))
                    return $blocked;
            }
        }
        $proof=achbotFollowupRetentionProof($r,$history);
        $bytes=strlen($r['sealed_payload'])-strlen($proof);
        if ($bytes<=0) return $skip;
        if (!$preview) {
            $s=achbotProviderStatement($db,'UPDATE payment_followup_intents SET sealed_payload=?,updated_at=updated_at WHERE id=?',
                'si',[$proof,(int)$r['id']]);
            $n=$s->affected_rows;$s->close();
            if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('followup_retention_write');
        }
        return ['eligible'=>true,'payload_bytes'=>$bytes,'reason'=>null];
    } catch (AchbotFollowupRecipientIneligible|DomainException|JsonException $e) {return $blocked;}
    catch (RuntimeException $e) {
        // These are actual deterministic identity failures, not an unknown
        // SQL/storage exception. Preserve the target, continue other work.
        if (in_array($e->getMessage(),['wallet_report_entry_invalid','wallet_report_source_invalid',
            'wallet_report_transfer_invalid','wallet_report_transfer_pair_invalid','wallet_report_adjustment_invalid',
            'wallet_report_referral_invalid','wallet_report_promotion_invalid','wallet_report_promotion_link',
            'wallet_report_promotion_conflict','service_operation_owner','service_quote_integrity',
            'service_quote_inconsistent','wallet_owner_not_unique','followup_revision_identity_invalid',
            'payment_credit_report_evidence_conflict','payment_credit_report_transaction_conflict',
            'payment_credit_invoice_identity','payment_credit_method_unsupported','payment_credit_manual_identity',
            'payment_credit_hosted_reference','payment_credit_hosted_quote'],true)) return $blocked;
        throw $e;
    }
}
