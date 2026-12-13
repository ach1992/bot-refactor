<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PaymentCredit.php';
require_once __DIR__.'/PaymentMethodFacts.php';

/** An original receipt's current local state is not a historical event.
 * The admitted invoice pin, proof, and credit ledger are separate facts.
 * Never synthesize a payment, a provider timestamp, or a missing receipt. */
function achbotReceiptLifecycleFact(array $proof,string $basis,string $status,int $now,?int &$eventAt=null): ?bool {
    $eventAt=null;
    $p=$proof['receipt']['pay'];$a=$proof['receipt']['attempt'];
    $state=$p['state'];$attempt=(int)($a['id']??0)>0;
    $owner=(int)$proof['receipt']['owner'];
    if ($owner<=0 || (int)$p['id']<=0 || (int)$p['user_id']<=0) return null;
    $paid=in_array($state,['paid','approved','auto_cart_approved','paid_with_wallet'],true);
    // These local transition clocks belong to the original pay row.
    // An old row's lack of a clock does not establish nonoccurrence.
    $known=achbotPaymentEvidenceInteger($p['local_transition_known']??null,true);
    $expired=achbotPaymentEvidenceInteger($p['local_expired_at_us']??null);
    $declined=achbotPaymentEvidenceInteger($p['local_declined_at_us']??null);
    $decliner=achbotPaymentEvidenceInteger($p['local_declined_by']??null);
    $clockValid=in_array($known,[0,1],true)&&
        (($p['local_expired_at_us']??null)===null||($expired!==null&&$expired>0))&&
        (($p['local_declined_at_us']??null)===null||($declined!==null&&$declined>0))&&
        (($declined===null&&($p['local_declined_by']??null)===null)||($declined!==null&&$decliner!==null&&$decliner>0));
    // A row with a contradictory journal must not prove even a negative.
    if (!$attempt) {
        if ($basis==='event'&&in_array($status,['expired','declined'],true)) {
            if (!$clockValid||$paid||!(bool)$proof['draft_clean']||$declined!==null) return null;
            if ($status==='declined') return $state==='declined'?null:false;
            if ($expired!==null) {
                if ($state!=='expired') return null;
                $eventAt=intdiv($expired,1000000);return true;
            }
            if ($state==='expired'&&$known===0) return null;
            return achbotPayUxCurrentDraft($p)||$state==='expired'?false:null;
        }
        if ($paid || !achbotPayUxCurrentDraft($p) || !(bool)$proof['draft_clean']) return null;
        if ($basis==='event') return false;
        $p['superseded']=(bool)$proof['newer'];
        $p['unadmitted_closed']=$state==='expired' || ($state==='pending' &&
            ($p['superseded'] || ((int)$p['draft_expires_at']>0 && (int)$p['draft_expires_at']<=$now)));
        return achbotPayUxState($p,null,$now)===$status;
    }
    try {
        if (!achbotCurrentReceiptPin($a) ||
            !hash_equals($a['wallet_invoice_sha256'],achbotCreditInvoiceFingerprint($p,$a))) {
            // A sealed creating reservation is known, but not an issued
            // invoice and not proof that a provider received the request.
            if ($a['stage']!=='creating' || $a['wallet_invoice_sha256']!=='' ||
                $a['provider_reference']!==null || $a['wallet_credit_entry_id']!==null ||
                $paid || (bool)$proof['credit_exists']) return null;
            require_once __DIR__.'/HostedReceipt.php';
            achbotHostedMerchantSnapshot($p,$a);
            return $basis==='current' && $status==='needs_review';
        }
        $credit=achbotReceiptActivityEvidence($proof['receipt']);
        if ($credit===null && ($paid || $a['wallet_credit_entry_id']!==null ||
            (bool)$proof['credit_exists'])) return null;
        $verified=$credit!==null;
        $verifiedAt=null;
        if ((int)$proof['proof_count']>0) {
            // The same authenticated settle-proof reader as the financial
            // writer; no network call or mutation in audience evaluation.
            $v=$proof['verified'];
            $valid=(int)$proof['proof_count']===1 &&
                achbotPaymentEvidenceVerifiedSettlement($p,$a,$v)!==null;
            if ($valid) {
                $verified=true;
                $verifiedAt=achbotPaymentEvidenceInteger($proof['proof_ts']);
            } elseif (!$verified && ($status==='verified'||$a['evidence_state']==='proven')) return null;
        }
        if ($credit!==null && $verifiedAt===null && $a['wallet_credit_basis']!=='manual' &&
            $proof['merchant_verified_ts']!==null)
            $verifiedAt=achbotPaymentEvidenceInteger($proof['merchant_verified_ts']);
        if ($basis==='event') {
            if (in_array($status,['expired','declined'],true)) {
                if (!$clockValid) return null;
                if ($status==='expired') {
                    if ($expired!==null) {$eventAt=intdiv($expired,1000000);return true;}
                    return $known===1?false:null;
                }
                if ($declined!==null) {
                    $eventAt=intdiv($declined,1000000);return true;
                }
                if ($state==='declined'&&$a['stage']==='done'&&$a['provider_status']==='operator_rejected'&&
                    (int)$p['approved_by']>0&&!$verified) return true;
                return $known===1?false:null;
            }
            $issued=achbotPaymentEvidenceInteger($a['issued_at_us']??null);
            $localVerified=achbotPaymentEvidenceInteger($a['local_verified_at_us']??null);
            if ($verified&&$verifiedAt===null&&$localVerified!==null&&$localVerified>0)
                $verifiedAt=intdiv($localVerified,1000000);
            $eventAt=match($status) {
                'issued'=>$issued!==null&&$issued>0?intdiv($issued,1000000):
                    (achbotPayUxManualProvider($a['provider'])?achbotPaymentEvidenceInteger($proof['created_ts']):null),
                'receipt_started'=>achbotPaymentEvidenceInteger($a['receipt_started_at']),
                'verified'=>$verifiedAt,
                'credited'=>achbotPaymentEvidenceInteger($proof['credited_ts']),
                default=>throw new InvalidArgumentException('receipt_lifecycle_event')
            };
            // NULL is a retained event without a reliable timestamp, not
            // the request date or the mutable last provider check.
            return match($status) {
                'issued'=>true,
                'receipt_started'=>$eventAt!==null?(achbotPayUxManualProvider($a['provider'])&&$eventAt<achbotPayUxInvoiceDeadline($a)?true:null):
                    (achbotPayUxManualProvider($a['provider'])&&achbotManualAdmittedEvidence($p,$a)!==null?null:false),
                'verified'=>$verified,
                'credited'=>$credit!==null
            };
        }
        if ($status==='verified') return $verified;
        if ($status==='credited') return $credit!==null;
        // Provider observations are explicitly not monetary confirmation.
        // Once an original credit exists, a later status must not undo it.
        if ($credit!==null) return false;
        if (in_array($status,['provider_failed_observed','provider_partial_observed','provider_refund_observed'],true)) {
            $names=match($status) {
                'provider_failed_observed'=>['failed','expired'],
                'provider_partial_observed'=>['partially_paid'],
                'provider_refund_observed'=>['refunded']
            };
            return in_array($a['provider_status'],$names,true)||(bool)$proof[$status];
        }
        if ($state==='declined') {
            if ($a['stage']!=='done' || $a['provider_status']!=='operator_rejected' ||
                (int)$p['approved_by']<=0 || $verified) return null;
            return $status==='declined';
        }
        if (achbotPayUxManualProvider($a['provider']) &&
            ($state==='have_sent'||($state==='service_superseded'&&$a['stage']==='review')) &&
            achbotManualAdmittedEvidence($p,$a)===null) return null;
        $p['superseded']=(bool)$proof['newer'];
        $p['projection_hosted_observation']=$proof['hosted_observation'];
        return achbotPayUxState($p,$a,$now)===$status;
    } catch (RuntimeException|InvalidArgumentException|JsonException $e) {return null;}
}

/** Scope is the immutable issued choice; no-attempt draft has no selected
 * method. Unsealed history has unknown method, not today's configuration. */
function achbotReceiptLifecycleMethod(array $proof): ?array {
    $a=$proof['receipt']['attempt'];$p=$proof['receipt']['pay'];
    if (!(int)$a['id']) return (bool)$proof['draft_clean']?
        ['method'=>null,'network'=>null,'network_known'=>true]:null;
    try {
        if (!achbotCurrentReceiptPin($a) ||
            !hash_equals($a['wallet_invoice_sha256'],achbotCreditInvoiceFingerprint($p,$a))) return null;
        return achbotOriginalReceiptMethodFacts($a);
    } catch (RuntimeException|InvalidArgumentException|JsonException $e) {return null;}
}

/** Source-owned SQL fields. One row per original pays, not per child or
 * attempt, and the same credit projection as verified receipt activity.
 * Indexed child lookups remain inside the bounded owner-page statement. */
function achbotReceiptLifecycleProjection(bool $locked): string {
    $lock=$locked?' LIMIT 1 FOR UPDATE':' LIMIT 1';
    $draft=achbotPayUxDraftWithoutEvidenceSql($locked);
    $newer=achbotPayUxNewerOriginalSql($locked);
    $base='x.attempt_id=a.id AND x.provider=a.provider';
    $observed=static fn(string $states):string=>"EXISTS (SELECT 1 FROM payment_transactions x WHERE $base AND x.observed_status IN ($states)$lock)";
    $proven="SELECT COUNT(*) FROM payment_transactions x WHERE $base AND x.evidence_state='proven'";
    $pay=achbotCreditHistoryJson('p',['approved_by','draft_expires_at','message_id','chat_id',
        'local_transition_known','local_expired_at_us','local_declined_at_us','local_declined_by']);
    $attempt=achbotCreditHistoryJson('a',['payment_id','provider_status','evidence_state','receipt_started_at','evidence_code','evidence_code_sha256','issued_at_us','local_verified_at_us']);
    $verified=achbotCreditHistoryJson('v',['id','attempt_id','provider','evidence_operation','evidence_state','evidence_payload','evidence_proven_at'],['evidence_payload']);
    $creditExists="EXISTS (SELECT 1 FROM wallet_entries z WHERE z.source_kind='payment_credit' AND z.source_ref=CAST(p.id AS CHAR)$lock)";
    $childCount="SELECT COUNT(*) FROM payment_transactions x WHERE $base";
    $childStatus="SELECT x.observed_status FROM payment_transactions x WHERE $base AND x.payment_id=a.payment_id$lock";
    return "JSON_OBJECT('receipt',".achbotReceiptActivityProjection(true).",
        'pay_extra',$pay,'attempt_extra',$attempt,'verified',$verified,
        'draft_clean',CASE WHEN a.id IS NULL THEN ($draft) ELSE 0 END,
        'newer',$newer,'credit_exists',$creditExists,'proof_count',($proven),
        'hosted_observation',CASE WHEN a.payment_id IS NULL THEN NULL WHEN ($childCount)=1 THEN COALESCE(($childStatus),'unknown') ELSE 'unknown' END,
        'provider_failed_observed',".$observed("'failed','expired'").",
        'provider_partial_observed',".$observed("'partially_paid'").",
        'provider_refund_observed',".$observed("'refunded'").",
        'created_ts',FLOOR(UNIX_TIMESTAMP(a.created_at)),
        'proof_ts',FLOOR(UNIX_TIMESTAMP(v.evidence_proven_at)),
        'merchant_verified_ts',FLOOR(UNIX_TIMESTAMP(t.merchant_verified_at)),
        'credited_ts',TIMESTAMPDIFF(SECOND,'1970-01-01 00:00:00',w.created_at))";
}
function achbotReceiptLifecycleJoins(bool $locked): string {
    return achbotReceiptActivityJoins()." LEFT JOIN payment_transactions v ON v.id=(
        SELECT x.id FROM payment_transactions x WHERE x.attempt_id=a.id AND x.provider=a.provider AND x.evidence_state='proven'
        ORDER BY x.id LIMIT 1".($locked?' FOR UPDATE':'').")";
}
