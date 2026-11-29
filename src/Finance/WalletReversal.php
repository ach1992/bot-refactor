<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PaymentCredit.php';
require_once __DIR__.'/WalletPromotions.php';
require_once __DIR__.'/../Admin/Access.php';

/** Explicit operator attestation, never an inference from provider status.
 * A caller must authenticate the operator and collect an independently
 * inspected original external refund record. No HTTP, webhook, Cron or
 * public customer route may supply this input. */
function achbotWalletReversalEvidence(string $reference,string $sha256): array {
    if ($reference==='' || strlen($reference)>128 || preg_match('//u',$reference)!==1 || preg_match('/[\x00-\x1F\x7F]/',$reference) ||
        !preg_match('/^[a-f0-9]{64}$/D',$sha256))
        throw new InvalidArgumentException('wallet_reversal_evidence_invalid');
    return ['reference'=>$reference,'sha256'=>$sha256];
}
function achbotWalletReversalAuthority(mysqli $db,int $actor,int $primary): void {
    if (!achbotAdminCanLocked($db,$actor,$primary,'payments') ||
        !achbotAdminCanLocked($db,$actor,$primary,'operations'))
        throw new DomainException('wallet_reversal_actor_denied');
}

/** Shared exact links for reversal totals and read-only reporting.
 * Aliases are internal constants, not request-provided SQL. */
function achbotWalletReversalJoinSql(): string {
    return " FROM wallet_payment_reversals v
        LEFT JOIN pays vp ON vp.id=v.pay_row_id
        LEFT JOIN payment_attempts va ON va.pay_row_id=v.pay_row_id
        LEFT JOIN wallet_entries vc ON vc.id=va.wallet_credit_entry_id
        LEFT JOIN wallet_entries vl ON vl.id=v.principal_entry_id
        LEFT JOIN wallet_entries vb ON vb.id=v.bonus_entry_id";
}
function achbotWalletReversalValidSql(): string {
    $ref="CONCAT(v.pay_row_id,':',SHA2(v.evidence_ref,256))";
    return "COALESCE(vp.type='INCREASE_WALLET' AND vp.state='paid' AND va.stage='done'
        AND va.wallet_funding_result='wallet_only' AND va.service_operation_id IS NULL
        AND va.wallet_invoice_sha256=v.invoice_sha256
        AND vc.source_kind='payment_credit' AND vc.source_ref=CAST(v.pay_row_id AS CHAR)
        AND vc.leg=0 AND vc.userid=vp.user_id AND vc.delta_toman=vp.price
        AND vl.source_kind='wallet_payment_reversal' AND vl.source_ref=$ref AND vl.leg=1
        AND vl.userid=vc.userid AND vl.user_row_id=vc.user_row_id AND vl.actor_userid=v.actor_userid
        AND vl.delta_toman=-CAST(v.principal_toman AS SIGNED)
        AND vl.balance_after-vl.balance_before=vl.delta_toman
        AND ((v.bonus_debit_toman=0 AND v.bonus_entry_id IS NULL AND v.debt_confirmed=(vl.balance_after<0))
            OR (v.bonus_debit_toman>0 AND vb.source_kind='wallet_payment_reversal'
                AND vb.source_ref=$ref AND vb.leg=2 AND vb.userid=vc.userid
                AND vb.user_row_id=vc.user_row_id AND vb.actor_userid=v.actor_userid
                AND vb.delta_toman=-CAST(v.bonus_debit_toman AS SIGNED)
                AND vb.balance_before=vl.balance_after
                AND vb.balance_after-vb.balance_before=vb.delta_toman
                AND v.debt_confirmed=(vb.balance_after<0))),0)";
}

/** Pay owner and original invoice serialize all corrections. Reject
 * contradictory prior ledger evidence rather than subtracting its totals. */
function achbotWalletReversalTotals(mysqli $db,int $payId,bool $locked=true): array {
    $valid=achbotWalletReversalValidSql();
    $r=achbotProviderRow($db,"SELECT COALESCE(SUM(v.principal_toman),0) AS principal,
        COALESCE(SUM(v.bonus_debit_toman),0) AS debit,COALESCE(SUM(v.bonus_withheld_toman),0) AS withheld,
        COALESCE(SUM(NOT $valid),0) AS invalid".achbotWalletReversalJoinSql().
        " WHERE v.pay_row_id=?".($locked?" FOR UPDATE":""),'i',[$payId]);
    if ((int)$r['invalid']!==0) throw new RuntimeException('wallet_reversal_prior_evidence_conflict');
    return ['principal'=>(int)$r['principal'],'debit'=>(int)$r['debit'],'withheld'=>(int)$r['withheld']];
}
function achbotWalletReversalEntryRef(int $payId,string $reference): string {
    return $payId.':'.hash('sha256',$reference);
}
function achbotWalletReversalToken(array $plan,int $actor,bool $debt): string {
    return hash_hmac('sha256',json_encode(['wallet-reversal-v1',$actor,$debt,$plan],JSON_THROW_ON_ERROR),achbotPaymentEvidenceKey());
}

/** Read exact previously committed evidence; proof reuse with a different
 * amount or artifact is a conflict, not another correction. */
function achbotWalletReversalReplayLocked(mysqli $db,array $pay,array $owner,array $old,array $evidence,int $amount): array {
    if ((int)$old['pay_row_id']!==(int)$pay['id'] ||
        !hash_equals($old['evidence_sha256'],$evidence['sha256']) ||
        $old['evidence_ref']!==$evidence['reference'] || (int)$old['principal_toman']!==$amount)
        throw new DomainException('wallet_reversal_evidence_conflict');
    $ref=achbotWalletReversalEntryRef((int)$pay['id'],$evidence['reference']);
    $uid=(int)$pay['user_id'];$actor=(int)$old['actor_userid'];
    $principal=achbotWalletFindEntryLocked($db,$owner['id'],$uid,'wallet_payment_reversal',$ref,1,-$amount);
    if (!$principal || $principal['id']!==(int)$old['principal_entry_id'] || $principal['actor']!==$actor)
        throw new RuntimeException('wallet_reversal_principal_conflict');
    $bonus=(int)$old['bonus_debit_toman'];$entry=null;
    if ($bonus>0) {
        $entry=achbotWalletFindEntryLocked($db,$owner['id'],$uid,'wallet_payment_reversal',$ref,2,-$bonus);
        if (!$entry || $entry['id']!==(int)$old['bonus_entry_id'] || $entry['actor']!==$actor ||
            $entry['before']!==$principal['after']) throw new RuntimeException('wallet_reversal_bonus_conflict');
    } elseif ($old['bonus_entry_id']!==null) throw new RuntimeException('wallet_reversal_bonus_conflict');
    return ['status'=>'already_applied','id'=>(int)$old['id'],'principal'=>$amount,'bonus_debit'=>$bonus,
        'bonus_withheld'=>(int)$old['bonus_withheld_toman'],'balance'=>$entry['after']??$principal['after']];
}

function achbotWalletReversalPlanLocked(mysqli $db,int $payId,int $uid,array $evidence,int $amount): array {
    if ($amount<=0) throw new InvalidArgumentException('wallet_reversal_amount_invalid');
    $source=achbotReceiptCreditEvidenceLocked($db,$payId,$uid);
    $pay=$source['pay'];$a=$source['attempt'];
    if ($pay['type']!=='INCREASE_WALLET' || $a['service_operation_id']!==null || $a['wallet_funding_result']!=='wallet_only')
        throw new DomainException('wallet_reversal_not_topup');
    $owner=achbotWalletLockOwnerLocked($db,$uid);
    $old=achbotProviderRow($db,'SELECT * FROM wallet_payment_reversals WHERE pay_row_id=? AND evidence_ref=? FOR UPDATE',
        'is',[$payId,$evidence['reference']]);
    if ($old) {
        if (!hash_equals($a['wallet_invoice_sha256'],$old['invoice_sha256'])) throw new RuntimeException('wallet_reversal_invoice_conflict');
        return achbotWalletReversalReplayLocked($db,$pay,$owner,$old,$evidence,$amount);
    }
    if (achbotProviderRow($db,'SELECT id FROM wallet_payment_reversals WHERE pay_row_id=? AND evidence_sha256=? FOR UPDATE','is',[$payId,$evidence['sha256']]))
        throw new DomainException('wallet_reversal_evidence_conflict');
    $totals=achbotWalletReversalTotals($db,$payId);
    $principal=(int)$pay['price'];
    if ($totals['principal']<0 || $amount>$principal-$totals['principal'])
        throw new DomainException('wallet_reversal_exceeds_principal');
    $claim=achbotWalletPromotionReadLocked($db,$uid,$owner,'topup',$payId);
    if (($claim[2]??null)!==achbotWalletTopupDraftFact($pay)) throw new RuntimeException('wallet_reversal_claim_conflict');
    $debit=0;$withheld=0;$ruleId=null;$release=false;$claimId=null;
    if ($claim) {
        [, $row,$fact]=$claim;$ruleId=$fact['rule_id'];$claimId=(int)$row['id'];
        $bonus=$fact['bonus'];
        if ($totals['withheld']+$totals['debit']>$bonus) throw new RuntimeException('wallet_reversal_prior_conflict');
        if ($row['state']==='held' || $row['state']==='consumed') {
            $target=achbotPromotionRatio($bonus,$totals['principal']+$amount,$principal,$bonus);
            if ($target===null) throw new RuntimeException('wallet_reversal_ratio_conflict');
            $increment=$target-$totals['debit']-$totals['withheld'];
            if ($increment<0) throw new RuntimeException('wallet_reversal_ratio_conflict');
            if ($row['state']==='held') {
                if ($totals['debit']!==0 || $row['wallet_entry_id']!==null)
                    throw new RuntimeException('wallet_reversal_uncredited_conflict');
                $withheld=$increment;$release=$target===$bonus;
            } else {
                $entry=achbotWalletFindEntryLocked($db,$owner['id'],$uid,'wallet_topup_bonus',(string)$row['id'],0,$bonus-$totals['withheld']);
                if (!$entry || $entry['id']!==(int)$row['wallet_entry_id']) throw new RuntimeException('wallet_reversal_bonus_conflict');
                $debit=$increment;
            }
        } elseif ($row['state']!=='released' || $totals['debit']!==0) throw new RuntimeException('wallet_reversal_claim_state');
    } elseif ($totals['debit']!==0 || $totals['withheld']!==0) throw new RuntimeException('wallet_reversal_prior_conflict');
    $before=$owner['wallet'];$after=$before-$amount-$debit;
    if ($after<-2147483648) throw new DomainException('wallet_reversal_balance_overflow');
    return ['status'=>'preview','pay_id'=>$payId,'userid'=>$uid,'owner_row'=>$owner['id'],
        'invoice'=>$a['wallet_invoice_sha256'],'source_fingerprint'=>$source['fingerprint'],
        'evidence'=>$evidence,'principal'=>$amount,'bonus_debit'=>$debit,'bonus_withheld'=>$withheld,
        'prior'=>$totals,'rule_id'=>$ruleId,'claim_id'=>$claimId,'release'=>$release,
        'before'=>$before,'after'=>$after,'debt_required'=>$after<0];
}

/** Reuses the existing explicit preview/confirmation model for operator
 * recovery. This function alone does not prove an external reversal. The
 * authenticated operator must separately attest the exact external event. */
function achbotWalletReversalPreview(mysqli $db,int $payId,int $uid,int $actor,int $primary,
    string $reference,string $sha256,int $amount): array {
    achbotPaymentEvidenceRequireAutocommit($db);
    if (!$db->begin_transaction()) throw new RuntimeException('wallet_reversal_begin');
    try {
        achbotWalletReversalAuthority($db,$actor,$primary);
        $plan=achbotWalletReversalPlanLocked($db,$payId,$uid,achbotWalletReversalEvidence($reference,$sha256),$amount);
        $db->rollback();
        return $plan;
    } catch (Throwable $e) {$db->rollback();throw $e;}
}

/** The original owner, payment, and all monetary legs commit together.
 * No autonomous chargeback engine; no provider mutation; no recipient
 * clawback. The signed-debt decision is distinct and binds exact balance. */
function achbotWalletReversalApply(mysqli $db,int $payId,int $uid,int $actor,int $primary,
    string $reference,string $sha256,int $amount,bool $debt,string $token): array {
    achbotPaymentEvidenceRequireAutocommit($db);
    if (!achbotWalletLedgerReady($db)) throw new RuntimeException('wallet_reversal_ledger_unavailable');
    achbotDiscountRequireStorage($db);
    if (!$db->begin_transaction()) throw new RuntimeException('wallet_reversal_begin');
    try {
        achbotWalletReversalAuthority($db,$actor,$primary);
        $evidence=achbotWalletReversalEvidence($reference,$sha256);
        $plan=achbotWalletReversalPlanLocked($db,$payId,$uid,$evidence,$amount);
        if ($plan['status']==='already_applied') {$db->rollback();return $plan;}
        if ($debt!==$plan['debt_required'] || !hash_equals(achbotWalletReversalToken($plan,$actor,$debt),$token))
            throw new DomainException('wallet_reversal_confirmation_changed');
        $ref=achbotWalletReversalEntryRef($payId,$reference);
        $principal=achbotWalletApplyLocked($db,$uid,'wallet_payment_reversal',$ref,1,-$amount,$actor,$debt);
        $bonus=$plan['bonus_debit']>0?achbotWalletApplyLocked($db,$uid,'wallet_payment_reversal',$ref,2,-$plan['bonus_debit'],$actor,$debt):null;
        if ($principal['replayed'] || ($bonus['replayed']??false) || ($bonus['after']??$principal['after'])!==$plan['after'])
            throw new RuntimeException('wallet_reversal_orphan_entry');
        $q=achbotProviderStatement($db,"INSERT INTO wallet_payment_reversals
            (pay_row_id,evidence_ref,evidence_sha256,invoice_sha256,principal_toman,bonus_debit_toman,bonus_withheld_toman,
            principal_entry_id,bonus_entry_id,actor_userid,debt_confirmed,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,UTC_TIMESTAMP(6))",'isssiiiiiii',
            [$payId,$reference,$sha256,$plan['invoice'],$amount,$plan['bonus_debit'],$plan['bonus_withheld'],$principal['id'],
                $bonus['id']??null,$actor,(int)$debt]);
        $id=(int)$q->insert_id;$q->close();
        if ($id<=0) throw new RuntimeException('wallet_reversal_write');
        if ($plan['release']) {
            [$pay]=achbotCreditInvoiceLocked($db,$payId,$uid);
            achbotWalletTopupReleaseLocked($db,$pay,'principal_reversed');
        }
        achbotWalletReportStageLocked($db,$principal['id'],$primary);
        if ($bonus!==null) achbotWalletReportStageLocked($db,$bonus['id'],$primary);
        if (!$db->commit()) throw new RuntimeException('wallet_reversal_commit_unknown');
        return ['status'=>'applied','id'=>$id,'principal'=>$amount,'bonus_debit'=>$plan['bonus_debit'],
            'bonus_withheld'=>$plan['bonus_withheld'],'balance'=>$plan['after']];
    } catch (Throwable $e) {try {$db->rollback();}catch(Throwable $ignored){}throw $e;}
}
