<?php
declare(strict_types=1);
/** Offline representation conversion. No payment, provider or delivery effect. */
if (PHP_SAPI!=='cli') {http_response_code(404);exit;}
require_once __DIR__.'/../src/Finance/HostedReceipt.php';

function achbotPaymentStorageMigrationOldColumns(mysqli $db): bool {
    $row=achbotProviderRow($db,"SELECT COUNT(*) AS n FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='payment_attempts'
        AND COLUMN_NAME IN ('wallet_merchant_profile','order_hash','local_amount_toman')");
    $n=(int)$row['n'];
    if ($n!==0 && $n!==3) throw new RuntimeException('payment_storage_migration_partial_schema');
    return $n===3;
}
/** Hash identities and values into the private plan, never return payloads. */
function achbotPaymentStorageMigrationHash(HashContext $digest,string $table,array $row,array $changed): void {
    hash_update($digest,json_encode([$table,$row,$changed],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES)."\n");
}
/** Offline historical integrity, not a current payment eligibility test.
 * A NULL pin is historical; an empty pin is an unfinished admission.
 * Neither is upgraded or treated as an executable invoice by conversion. */
function achbotPaymentStorageValidateAttempt(array $pay,array $a): void {
    $profile=null;
    try {
        if ($a['evidence_profile']!==null) {
            if (achbotCreditMethodHas($a['provider'],'hosted')) {
                $profile=achbotHostedMerchantSnapshot($pay,$a);
            } elseif (achbotCreditMethodHas($a['provider'],'api_checker')) {
                $profile=achbotPaymentEvidenceSnapshot($pay,$a);
                if (!$profile || ($profile['pay_sha256']??null)!==achbotPaymentEvidencePayFingerprint($pay))
                    throw new RuntimeException('api_profile_binding');
            } else throw new RuntimeException('unknown_profile_method');
        }
    } catch (Throwable $e) {throw new RuntimeException('payment_storage_migration_profile_original_invalid');}
    $pin=$a['wallet_invoice_sha256'];
    if ($pin!==null && $pin!=='') {
        try {
            if (!hash_equals($pin,achbotCreditInvoiceFingerprint($pay,$a)))
                throw new RuntimeException('invoice_pin_changed');
        } catch (Throwable $e) {throw new RuntimeException('payment_storage_migration_invoice_pin_invalid');}
    }
    // Historical readability does not imply current gift-code format
    // eligibility. Use the existing authenticated code/owner/digest reader.
    if ($a['evidence_code']!==null || $a['evidence_code_sha256']!==null) {
        if (($profile['method']??null)!=='gift_card' ||
            !is_string($a['evidence_code_sha256']) ||
            achbotPaymentEvidenceOperationCode($pay,$a,$a['evidence_code_sha256'])===null)
            throw new RuntimeException('payment_storage_migration_code_original_invalid');
    }
}
function achbotPaymentStorageValidateOperation(array $pay,array $a,array $t,array $payload): void {
    $profile=achbotPaymentEvidenceSnapshot($pay,$a);
    if (!$profile || ($profile['pay_sha256']??null)!==achbotPaymentEvidencePayFingerprint($pay) ||
        ($payload['pay_sha256']??null)!==$profile['pay_sha256'] ||
        ($payload['quote_sha256']??null)!==$profile['quote_sha256'] ||
        ($payload['profile_sha256']??null)!==$profile['profile_sha256'] ||
        ($payload['operation']??null)!==$t['evidence_operation'] ||
        ($payload['actor']??null)!==(int)$pay['user_id'] ||
        !is_string($payload['expected']['identity']??null) ||
        $t['payment_id']!=='api1:'.$payload['expected']['identity'] ||
        ($payload['expected']['source_key']??null)!==($profile['source_key']??null))
        throw new RuntimeException('payment_storage_migration_transaction_binding_invalid');
    // Match the protected original code without imposing today's format
    // or making a provider request for an already admitted operation.
    if ($a['provider']==='gift_card' &&
        (!is_string($a['evidence_code_sha256']) ||
         !is_string($payload['code']??null) ||
         achbotPaymentEvidenceOperationCode($pay,$a,$a['evidence_code_sha256'])!==$payload['code']))
        throw new RuntimeException('payment_storage_migration_transaction_binding_invalid');
}
function achbotPaymentStorageMigrate(mysqli $db,?string $expected=null): array {
    $apply=$expected!==null;
    if ($apply && !preg_match('/\A[a-f0-9]{64}\z/D',$expected))
        throw new RuntimeException('payment_storage_migration_preview_identity');
    achbotPaymentEvidenceRequireAutocommit($db);
    achbotPaymentEvidenceKey();
    if (!achbotPaymentEvidenceSchemaReady($db)) throw new RuntimeException('payment_storage_migration_schema_unavailable');
    $name=achbotProviderRow($db,'SELECT DATABASE() AS name')['name'];
    $digest=hash_init('sha256');hash_update($digest,"AChBot/payment-storage-migration/v1\n".$name."\n");
    $stats=['profiles'=>0,'moved_profiles'=>0,'transactions'=>0,'converted_transactions'=>0,
        'before_bytes'=>0,'after_bytes'=>0,'pinned'=>0,'historical_unpinned'=>0,
        'unfinished_admission'=>0,'protected_codes'=>0];
    $old=achbotPaymentStorageMigrationOldColumns($db);
    hash_update($digest,$old?"legacy-column\n":"current-column\n");
    if (!$db->begin_transaction(MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT|($apply?0:MYSQLI_TRANS_START_READ_ONLY)))
        throw new RuntimeException('payment_storage_migration_begin');
    try {
        $after=0;
        do {
            $s=achbotProviderStatement($db,'SELECT * FROM payment_attempts WHERE id>? ORDER BY id LIMIT 128'.
                ($apply?' FOR UPDATE':''),'i',[$after]);
            $rows=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
            foreach ($rows as $a) {
                $after=(int)$a['id'];
                $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=?','i',[(int)$a['pay_row_id']]);
                if (!$pay) throw new RuntimeException('payment_storage_migration_invoice_original_missing');
                if ($old && ((string)$a['order_hash']!==(string)$pay['hash_id'] ||
                    (int)$a['local_amount_toman']!==(int)$pay['price']))
                    throw new RuntimeException('payment_storage_migration_invoice_original_conflict');
                $legacy=$old?$a['wallet_merchant_profile']:null;
                $profile=$a['evidence_profile'];$candidate=$a;
                $hosted=achbotCreditMethodHas($a['provider'],'hosted');
                if ($legacy!==null) {
                    if (!$hosted || $profile!==null)
                        throw new RuntimeException('payment_storage_migration_profile_conflict');
                    $candidate['evidence_profile']=$legacy;
                    $candidate['wallet_merchant_profile']=null;
                }
                achbotPaymentStorageValidateAttempt($pay,$candidate);
                $pin=$candidate['wallet_invoice_sha256'];
                $stats[$pin===null?'historical_unpinned':($pin===''?'unfinished_admission':'pinned')]++;
                if ($candidate['evidence_code']!==null) $stats['protected_codes']++;
                achbotPaymentStorageMigrationHash($digest,'payment_attempts',[$a,$pay],$candidate);
                if ($candidate['evidence_profile']!==null) $stats['profiles']++;
                $stats['before_bytes']+=strlen((string)$profile)+strlen((string)$legacy)+($old?strlen($a['order_hash'])+4:0);
                $stats['after_bytes']+=strlen((string)$candidate['evidence_profile']);
                if ($legacy!==null) {
                    $stats['moved_profiles']++;
                    if ($apply) {
                        $s=achbotProviderStatement($db,'UPDATE payment_attempts SET evidence_profile=?,wallet_merchant_profile=NULL,
                            updated_at=updated_at WHERE id=? AND evidence_profile IS NULL AND BINARY wallet_merchant_profile=BINARY ?',
                            'sis',[$legacy,$after,$legacy]);
                        $n=$s->affected_rows;$s->close();
                        if ($n!==1 || achbotProviderRow($db,'SELECT * FROM payment_attempts WHERE id=?','i',[$after])!==$candidate)
                            throw new RuntimeException('payment_storage_migration_profile_write_conflict');
                    }
                }
            }
        } while (count($rows)===128);
        $after=0;
        do {
            $s=achbotProviderStatement($db,'SELECT * FROM payment_transactions WHERE id>? ORDER BY id LIMIT 128'.
                ($apply?' FOR UPDATE':''),'i',[$after]);
            $rows=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
            foreach ($rows as $t) {
                $after=(int)$t['id'];$saved=$t['evidence_payload'];
                if ($saved===null && $t['evidence_operation']===null) continue;
                $a=achbotProviderRow($db,'SELECT * FROM payment_attempts WHERE id=?','i',[(int)$t['attempt_id']]);
                $pay=$a?achbotProviderRow($db,'SELECT * FROM pays WHERE id=?','i',[(int)$a['pay_row_id']]):null;
                if (!$a || !$pay || !is_string($saved) ||
                    achbotPaymentEvidenceOperationContext($pay,$a,$t)===null)
                    throw new RuntimeException('payment_storage_migration_transaction_original_missing');
                $decoded=achbotPaymentEvidenceDecodeOperation($pay,$a,$t);
                if (!$decoded) throw new RuntimeException('payment_storage_migration_transaction_original_invalid');
                achbotPaymentStorageValidateOperation($pay,$a,$t,$decoded['payload']);
                $candidate=$t;
                if (str_starts_with($saved,'achpe1:')) {
                    $new=achbotPaymentEvidenceEncodeOperation($pay,$a,$t,$decoded['payload'],$decoded['sha256']);
                    if ($new===null) throw new RuntimeException('payment_storage_migration_transaction_unclassified');
                    $candidate['evidence_payload']=$new;
                    if (achbotPaymentEvidenceDecodeOperation($pay,$a,$candidate)!==$decoded)
                        throw new RuntimeException('payment_storage_migration_transaction_equivalence');
                    $stats['converted_transactions']++;
                }
                $stats['transactions']++;
                $stats['before_bytes']+=strlen($saved);$stats['after_bytes']+=strlen($candidate['evidence_payload']);
                // Bind the actual authoritative source values to the preview
                // without ever exposing them in the operator report.
                achbotPaymentStorageMigrationHash($digest,'payment_transactions',[$t,$a,$pay],$candidate);
                if ($apply && $candidate!==$t) {
                    $s=achbotProviderStatement($db,'UPDATE payment_transactions SET evidence_payload=?
                        WHERE id=? AND BINARY evidence_payload=BINARY ?','sis',[$candidate['evidence_payload'],$after,$saved]);
                    $n=$s->affected_rows;$s->close();
                    if ($n!==1 || achbotProviderRow($db,'SELECT * FROM payment_transactions WHERE id=?','i',[$after])!==$candidate)
                        throw new RuntimeException('payment_storage_migration_transaction_write_conflict');
                }
            }
        } while (count($rows)===128);
        $plan=hash_final($digest);
        if ($apply && !hash_equals($expected,$plan))
            throw new RuntimeException('payment_storage_migration_preview_changed');
        if ($apply) {
            if (!$db->commit()) throw new RuntimeException('payment_storage_migration_commit_unconfirmed');
        } else $db->rollback();
        return ['status'=>'PASS','mode'=>$apply?'apply':'preview','plan_sha256'=>$plan,'stats'=>$stats];
    } catch (Throwable $e) {
        try {$db->rollback();} catch (Throwable $ignored) {}
        throw $e;
    }
}
