<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/FollowupAttempts.php';

/** A compact proof is not an original message packet. Keep its original
 * payload_sha256, source fingerprint, routing and attempt journal exactly.
 * Only source-owned terminal readers may accept this representation. */
function achbotFollowupRetentionMarker(array $r): bool {
    return str_starts_with((string)$r['sealed_payload'],'achfr1:') ||
        str_starts_with((string)$r['sealed_payload'],'achfo1:') ||
        str_starts_with((string)$r['sealed_payload'],'achfs1:');
}
/** Extra service report families are not summary revisions. Pages retain
 * one immutable original body; reproducible notices require exact equality
 * to the source-owned original financial/service projection. */
function achbotServiceReportPageScope(array $r): bool {
    return $r['pay_row_id']===null && $r['wallet_entry_id']===null && $r['operational_ref']===null &&
        (int)$r['service_operation_id']>0 && $r['kind']==='send' && $r['message_id']===null &&
        in_array($r['role'],['service_admin','report_actor','service_channel'],true) &&
        preg_match('/\A(service_completed|service_resolution)_p[1-9][0-9]{0,9}\z/D',$r['stage'])===1;
}
function achbotServiceReportDuplicateScope(array $r): bool {
    return achbotServiceReportPageScope($r) ||
        ($r['pay_row_id']===null && $r['wallet_entry_id']===null && $r['operational_ref']===null &&
        (int)$r['service_operation_id']>0 && $r['kind']==='send' && $r['message_id']===null &&
        $r['stage']==='auto_renewal_report' && in_array($r['role'],['service_admin','service_channel'],true));
}
function achbotServiceReportExtraScope(array $r): bool {
    if ($r['pay_row_id']!==null || $r['wallet_entry_id']!==null || $r['operational_ref']!==null ||
        (int)$r['service_operation_id']<=0 || $r['kind']!=='send' || $r['message_id']!==null) return false;
    return achbotServiceReportDuplicateScope($r) ||
        (in_array($r['stage'],['auto_renewal_low_wallet','service_resolution','service_reward_pending'],true) && $r['role']==='service_customer');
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
        ($r['wallet_entry_id']===null && (int)$r['service_operation_id']>0 && achbotFollowupRevisionRank($r)>0) ||
        achbotServiceReportExtraScope($r);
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
/** Replay only the immutable preceding revision evidence. The rank
 * decreases at each recursive validation (at most four report ranks).
 * Never use the mutating dispatch revision selector for a historical proof. */
function achbotFollowupHistoricalInitialWire(mysqli $db,array $r,array $first,bool $locking): ?array {
    $wire=achbotFollowupDefaultWire($r);$rank=achbotFollowupRevisionRank($r);
    if ($rank===0) return $wire;
    $q=achbotProviderStatement($db,"SELECT * FROM payment_followup_intents
        WHERE service_operation_id=? AND recipient=? AND pay_row_id IS NULL AND kind='send'
        AND role IN ('service_admin','report_actor','service_channel')
        AND stage IN ('service_funded','service_completed','service_delivered','service_resolution')
        ORDER BY id".($locking?' FOR UPDATE':''),'is',[(int)$r['service_operation_id'],$r['recipient']]);
    $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();$prior=[];
    foreach ($rows as $older) {
        $n=achbotFollowupRevisionRank($older);
        if ($n>=$rank) continue;
        if (isset($prior[$n]) || $older['created_at']>$first['started_at']) return null;
        $prior[$n]=$older;
    }
    ksort($prior);
    foreach ($prior as $older) {
        $count=(int)$older['attempt_count'];
        if (achbotFollowupRetentionMarker($older)) {
            if (!achbotFollowupRetainedValidLocked($db,$older,$locking)) return null;
        } elseif (!achbotFollowupDecodePacket($db,null,$older,$older['pay_fingerprint'])) return null;
        // A skipped never-attempted revision supplies no wire. All other
        // predecessors must have a positively closed original journal.
        if ($count===0 && $older['state']==='skipped') {
            if ($older['dispatch_token']!==null || $older['dispatched_at']!==null ||
                achbotProviderRow($db,'SELECT id FROM payment_followup_attempts WHERE intent_id=? LIMIT 1','i',[(int)$older['id']])) return null;
            continue;
        }
        // An earlier ambiguous attempt never licenses dropping its own
        // body. A later exact ACK may nevertheless establish a wire target
        // for a different revision while that original body stays intact.
        if (achbotFollowupRetentionHistoryLocked($db,$older,null,false,$locking,
                !achbotFollowupRetentionMarker($older))===null) return null;
        $last=$count===0?null:achbotProviderRow($db,'SELECT * FROM payment_followup_attempts WHERE intent_id=? AND attempt_no=?'.($locking?' FOR UPDATE':''),'ii',[(int)$older['id'],$count]);
        if ($last!==null && ($last['finished_at']>$first['started_at'] ||
            !achbotFollowupHistoricalExplicitWait($last,$first))) return null;
        $wire=achbotFollowupRevisionPredecessorWire($wire,$last);
        if ($wire===null) return null;
    }
    return $wire;
}
/** The persisted explicit Telegram wait is a lower bound, not a
 * reconstruction of today's configurable backoff. Compare exact original
 * precision without converting through the current session time zone. */
function achbotFollowupHistoricalExplicitWait(array $last,array $next): bool {
    if ((int)$last['telegram_error_code']!==429 || $last['retry_after_seconds']===null) return true;
    $end=new DateTimeImmutable($last['finished_at'],new DateTimeZone('UTC'));
    $start=new DateTimeImmutable($next['started_at'],new DateTimeZone('UTC'));
    return $start >= $end->modify('+'.(int)$last['retry_after_seconds'].' seconds');
}
function achbotFollowupHistoricalAttemptValid(array $a,?array $last,array $wire): bool {
    if (!preg_match('/^[a-f0-9]{32}$/D',(string)$a['dispatch_token']) ||
        achbotFollowupRecordedWire($a)!==$wire) return false;
    $code=$a['telegram_error_code']===null?null:(int)$a['telegram_error_code'];
    $reason=$a['failure_reason'];$retry=$a['retry_after_seconds']===null?null:(int)$a['retry_after_seconds'];
    if ($a['result']==='acknowledged') {
        // The real transport also proves exact edit no-ops with code 400.
        if (($code!==null && !($code===400 && $wire['action']!=='send')) ||
            $retry!==null || $reason!==null) return false;
    } elseif ($a['result']==='unknown') {
        if ($code!==null || $retry!==null ||
            !in_array($reason,['transport_unknown','followup_message_identity_unproven'],true)) return false;
    } else {
        if ($reason==='transport_not_sent') {
            if ($code!==null || $retry!==null) return false;
        } elseif (!in_array($code,[400,401,403,404,409,429],true) ||
            !in_array($reason,['followup_telegram_rejected','followup_edit_target_missing','followup_edit_target_uneditable'],true) ||
            (achbotFollowupEditUnavailable($reason) && ($code!==400 || $wire['action']==='send')) ||
            ($retry!==null && ($code!==429 || $retry<=0 || $retry>2147483647))) return false;
    }
    if ($last!==null && ($last['finished_at']>$a['started_at'] ||
        ($last['wire_action']==='edit_keys' && achbotFollowupEditUnavailable($last['failure_reason'])) ||
        !achbotFollowupHistoricalExplicitWait($last,$a))) return false;
    $expected=$last===null?'pending':
        (achbotFollowupRetryDelay($last,['result'=>$last['result'],
            'code'=>$last['telegram_error_code']===null?null:(int)$last['telegram_error_code'],
            'retry_after'=>$last['retry_after_seconds']===null?null:(int)$last['retry_after_seconds'],
            'reason'=>$last['failure_reason']])===null?$last['result']:'pending');
    return $a['claim_state']===$expected &&
        ($expected==='pending'?(int)$a['actor_userid']===0:(int)$a['actor_userid']>0);
}

/** One indexed, locked traversal of the original attempt journal. Bind
 * every attempt (including rejected predecessor metadata) without copying
 * any rows into the retention proof. UNKNOWN is never compactable. */
function achbotFollowupRetentionHistoryLocked(mysqli $db,array $r,?int $cutoff=null,bool $operational=false,bool $locking=true,bool $predecessorOnly=false): ?string {
    $s=achbotProviderStatement($db,'SELECT a.*,finished_at>FROM_UNIXTIME(?) AS too_new
        FROM payment_followup_attempts a WHERE intent_id=? ORDER BY attempt_no'.($locking?' FOR UPDATE':''),
        'ii',[$cutoff,(int)$r['id']]);
    $count=(int)$r['attempt_count'];$seen=0;$last=null;
    $hash=hash_init('sha256');
    try {
        foreach ($s->get_result() as $a) {
            if ((int)$a['attempt_no']!==++$seen || $seen>$count ||
                $a['finished_at']===null || $a['finished_at']<$a['started_at'] || (int)$a['too_new']!==0 ||
                !in_array($a['result'],$predecessorOnly?['acknowledged','rejected','unknown']:['acknowledged','rejected'],true) ||
                ($seen<$count && !in_array($a['result'],$predecessorOnly?['rejected','unknown']:['rejected'],true)) ||
                ($a['result']!=='acknowledged' && ($a['ack_chat_id']!==null || $a['ack_message_id']!==null)))
                return null;
            $wire=$last===null?achbotFollowupHistoricalInitialWire($db,$r,$a,$locking):achbotFollowupRetryWire($last);
            if ($wire===null || $a['started_at']<$r['created_at'] ||
                !achbotFollowupHistoricalAttemptValid($a,$last,$wire)) return null;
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
    if ($r['created_at']>$r['updated_at'] ||
        ($last!==null && ($r['dispatched_at']<$r['created_at'] ||
            $r['dispatched_at']>substr($last['started_at'],0,19) ||
            substr($last['finished_at'],0,19)>$r['updated_at'])) ||
        ($r['state']==='acknowledged' && ($r['acknowledged_at']<$r['dispatched_at'] ||
            substr($last['finished_at'],0,19)>$r['acknowledged_at'] ||
            $r['acknowledged_at']>$r['updated_at']))) return null;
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
function achbotFollowupRetainedValidLocked(mysqli $db,array $r,bool $locking=true): bool {
    if (str_starts_with((string)$r['sealed_payload'],'achfs1:')) {
        require_once __DIR__.'/OperationalRetention.php';
        return achbotFollowupDuplicateRetainedEvidence($db,$r,true,$locking)!==null;
    }
    if (str_starts_with((string)$r['sealed_payload'],'achfo1:')) {
        require_once __DIR__.'/OperationalRetention.php';
        return achbotOperationalRetainedEvidence($db,$r,$locking)!==null;
    }
    if (!preg_match('/^achfr1:[a-f0-9]{64}$/D',(string)$r['sealed_payload'])) return false;
    $history=achbotFollowupRetentionHistoryLocked($db,$r,null,false,$locking);
    return $history!==null && hash_equals($r['sealed_payload'],achbotFollowupRetentionProof($r,$history));
}

/** The original outbox owns the per-destination session lease. Acquire
 * it before a SQL transaction, in the same order as normal dispatch. */
function achbotFollowupRetentionNext(mysqli $db,int $cutoff,int $ceiling,int $after,bool $paidCredit=false,bool $extras=false): ?array {
    if ($cutoff<=0) return null;
    $family=$extras?
        "pay_row_id IS NULL AND wallet_entry_id IS NULL AND service_operation_id IS NOT NULL
            AND state='acknowledged' AND kind='send' AND message_id IS NULL AND
            ((role IN ('service_admin','report_actor','service_channel') AND stage REGEXP '^(service_completed|service_resolution)_p[1-9][0-9]{0,9}$')
             OR (role IN ('service_admin','service_channel') AND stage='auto_renewal_report')
             OR (role='service_customer' AND stage IN ('auto_renewal_low_wallet','service_resolution','service_reward_pending')))":
        ($paidCredit?
        "pay_row_id IS NOT NULL AND wallet_entry_id IS NULL AND service_operation_id IS NULL
            AND stage='wallet_credit' AND state='acknowledged' AND
            ((kind='send' AND message_id IS NULL AND role IN ('customer','service_admin','report_actor','service_channel'))
             OR (kind='edit' AND message_id>0 AND role IN ('receipt_primary','receipt_mirror')))":
        "pay_row_id IS NULL AND
            ((wallet_entry_id IS NOT NULL AND service_operation_id IS NULL AND stage='wallet_movement' AND kind='send')
             OR (wallet_entry_id IS NULL AND service_operation_id IS NOT NULL AND kind='send'
                 AND role IN ('service_admin','report_actor','service_channel')
                 AND stage IN ('service_funded','service_completed','service_delivered','service_resolution')))");
    return achbotProviderRow($db,"SELECT id,service_operation_id,wallet_entry_id,pay_row_id,operational_ref,stage,
        kind,role,recipient,message_id FROM payment_followup_intents
        WHERE id>? AND id<=? AND state IN ('acknowledged','superseded') AND updated_at<=FROM_UNIXTIME(?)
          AND operational_ref IS NULL AND ($family)
          AND sealed_payload NOT LIKE 'achfr1:%' AND sealed_payload NOT LIKE 'achfs1:%' ORDER BY id LIMIT 1",'iii',[$after,$ceiling,$cutoff]);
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
                    $original=achbotFollowupDecodePacket($db,$pay,$r,$r['pay_fingerprint']);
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
            $packet=achbotServiceReportValidateLocked($db,$op,$quote,$r);
            if (!$packet) return $blocked;
            if (achbotServiceReportPageScope($r)) {
                require_once __DIR__.'/OperationalRetention.php';
                return achbotFollowupDuplicateBodyLocked($db,$r,$history,$packet,null,$preview,
                    static fn(array $source): ?array=>achbotServiceReportValidateLocked($db,$op,$quote,$source));
            }
            if (achbotServiceReportExtraScope($r)) {
                $canonical=match($r['stage']) {
                    'auto_renewal_report'=>achbotServiceAutoRenewReportContent($db,$op,$quote),
                    'auto_renewal_low_wallet'=>achbotServiceAutoRenewLowWalletContent($db,$op,$quote),
                    'service_resolution'=>achbotServiceResolutionCustomerContent($op,achbotServiceResolutionEvidenceLocked($db,$op,$quote)),
                    'service_reward_pending'=>achbotServiceRewardPendingSourceLocked($db,$op,$quote)['content']??null
                };
                // A distinct original copy is not reconstructible evidence.
                if ($packet!==$canonical) {
                    if (!achbotServiceReportDuplicateScope($r)) return $skip;
                    require_once __DIR__.'/OperationalRetention.php';
                    return achbotFollowupDuplicateBodyLocked($db,$r,$history,$packet,null,$preview,
                        static fn(array $source): ?array=>achbotServiceReportValidateLocked($db,$op,$quote,$source));
                }
            }
            if ($r['state']==='superseded') {
                $rows=achbotFollowupRevisionRowsLocked($db,$r);
                if (!array_filter(array_keys($rows),static fn(int $rank):bool=>$rank>achbotFollowupRevisionRank($r)))
                    return $blocked;
            }
        }
        // A root remains original content evidence independent of its own
        // delivery state. Compact a dependent only after proving finality.
        if (achbotProviderRow($db,'SELECT id FROM payment_followup_intents WHERE body_source_intent_id=? LIMIT 1 FOR UPDATE',
            'i',[(int)$r['id']])) return $skip;
        $proof=achbotFollowupRetentionProof($r,$history);
        $bytes=strlen($r['sealed_payload'])-strlen($proof);
        if ($bytes<=0) return $skip;
        if (!$preview) {
            $s=achbotProviderStatement($db,'UPDATE payment_followup_intents SET sealed_payload=?,body_source_intent_id=NULL,updated_at=updated_at WHERE id=?',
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
            'service_quote_inconsistent','service_auto_notice_evidence','service_auto_notice_debit_conflict',
            'service_auto_notice_unexpected_debit','service_auto_report_mutation_missing','wallet_owner_not_unique','followup_revision_identity_invalid',
            'payment_credit_report_evidence_conflict','payment_credit_report_transaction_conflict',
            'payment_credit_invoice_identity','payment_credit_method_unsupported','payment_credit_manual_identity',
            'payment_credit_hosted_reference','payment_credit_hosted_quote'],true)) return $blocked;
        throw $e;
    }
}
