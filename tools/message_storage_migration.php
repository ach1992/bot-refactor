<?php
declare(strict_types=1);
/** Offline, source-owned representation migration. No remote effects. */
if (PHP_SAPI!=='cli') {http_response_code(404);exit;}
require_once __DIR__.'/../src/Finance/OperationalRetention.php';
require_once __DIR__.'/../src/Finance/DeliveryRetention.php';
require_once __DIR__.'/../src/Finance/ServiceConversionFacts.php';

/** Update only the encoding and direct reference, never a business fact,
 * original digest, attempt journal, state, or retention timestamp. */
function achbotMessageMigrationRecord(mysqli $db,string $table,array $r,string $payload,?int $source,
    string $disposition,bool $apply,HashContext $digest,array &$stats): array {
    $oldSource=$table==='payment_followup_intents' && $r['body_source_intent_id']!==null?
        (int)$r['body_source_intent_id']:null;
    $original=$r;$original['sealed_payload']=hash('sha256',$r['sealed_payload']);
    hash_update($digest,json_encode([$table,$original,hash('sha256',$payload),$source,$disposition],
        JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES)."\n");
    $stats[$table]['rows']++;
    $stats[$table]['before_bytes']+=strlen($r['sealed_payload']);
    $stats[$table]['after_bytes']+=strlen($payload);
    $stats[$table]['dispositions'][$disposition]=($stats[$table]['dispositions'][$disposition]??0)+1;
    $candidate=$r;$candidate['sealed_payload']=$payload;
    if ($table==='payment_followup_intents') $candidate['body_source_intent_id']=$source;
    if ($apply && ($payload!==$r['sealed_payload'] || $source!==$oldSource)) {
        // Both the preview fingerprint and the original row lock protect
        // this write. A private instance must have its writers quiesced.
        $s=$table==='payment_followup_intents'?
            achbotProviderStatement($db,'UPDATE payment_followup_intents SET sealed_payload=?,body_source_intent_id=?,
                updated_at=updated_at WHERE id=? AND payload_sha256=? AND BINARY sealed_payload=BINARY ?
                AND body_source_intent_id <=> ?','siissi',
                [$payload,$source,(int)$r['id'],$r['payload_sha256'],$r['sealed_payload'],$oldSource]):
            achbotProviderStatement($db,'UPDATE payment_delivery_intents SET sealed_payload=?,updated_at=updated_at
                WHERE id=? AND payload_sha256=? AND BINARY sealed_payload=BINARY ?',
                'siss',[$payload,(int)$r['id'],$r['payload_sha256'],$r['sealed_payload']]);
        $n=$s->affected_rows;$s->close();
        if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('message_migration_write_conflict');
        $readback=achbotProviderRow($db,'SELECT * FROM '.$table.' WHERE id=?','i',[(int)$r['id']]);
        if ($readback!==$candidate) throw new RuntimeException('message_migration_readback_conflict');
    }
    return $candidate;
}

function achbotMessageMigrationFollowups(mysqli $db,bool $apply,HashContext $digest,array &$stats): void {
    // All versions and states remain in the preview identity. Process exact
    // source groups so the in-memory dictionary never spans unrelated facts.
    $groups=achbotProviderStatement($db,'SELECT DISTINCT pay_row_id,service_operation_id,wallet_entry_id,
        operational_ref,stage,pay_fingerprint FROM payment_followup_intents
        ORDER BY pay_row_id,service_operation_id,wallet_entry_id,operational_ref,stage,pay_fingerprint');
    try {
        foreach ($groups->get_result() as $g) {
            $payId=isset($g['pay_row_id'])?(int)$g['pay_row_id']:null;
            $serviceId=isset($g['service_operation_id'])?(int)$g['service_operation_id']:null;
            $walletId=isset($g['wallet_entry_id'])?(int)$g['wallet_entry_id']:null;
            $ref=$g['operational_ref'];$stage=$g['stage'];$fingerprint=$g['pay_fingerprint'];
            $pay=$payId===null?null:['id'=>$payId];
            $roots=[];
            $q=achbotProviderStatement($db,'SELECT * FROM payment_followup_intents WHERE pay_row_id <=> ?
                AND service_operation_id <=> ? AND wallet_entry_id <=> ? AND operational_ref <=> ?
                AND stage=? AND pay_fingerprint=? ORDER BY id'.($apply?' FOR UPDATE':''),
                'iiisss',[$payId,$serviceId,$walletId,$ref,$stage,$fingerprint]);
            try {
                foreach ($q->get_result() as $r) {
                    $saved=$r['sealed_payload'];$id=(int)$r['id'];
                    $source=$r['body_source_intent_id']===null?null:(int)$r['body_source_intent_id'];
                    if (achbotFollowupRetentionMarker($r)) {
                        if (!achbotFollowupRetainedValidLocked($db,$r,$apply))
                            throw new RuntimeException('message_migration_followup_terminal_invalid');
                        achbotMessageMigrationRecord($db,'payment_followup_intents',$r,$saved,$source,
                            'existing_terminal_proof',$apply,$digest,$stats);
                        continue;
                    }
                    $event=null;$packet=achbotFollowupDecodePacket($db,$pay,$r,$fingerprint,$event);
                    if ($packet===null) throw new RuntimeException('message_migration_followup_original_invalid');
                    $shared=['content'=>$packet];
                    if ($event!==null) $shared['operational_event']=$event;
                    $protected=achbotFollowupContentConfidential($stage,$r['role'],$packet);
                    $signature=achbotFollowupSharedSignature($payId,$serviceId,$walletId,$ref,$stage,
                        $fingerprint,$protected,$shared);
                    $context=achbotFollowupAuthenticatedContext($payId,$serviceId,$walletId,$ref,$stage,$r['role'],
                        $r['kind'],$r['recipient'],$r['message_id']===null?null:(int)$r['message_id'],$fingerprint);
                    $legacy=str_starts_with($saved,'achpe1:');
                    $disposition='already_current';
                    $payload=$saved;
                    if ($legacy) {
                        // Do not lose an unclassified old field. The known
                        // v1-v6 writers have this exact authenticated shape.
                        $purpose=achbotFollowupLegacyPurpose($payId,$serviceId,$walletId,$ref,$stage,$r['intent_key']);
                        $original=achbotPaymentEvidenceUnprotect($purpose,$saved);
                        $expected=achbotFollowupLegacyBody($payId,$serviceId,$walletId,$event,$stage,$r['role'],
                            $r['kind'],$r['recipient'],$r['message_id']===null?null:(int)$r['message_id'],
                            $fingerprint,$packet);
                        if ($original!==$expected) throw new RuntimeException('message_migration_followup_legacy_shape');
                        $disposition=$protected?'confidential_original':'migrated_plain';
                        if (!$protected) $payload=achbotPaymentEvidenceMigratePlain($context,$r['payload_sha256'],$shared);
                        $root=$roots[$signature]??null;
                        // Existing compact or live dependants must keep their
                        // direct root. Never manufacture a chain or a new ACK.
                        if ($root!==null && $r['kind']==='send' && $source===null &&
                            !achbotProviderRow($db,'SELECT id FROM payment_followup_intents WHERE body_source_intent_id=? LIMIT 1',
                                'i',[$id])) {
                            $pointer=achbotPaymentEvidenceMigratePlain($context,$r['payload_sha256'],
                                ['source_id'=>$root['id'],'source_sha256'=>$root['sha256']]);
                            if (strlen($pointer)<strlen($payload)) {
                                $payload=$pointer;$source=$root['id'];$disposition='migrated_reference';
                            }
                        }
                    }
                    $candidate=$r;$candidate['sealed_payload']=$payload;$candidate['body_source_intent_id']=$source;
                    $newEvent=null;
                    if (achbotFollowupDecodePacket($db,$pay,$candidate,$fingerprint,$newEvent)!==$packet ||
                        $newEvent!==$event) throw new RuntimeException('message_migration_followup_equivalence');
                    achbotMessageMigrationRecord($db,'payment_followup_intents',$r,$payload,$source,
                        $disposition,$apply,$digest,$stats);
                    if ($source===null && $r['kind']==='send' && !isset($roots[$signature]))
                        $roots[$signature]=['id'=>$id,'sha256'=>$r['payload_sha256']];
                }
            } finally {$q->close();}
        }
    } finally {$groups->close();}
}

function achbotMessageMigrationDeliveryBinding(mysqli $db,array $d,array $b): bool {
    $expected=['service_id'=>$d['service_operation_id']===null?null:(int)$d['service_operation_id'],
        'effect_id'=>$d['effect_id']===null?null:(int)$d['effect_id'],'ordinal'=>(int)$d['ordinal'],
        'user_id'=>(int)$d['user_id'],'order_id'=>(int)$d['order_id'],'server_id'=>(int)$d['server_id'],
        'native_operation'=>$d['native_operation'],'native_target_key'=>$d['native_target_key']];
    foreach ($expected as $field=>$value)
        if (!array_key_exists($field,$b) || $b[$field]!==$value) return false;
    if (($b['v']??null)!==($expected['service_id']===null?3:2) ||
        !hash_equals($d['source_digest'],hash('sha256',achbotServiceJson($b)))) return false;
    if ($expected['service_id']!==null) {
        $op=achbotProviderRow($db,'SELECT * FROM service_operations WHERE id=?','i',[$expected['service_id']]);
        if (!$op) return false;
        achbotServiceDeliveryOriginalBinding($op,achbotServiceConversionQuote($op),$d,(int)$d['ordinal'],$b);
    }
    return true;
}
/** Classify every field discarded with a legacy rendering packet.
 * Historical text writers before 5d3eaa2f emitted no keys; subsequent
 * writers included keys (nullable). The QR writers use the same six
 * fields for paid BUY and nonpaid delivery. The original packet reader
 * already validates kind, owner and field types; the original wire part
 * comparison below preserves text, caption splitting, keyboard, mode and
 * QR bytes. UID is retained by the binding. bot_url was renderer context,
 * not part of any journaled wire effect. Do not silently drop an unknown
 * authenticated field just because the splitter does not consume it.
 * This is an offline migration guard, not a new runtime admission rule. */
function achbotMessageMigrationLegacyPacketClassified(array $packet,bool $buy): bool {
    $expected=$buy?['bot_url','caption','keys','kind','qr','uid']:['kind','mode','text','uid'];
    if (!$buy && array_key_exists('keys',$packet)) $expected[]='keys';
    $actual=array_keys($packet);
    sort($expected,SORT_STRING);sort($actual,SORT_STRING);
    return $actual===$expected;
}

function achbotMessageMigrationDeliveries(mysqli $db,bool $apply,HashContext $digest,array &$stats): void {
    $after=0;
    do {
        $q=achbotProviderStatement($db,'SELECT * FROM payment_delivery_intents WHERE id>? ORDER BY id LIMIT 128'.
            ($apply?' FOR UPDATE':''),'i',[$after]);
        $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
        foreach ($rows as $d) {
            $after=(int)$d['id'];$saved=$d['sealed_payload'];$payload=$saved;$disposition='already_current';
            $purpose=achbotServiceDeliveryPurpose((int)$d['service_operation_id'],(int)$d['ordinal'],
                (int)$d['effect_id'],(int)$d['order_id']);
            if (achbotDeliveryRetainedMarker($d)) {
                $proof=achbotDeliveryRetainedDecode($d);
                $journal=achbotDeliveryRetentionHistoryLocked($db,$d,null,$apply);
                if (!$proof || $journal===null || !hash_equals($proof['journal'],$journal) ||
                    !achbotMessageMigrationDeliveryBinding($db,$d,$proof['binding']))
                    throw new RuntimeException('message_migration_delivery_terminal_invalid');
                if (str_starts_with($saved,'achdr1:achpe1:')) {
                    $payload='achdr1:'.achbotPaymentEvidenceAuthenticate(achbotDeliveryRetentionPurpose($d),$proof);
                    $disposition='migrated_terminal_proof';
                }
                $candidate=$d;$candidate['sealed_payload']=$payload;
                if (achbotDeliveryRetainedDecode($candidate)!==$proof)
                    throw new RuntimeException('message_migration_delivery_terminal_equivalence');
            } else {
                $buy=$d['effect_id']!==null;
                $body=achbotServiceDeliveryOpenOriginal($d,$buy);
                if (!$body || !achbotMessageMigrationDeliveryBinding($db,$d,$body['binding']))
                    throw new RuntimeException('message_migration_delivery_original_invalid');
                achbotDeliveryPartsValidateLocked($db,$d,$body['parts'],$apply);
                if (str_starts_with($saved,'achpe1:')) {
                    $old=achbotPaymentEvidenceUnprotect($purpose,$saved);
                    if (!is_array($old) || array_keys($old)!==['binding','packet','parts'] ||
                        $old['binding']!==$body['binding'] || $old['parts']!==$body['parts'])
                        throw new RuntimeException('message_migration_delivery_legacy_shape');
                    if (!achbotMessageMigrationLegacyPacketClassified($old['packet'],$buy))
                        throw new RuntimeException('message_migration_delivery_packet_unclassified');
                    if (achbotSubscriptionDeliveryParts($old['packet'])!==$body['parts'])
                        throw new RuntimeException('message_migration_delivery_legacy_shape');
                    $payload=achbotPaymentEvidenceMigratePlain($purpose,$d['payload_sha256'],$body);
                    $disposition='migrated_plain';
                }
                $candidate=$d;$candidate['sealed_payload']=$payload;
                if (achbotServiceDeliveryOpenOriginal($candidate,$buy)!==$body)
                    throw new RuntimeException('message_migration_delivery_equivalence');
            }
            achbotMessageMigrationRecord($db,'payment_delivery_intents',$d,$payload,null,
                $disposition,$apply,$digest,$stats);
        }
    } while (count($rows)===128);
}

/** Preview and apply use the exact same deterministic conversion. An
 * expected complete preview identity is required before committing DML.
 * The reviewed CHECK transition is a separate, explicitly authorized DDL. */
function achbotMessageStorageMigrate(mysqli $db,?string $expected=null): array {
    $apply=$expected!==null;
    if ($apply && !preg_match('/^[a-f0-9]{64}$/D',$expected))
        throw new RuntimeException('message_migration_preview_identity');
    achbotPaymentEvidenceRequireAutocommit($db);
    achbotPaymentEvidenceKey();
    if (!achbotServiceDeliveryStorageReady($db) || ($apply && !achbotFollowupStorageReady($db)))
        throw new RuntimeException('message_migration_schema_unavailable');
    $name=achbotProviderRow($db,'SELECT DATABASE() AS name')['name'];
    $digest=hash_init('sha256');hash_update($digest,"AChBot/message-storage-migration/v1\n".$name."\n");
    $stats=array_fill_keys(['payment_followup_intents','payment_delivery_intents'],
        ['rows'=>0,'before_bytes'=>0,'after_bytes'=>0,'dispositions'=>[]]);
    if (!$db->begin_transaction(MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT|($apply?0:MYSQLI_TRANS_START_READ_ONLY)))
        throw new RuntimeException('message_migration_begin');
    try {
        achbotMessageMigrationFollowups($db,$apply,$digest,$stats);
        achbotMessageMigrationDeliveries($db,$apply,$digest,$stats);
        $plan=hash_final($digest);
        if ($apply && !hash_equals($expected,$plan))
            throw new RuntimeException('message_migration_preview_changed');
        if ($apply) {
            if (!$db->commit()) throw new RuntimeException('message_migration_commit_unconfirmed');
        } else $db->rollback();
        return ['status'=>'PASS','mode'=>$apply?'apply':'preview','plan_sha256'=>$plan,'tables'=>$stats];
    } catch (Throwable $e) {
        try {$db->rollback();} catch (Throwable $ignored) {}
        throw $e;
    }
}
