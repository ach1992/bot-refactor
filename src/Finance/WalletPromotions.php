<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PromotionAdministration.php';
require_once __DIR__.'/../Wallet/Ledger.php';
require_once __DIR__.'/WalletReports.php';

/** The existing promotion rule owns eligibility/allowance. Wallet benefits
 * are credits, not savings against a fictitious service or external receipt. */
function achbotWalletPromotionAmount(array $terms,int $principal,?int $historyValue=null): int {
    $mode=$terms['mode']??null;
    if ($mode==='gift') {
        if ($principal!==0 || $terms['type']!=='amount') throw new LogicException('wallet_gift_terms');
        return $terms['amount'];
    }
    if ($mode!=='topup' || $principal<=0) throw new LogicException('wallet_topup_terms');
    if ($principal<$terms['min']) return 0;
    $selected=achbotBenefitPatternResolve($terms,['price'=>$principal],$historyValue);
    $money=achbotBenefitPatternMoney($terms,$selected);
    if ($money===null) return 0;
    $bonus=$money['type']==='percent'?achbotPromotionRatio($principal,$money['amount'],100,PHP_INT_MAX):$money['amount'];
    if ($bonus===null) throw new DomainException('wallet_promotion_amount_out_of_range');
    if ($money['cap']>0) $bonus=min($bonus,$money['cap']);
    // Maximum delta representable between the actual signed INT endpoints.
    // Current balance at settlement may require deferred recovery.
    if ($bonus>4294967295) throw new DomainException('wallet_promotion_amount_out_of_range');
    return $bonus;
}

/** Current amount, audience and allowance are evaluated once for a rule.
 * Choice-specific predicates reuse this base fact for every possible
 * payment choice without repeated history scans or holds. */
function achbotWalletPromotionBaseFactLocked(mysqli $db,array $rule,int $uid,int $principal,int $now,?string &$reason=null,?array $payment=null,?array &$historyMemo=null): ?array {
    $reason='discount_not_found';
    $terms=achbotPromotionTerms($rule,$now);
    if (!$terms || !in_array($terms['mode']??null,['gift','topup'],true) ||
        !achbotPromotionRuleActive($rule,$terms,$now)) return null;
    $config=$terms['config'];$pattern=$config['benefit_pattern']??[];
    if (achbotBenefitPatternCycle($pattern,$now)===null) return null;
    $basis=achbotBenefitPatternHistoryAt($config,$now);
    if (achbotBenefitPatternHistory($config)!==null&&$basis===null) return null;
    $historyValue=null;$candidate=['price'=>$principal,'_payment'=>$payment];
    if ($basis!==null) {
        if (achbotBenefitCandidateQualifies($pattern,$basis,$candidate,$terms['mode'],$now,null)!==true) return null;
        if ($historyMemo!==null&&array_key_exists('prior',$historyMemo)) $prior=$historyMemo['prior'];
        else {
            $prior=achbotBenefitHistoryValue($db,$basis,$terms['mode'],$uid,$now,true);
            if ($historyMemo!==null) $historyMemo['prior']=$prior;
        }
        $historyValue=achbotBenefitProjectedValue($pattern,$basis,$prior,$candidate);
    }
    $bonus=achbotWalletPromotionAmount($terms,$principal,$historyValue);
    if ($bonus<=0) return null;
    $segments=achbotPromotionAudienceLocked($db,$rule,$terms['config'],$uid,$now,$attribution,true);
    if ($segments===null) {$reason='discount_not_for_user';return null;}
    if (($capacity=achbotDiscountCapacityLocked($db,$rule,$uid))!==null) {$reason=$capacity;return null;}
    $reason=null;
    $fact=['version'=>1,'rule_id'=>(int)$rule['id'],'revision'=>achbotPromotionRuleRevision($rule),
        'mode'=>$terms['mode'],'principal'=>$principal,'bonus'=>$bonus,'terms'=>$terms,'segments'=>$segments,'audience'=>$attribution]+
        (isset($config['benefit_pattern'])?['pattern'=>achbotBenefitPatternResolve($terms,['price'=>$principal],$historyValue)]:[]);
    if (isset($pattern['cadence'])) {
        $award=achbotBenefitAwardDescriptor($pattern,$fact['pattern'],$now);
        if ($award===null) return null;
        $fact['award']=$award;
        if (!achbotBenefitAwardAvailable($db,$fact,$uid,true)) {$reason='discount_user_limit';return null;}
    }
    return $fact;
}

function achbotWalletPromotionQualified(array $fact,?array $payment): ?array {
    $config=$fact['terms']['config']??[];
    if (achbotCommercialConditionsFact($config,['price'=>$fact['principal'],'_payment'=>$payment])!==true)
        return null;
    if (achbotPromotionConfigNeedsPayment($config)) {
        // Only a real selected registered choice can become a method-bound
        // promise. Incomplete hosted network facts remain UNKNOWN.
        if ($payment===null||achbotBenefitCandidatePaymentFact($config,['price'=>$fact['principal'],'_payment'=>$payment],$fact['mode'])!==true) return null;
        $fact['payment']=$payment;
    }
    return $fact;
}
function achbotWalletPromotionEvaluateLocked(mysqli $db,array $rule,int $uid,int $principal,int $now,?string &$reason=null,?array $payment=null): ?array {
    $base=achbotWalletPromotionBaseFactLocked($db,$rule,$uid,$principal,$now,$reason,$payment);
    if ($base===null) return null;
    $fact=achbotWalletPromotionQualified($base,$payment);
    if ($fact===null) $reason='discount_not_for_user';
    return $fact;
}
/** Owner row is locked by the caller. Candidates are locked in stable ID
 * order; policy ordering is identical to service campaigns. */
function achbotWalletPromotionCandidatesLocked(mysqli $db,int $principal,int $now): array {
    $q=achbotProviderStatement($db,"SELECT id FROM discounts WHERE rule_mode='topup' AND is_active=1
        AND archived_at IS NULL AND ended_at IS NULL AND starts_at<=? AND (ends_at IS NULL OR ends_at>?)
        AND min_price<=? ORDER BY id",'iii',[$now,$now,$principal]);
    $ids=array_column($q->get_result()->fetch_all(MYSQLI_ASSOC),'id');$q->close();
    $rules=[];
    foreach ($ids as $id) {
        $rule=achbotPromotionAdminRule($db,(int)$id,'topup',true);
        if ($rule) $rules[]=$rule;
    }
    usort($rules,'achbotPromotionPriorityCompare');
    return $rules;
}
function achbotWalletPromotionChooseLocked(mysqli $db,int $uid,int $principal,int $now,?array $payment=null): ?array {
    foreach (achbotWalletPromotionCandidatesLocked($db,$principal,$now) as $rule) {
        try {$fact=achbotWalletPromotionEvaluateLocked($db,$rule,$uid,$principal,$now,$reason,$payment);}
        catch (DomainException $e) {if ($e->getMessage()!=='wallet_promotion_amount_out_of_range') throw $e;continue;}
        if ($fact!==null) return $fact;
    }
    return null;
}

/** The unissued selector pins the offered terms for each registered
 * alternative. Common offers keep their original compact representation.
 * Only the selected original is retained at issue; unchosen offers do not
 * reserve capacity, consume allowance or become financial evidence. */
function achbotWalletTopupQuoteFieldsLocked(mysqli $db,int $uid,int $principal,int $now): array {
    $choices=achbotReceiptPromotionChoices();$offers=array_fill_keys(array_keys($choices),null);
    $remaining=$choices;
    foreach (achbotWalletPromotionCandidatesLocked($db,$principal,$now) as $rule) {
        if (!$remaining) break;
        $terms=achbotPromotionTerms($rule,$now);
        if ($terms===null) continue;
        $dependent=achbotBenefitCandidateNeedsPayment($terms['config']);$memo=[];$reason=null;
        try {$base=$dependent?null:achbotWalletPromotionBaseFactLocked($db,$rule,$uid,$principal,$now);}
        catch (DomainException $e) {if ($e->getMessage()!=='wallet_promotion_amount_out_of_range') throw $e;continue;}
        if (!$dependent&&$base===null) continue;
        foreach ($remaining as $key=>$payment) {
            try {$candidate=$dependent?achbotWalletPromotionBaseFactLocked($db,$rule,$uid,$principal,$now,$reason,$payment,$memo):$base;}
            catch (DomainException $e) {if ($e->getMessage()!=='wallet_promotion_amount_out_of_range') throw $e;continue;}
            $fact=$candidate===null?null:achbotWalletPromotionQualified($candidate,$payment);
            if ($fact!==null) {$offers[$key]=$fact;unset($remaining[$key]);}
        }
    }
    if (!$offers) return [];
    $first=reset($offers);
    foreach ($offers as $offer) if ($offer!==$first)
        return ['wallet_bonus_choices'=>array_filter($offers,static fn($fact)=>$fact!==null)];
    return $first===null?[]:['wallet_bonus'=>$first];
}
function achbotWalletPromotionValidateFact(array $fact,int $ruleId,string $mode): void {
    if (($fact['version']??null)!==1 || ($fact['rule_id']??null)!==$ruleId ||
        !is_string($fact['revision']??null) || !preg_match('/^[a-f0-9]{64}$/D',$fact['revision']) ||
        ($fact['mode']??null)!==$mode ||
        !is_int($fact['principal']??null) || !is_int($fact['bonus']??null) || $fact['bonus']<=0 ||
        !is_array($fact['terms']??null) || ($fact['terms']['mode']??null)!==$fact['mode'] ||
        $fact['principal']<0)
        throw new RuntimeException('wallet_promotion_fact_conflict');
    try {$selected=achbotBenefitPatternOriginalSelection($fact['terms'],['price'=>$fact['principal']],$fact['pattern']??null);}
    catch (InvalidArgumentException|TypeError $e) {throw new RuntimeException('wallet_promotion_fact_conflict',0,$e);}
    $historyValue=achbotBenefitPatternHistory($fact['terms']['config']??[])===null?null:$selected['value'];
    if (achbotWalletPromotionAmount($fact['terms'],$fact['principal'],$historyValue)!==$fact['bonus'])
        throw new RuntimeException('wallet_promotion_fact_conflict');
    $payment=$fact['payment']??null;
    if ($payment!==null && ($mode!=='topup'||!is_array($payment)||
        !is_string($payment['method']??null)||!array_key_exists('network',$payment)||
        (!is_string($payment['network'])&&$payment['network']!==null)||
        achbotSelectedPaymentMethodFacts($payment['method'],$payment['network'])!==$payment))
        throw new RuntimeException('wallet_promotion_payment_fact_conflict');
    $config=$fact['terms']['config'];
    $condition=$config['transaction_conditions']??null;
    if ($condition!==null) achbotCommercialConditionValidate($condition,'topup');
    if (achbotPromotionConfigNeedsPayment($config)!==($payment!==null) ||
        ($condition!==null&&achbotCommercialConditionFact($condition,['price'=>$fact['principal'],'_payment'=>$payment])!==true) ||
        achbotBenefitCandidatePaymentFact($config,['price'=>$fact['principal'],'_payment'=>$payment],$mode)!==true)
        throw new RuntimeException('wallet_promotion_payment_fact_conflict');
}
function achbotWalletPromotionFact(array $row): array {
    $fact=json_decode((string)$row['wallet_facts'],true,512,JSON_THROW_ON_ERROR);
    if (!is_array($fact)) throw new RuntimeException('wallet_promotion_fact_conflict');
    achbotWalletPromotionValidateFact($fact,(int)$row['discount_id'],$row['wallet_pay_id']===null?'gift':'topup');
    if (isset($row['userid'])) {
        if (array_key_exists('award_key',$row)) achbotDiscountVerifyAward($fact,(int)$row['userid'],$row,match($row['state']) {
            'held'=>['reserved','earned'],'consumed'=>['earned'],'released'=>['released'],
            default=>throw new RuntimeException('wallet_promotion_state_conflict')
        });
        else achbotBenefitAwardKey($fact,(int)$row['userid']);
    }
    return $fact;
}
function achbotWalletPromotionHoldLocked(mysqli $db,int $uid,int $ownerRow,array $fact,?int $payId,?int $messageId): array {
    if (($payId===null)===($messageId===null) || ($payId===null)!==($fact['mode']==='gift') ||
        $uid<=0 || $ownerRow<=0 || ($payId!==null && $payId<=0) || ($messageId!==null && $messageId<=0))
        throw new LogicException('wallet_promotion_source_invalid');
    $key=achbotBenefitAwardKey($fact,$uid);
    if ($key!==null&&!achbotBenefitAwardAvailable($db,$fact,$uid,true))
        throw new DomainException('discount_wallet_topup_quote_changed');
    $q=achbotProviderStatement($db,"INSERT INTO discount_redemptions(discount_id,userid,state,held_at,wallet_pay_id,gift_message_id,wallet_owner_row_id,wallet_facts,award_key,award_state)
        VALUES (?,?,'held',NOW(6),?,?,?,?,?,?)",'iiiiisss',[$fact['rule_id'],$uid,$payId,$messageId,$ownerRow,json_encode($fact,JSON_THROW_ON_ERROR),$key,$key===null?null:'reserved']);
    $id=(int)$q->insert_id;$n=$q->affected_rows;$q->close();
    if ($id<=0 || $n!==1) throw new RuntimeException('wallet_promotion_hold_write');
    return achbotProviderRow($db,'SELECT * FROM discount_redemptions WHERE id=? FOR UPDATE','i',[$id]);
}

/** Re-read the rule BEFORE its claim to maintain the existing quota lock
 * ordering. The owner and (when applicable) original invoice are locked. */
function achbotWalletPromotionReadLocked(mysqli $db,int $uid,array $owner,string $source,int $id): ?array {
    $column=match($source){'gift'=>'gift_message_id','topup'=>'wallet_pay_id',default=>throw new LogicException('wallet_promotion_source_invalid')};
    $where=$column.'=?'.($source==='gift'?' AND wallet_owner_row_id=?':'');
    $types=$source==='gift'?'ii':'i';$args=$source==='gift'?[$id,$owner['id']]:[$id];
    // The current owner row serializes claims for this source. Do not take
    // a missing-key gap lock before locking the quota owner.
    $locator=achbotProviderRow($db,"SELECT discount_id FROM discount_redemptions WHERE $where",$types,$args);
    if ($locator===null) return null;
    $rule=achbotPromotionAdminRule($db,(int)$locator['discount_id'],$source,true);
    $row=achbotProviderRow($db,"SELECT * FROM discount_redemptions WHERE $where FOR UPDATE",$types,$args);
    if (!$rule || !$row || (int)$row['discount_id']!==(int)$rule['id'] ||
        (int)$row['userid']!==$uid || (int)$row['wallet_owner_row_id']!==$owner['id'])
        throw new RuntimeException('wallet_promotion_owner_conflict');
    return [$rule,$row,achbotWalletPromotionFact($row)];
}

/** Grant one exact, already-held entitlement. A paid principal can remain
 * committed with a held bonus if the current signed balance cannot fit it. */
function achbotWalletPromotionCreditLocked(mysqli $db,array $rule,array $row,array $fact,array $owner,int $actor,int $primary): array {
    $uid=(int)$row['userid'];$id=(int)$row['id'];$bonus=$fact['bonus'];
    $kind=$fact['mode']==='gift'?'wallet_gift':'wallet_topup_bonus';
    if ($row['state']==='released') return ['status'=>'released','bonus'=>$bonus];
    if ($row['state']==='consumed') {
        $entry=achbotWalletFindEntryLocked($db,$owner['id'],$uid,$kind,(string)$id,0,$bonus);
        if (!$entry || $entry['id']!==(int)$row['wallet_entry_id']) throw new RuntimeException('wallet_promotion_credit_conflict');
        return ['status'=>'credited','bonus'=>$bonus,'entry'=>$entry];
    }
    if ($row['state']!=='held' || $row['wallet_entry_id']!==null) throw new RuntimeException('wallet_promotion_state_conflict');
    // The top-up caller already proved its original principal. Earned
    // identity remains claimed even when the separate credit must recover.
    achbotDiscountAwardStateLocked($db,$row,$fact,$uid,'earned');
    // Read after principal/other movement in this same transaction.
    $owner=achbotWalletLockOwnerLocked($db,$uid);
    if ($bonus>2147483647-$owner['wallet']) {
        if ($fact['mode']==='gift') throw new DomainException('wallet_promotion_balance_overflow');
        return ['status'=>'pending','bonus'=>$bonus];
    }
    $entry=achbotWalletApplyLocked($db,$uid,$kind,(string)$id,0,$bonus,$actor);
    if ($entry['replayed']) throw new RuntimeException('wallet_promotion_orphan_credit');
    achbotDiscountMoveCapacityLocked($db,$rule,'consumed');
    $q=achbotProviderStatement($db,"UPDATE discount_redemptions SET state='consumed',consumed_at=NOW(6),wallet_entry_id=?
        WHERE id=? AND state='held' AND wallet_entry_id IS NULL",'ii',[$entry['id'],$id]);
    $n=$q->affected_rows;$q->close();
    if ($n!==1) throw new RuntimeException('wallet_promotion_credit_link');
    achbotWalletReportStageLocked($db,$entry['id'],$primary);
    $notify=$fact['mode']==='gift' || achbotProviderRow($db,"SELECT id FROM payment_attempts WHERE pay_row_id=? AND wallet_funding_result='wallet_only'",'i',[$row['wallet_pay_id']]);
    if ($notify && $fact['mode']==='topup') {
        // If the original customer credit notice is still pending, its
        // existing outbox delivery renders the recovered bonus too.
        // Owner locking serializes this check with that notice's claim.
        $notice=achbotProviderRow($db,"SELECT state FROM payment_followup_intents
            WHERE pay_row_id=? AND stage='wallet_credit' AND role='customer' AND kind='send'
            AND recipient=? FOR UPDATE",'is',[(int)$row['wallet_pay_id'],(string)$uid]);
        $notify=($notice['state']??null)!=='pending';
    }
    if ($notify) {
        $e=achbotWalletReportEntryLocked($db,$entry['id']);
        $context=achbotWalletReportContextLocked($db,$e);
        achbotFollowupStoreLocked($db,null,null,'wallet_movement','customer','send',(string)$uid,null,$context['fingerprint'],[
            'text'=>achbotMessageHtml($fact['mode']==='gift'?'wallet_promotion.gift_success':'wallet_promotion.topup_bonus_recovered',[
                'bonus'=>number_format($bonus),'balance'=>number_format($entry['after'])]),
            'keys'=>json_encode(['inline_keyboard'=>[[['text'=>achbotMessage('legacy_buttons.back_button'),'callback_data'=>'myInfo']]]],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE),
            'mode'=>'HTML'],$entry['id']);
    }
    return ['status'=>'credited','bonus'=>$bonus,'entry'=>$entry];
}

/** Trusted Telegram route supplies the authenticated chat message identity.
 * Replays verify original code/owner/ledger; no new qualification decision. */
function achbotWalletGiftRedeemLocked(mysqli $db,int $uid,int $messageId,string $code,int $now,int $primary): array {
    $code=trim($code);
    if (!preg_match('/^[A-Za-z0-9_]{1,100}$/D',$code) || $messageId<=0 || $primary<=0)
        throw new DomainException('discount_not_found');
    achbotDiscountRequireStorage($db);
    $owner=achbotWalletLockOwnerLocked($db,$uid);
    $old=achbotWalletPromotionReadLocked($db,$uid,$owner,'gift',$messageId);
    if ($old) {
        [$rule,$row,$fact]=$old;
        if (strcasecmp($code,$fact['terms']['code'])!==0 || $row['state']!=='consumed')
            throw new RuntimeException('wallet_gift_replay_conflict');
        return achbotWalletPromotionCreditLocked($db,$rule,$row,$fact,$owner,0,$primary);
    }
    $q=achbotProviderStatement($db,"SELECT * FROM discounts WHERE hash_id=? AND rule_mode IN ('coupon','gift') AND archived_at IS NULL
        ORDER BY id LIMIT 2 FOR UPDATE",'s',[$code]);
    $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    if (count($rows)!==1 || $rows[0]['rule_mode']!=='gift') throw new DomainException('discount_not_found');
    $rule=$rows[0];
    $fact=achbotWalletPromotionEvaluateLocked($db,$rule,$uid,0,$now,$reason);
    if (!$fact) throw new DomainException($reason??'discount_not_found');
    $row=achbotWalletPromotionHoldLocked($db,$uid,$owner['id'],$fact,null,$messageId);
    return achbotWalletPromotionCreditLocked($db,$rule,$row,$fact,$owner,0,$primary);
}

/** The source is the actual original top-up draft. No quota for preview. */
function achbotWalletTopupAdmitLocked(mysqli $db,array $pay,int $now,string $method,?string $network): void {
    if ($pay['type']!=='INCREASE_WALLET') throw new LogicException('wallet_promotion_source_invalid');
    $uid=(int)$pay['user_id'];$id=(int)$pay['id'];
    $owner=achbotWalletLockOwnerLocked($db,$uid);
    $context=json_decode((string)$pay['checkout_draft_context'],true,512,JSON_THROW_ON_ERROR);
    if (!is_array($context)) throw new DomainException('checkout_draft_unavailable');
    $payment=achbotPromotionPaymentChoiceLocked($db,$method,$network);
    $offers=achbotWalletTopupDraftOffers($pay);
    $shown=$offers===null?achbotWalletTopupDraftFact($pay):($offers[achbotPaymentChoiceKey($payment)]??null);
    $fact=achbotWalletPromotionChooseLocked($db,$uid,(int)$pay['price'],$now,$payment);
    if ($shown!==$fact) throw new DomainException('discount_wallet_topup_quote_changed');
    if ($offers!==null) {
        // Resolve the unissued alternatives atomically before issuing the
        // original invoice and claiming allowance; no unrelated quote
        // data becomes part of the receipt fingerprint.
        unset($context['wallet_bonus_choices']);
        if ($fact!==null) $context['wallet_bonus']=$fact;
        $s=achbotProviderStatement($db,'UPDATE pays SET checkout_draft_context=? WHERE id=?','si',[
            json_encode($context,JSON_THROW_ON_ERROR),$id]);
        $n=$s->affected_rows;$s->close();
        if ($n!==1) throw new RuntimeException('wallet_promotion_quote_selection_write');
    }
    if ($fact!==null) achbotWalletPromotionHoldLocked($db,$uid,$owner['id'],$fact,$id,null);
}
function achbotWalletTopupReleaseLocked(mysqli $db,array $pay,string $reason): void {
    if ($pay['type']!=='INCREASE_WALLET') return;
    $uid=(int)$pay['user_id'];$owner=achbotWalletLockOwnerLocked($db,$uid);
    $claim=achbotWalletPromotionReadLocked($db,$uid,$owner,'topup',(int)$pay['id']);
    if (!$claim) {
        if (achbotWalletTopupDraftFact($pay)!==null) throw new RuntimeException('wallet_promotion_original_claim_missing');
        return;
    }
    [, $row,$fact]=$claim;
    if ($fact!==achbotWalletTopupDraftFact($pay)) throw new RuntimeException('wallet_promotion_original_quote_conflict');
    if ($row['state']==='released') return;
    if ($row['state']!=='held' || $row['wallet_entry_id']!==null || $row['award_state']==='earned') throw new RuntimeException('wallet_promotion_release_conflict');
    $q=achbotProviderStatement($db,"UPDATE discount_redemptions SET state='released',released_at=NOW(6),terminal_reason=?,award_state=IF(award_key IS NULL,NULL,'released')
        WHERE id=? AND state='held'",'si',[$reason,(int)$row['id']]);
    $n=$q->affected_rows;$q->close();
    if ($n!==1) throw new RuntimeException('wallet_promotion_release_write');
}
/** Settlement/recovery MUST first verify the original paid principal. */
function achbotWalletTopupSettleLocked(mysqli $db,array $pay,array $principal,int $primary): ?array {
    if ($pay['type']!=='INCREASE_WALLET') return null;
    $uid=(int)$pay['user_id'];$owner=achbotWalletLockOwnerLocked($db,$uid);
    $claim=achbotWalletPromotionReadLocked($db,$uid,$owner,'topup',(int)$pay['id']);
    $shown=achbotWalletTopupDraftFact($pay);
    if (!$claim) {
        if ($shown!==null) throw new RuntimeException('wallet_promotion_original_claim_missing');
        return null;
    }
    [$rule,$row,$fact]=$claim;
    if ($shown!==$fact) throw new RuntimeException('wallet_promotion_original_quote_conflict');
    $entry=achbotWalletFindEntryLocked($db,$owner['id'],$uid,'payment_credit',(string)$pay['id'],0,(int)$pay['price']);
    if (!$entry || $entry['id']!==$principal['id'] || $fact['principal']!==(int)$pay['price'])
        throw new RuntimeException('wallet_promotion_principal_conflict');
    $a=achbotProviderRow($db,'SELECT wallet_credit_entry_id,service_operation_id FROM payment_attempts WHERE pay_row_id=? FOR UPDATE','i',[(int)$pay['id']]);
    if (!$a || (int)$a['wallet_credit_entry_id']!==$entry['id'] || $a['service_operation_id']!==null)
        throw new RuntimeException('wallet_promotion_principal_link');
    return achbotWalletPromotionCreditLocked($db,$rule,$row,$fact,$owner,$entry['actor'],$primary);
}

function achbotWalletTopupValidateDraftOffer(array $fact,int $principal): void {
    if (($fact['principal']??null)!==$principal || !is_int($fact['rule_id']??null) || $fact['rule_id']<=0)
        throw new RuntimeException('wallet_promotion_draft_fact_invalid');
    achbotWalletPromotionValidateFact($fact,$fact['rule_id'],'topup');
}
/** Unissued alternatives are never an issued award. A selected fact is
 * stored in the existing wallet_bonus field and the original held claim. */
function achbotWalletTopupDraftOffers(array $pay): ?array {
    if (($pay['type']??null)!=='INCREASE_WALLET') return null;
    $context=json_decode((string)($pay['checkout_draft_context']??''),true);
    if (!is_array($context)||!array_key_exists('wallet_bonus_choices',$context)) return null;
    $offers=$context['wallet_bonus_choices'];
    if (array_key_exists('wallet_bonus',$context)||!is_array($offers)||!$offers)
        throw new RuntimeException('wallet_promotion_draft_choices_invalid');
    $choices=achbotReceiptPromotionChoices();
    foreach ($offers as $key=>$fact) {
        if (!isset($choices[$key])||!is_array($fact)||
            (isset($fact['payment'])&&$fact['payment']!==$choices[$key]))
            throw new RuntimeException('wallet_promotion_draft_choices_invalid');
        achbotWalletTopupValidateDraftOffer($fact,(int)$pay['price']);
        achbotBenefitAwardKey($fact,(int)$pay['user_id']);
    }
    return $offers;
}
/** Read a draft's immutable advertised bonus, if any. */
function achbotWalletTopupDraftFact(array $pay): ?array {
    if (($pay['type']??null)!=='INCREASE_WALLET') return null;
    $context=json_decode((string)($pay['checkout_draft_context']??''),true);
    if (!is_array($context) || !array_key_exists('wallet_bonus',$context)) return null;
    $fact=$context['wallet_bonus'];
    if (!is_array($fact)) throw new RuntimeException('wallet_promotion_draft_fact_invalid');
    achbotWalletTopupValidateDraftOffer($fact,(int)$pay['price']);
    achbotBenefitAwardKey($fact,(int)$pay['user_id']);
    return $fact;
}
/** The actual original pinned receipt must be the advertised choice.
 * Method identity is independent of later provider configuration. */
function achbotWalletTopupVerifyMethod(array $fact,array $attempt): void {
    if (isset($fact['payment']) && achbotOriginalReceiptMethodFacts($attempt)!==$fact['payment'])
        throw new RuntimeException('wallet_promotion_original_method_conflict');
}
function achbotWalletTopupMethodOffersText(array $pay,array $available,?string $selected=null,?array $onlyTags=null): string {
    $offers=achbotWalletTopupDraftOffers($pay);
    if ($offers===null) return '';
    $lines=[];
    foreach (achbotCheckoutMenuMethods() as $method=>$def) {
        if (!isset($available[$method])) continue;
        foreach ($def['choices'] as $tag=>$meta) {
            if (($selected!==null && $selected!==$tag)||($onlyTags!==null && !in_array($tag,$onlyTags,true))||
                ($meta['network']!==null&&!in_array($meta['network'],$available[$method],true))) continue;
            $choice=achbotSelectedPaymentMethodFacts($method,$meta['network']);
            if ($choice===null) continue;
            $fact=$offers[achbotPaymentChoiceKey($choice)]??null;
            if ($fact===null) continue;
            $lines[]=achbotMessageHtml('wallet_promotion.topup_method_offer',[
                'method'=>($meta['label'])(),'bonus'=>number_format($fact['bonus']),
                'total'=>number_format($fact['principal']+$fact['bonus'])]);
        }
    }
    if (!$lines) return '';
    return achbotMessageHtml('wallet_promotion.topup_method_offers')."\n".implode("\n",$lines)."\n".achbotMessage('wallet_promotion.topup_terms');
}
function achbotWalletTopupQuoteText(array $pay): string {
    $fact=achbotWalletTopupDraftFact($pay);
    if ($fact===null) return '';
    return achbotMessageHtml('wallet_promotion.topup_quote',[
        'principal'=>number_format($fact['principal']),'bonus'=>number_format($fact['bonus']),
        'total'=>number_format($fact['principal']+$fact['bonus'])])."\n".achbotMessage('wallet_promotion.topup_terms');
}

/* The caller verifies the original paid receipt in the same transaction.
 * Return financial facts independently of the Telegram presentation. */
function achbotWalletTopupResultLocked(mysqli $db,array $pay): ?array {
    $uid=(int)$pay['user_id'];$owner=achbotWalletLockOwnerLocked($db,$uid);
    $claim=achbotWalletPromotionReadLocked($db,$uid,$owner,'topup',(int)$pay['id']);
    if (($claim[2]??null)!==achbotWalletTopupDraftFact($pay))
        throw new RuntimeException('wallet_promotion_original_quote_conflict');
    if (!$claim) return null;
    [, $row,$fact]=$claim;
    $result=['state'=>$row['state'],'principal'=>$fact['principal'],'bonus'=>$fact['bonus']];
    if (in_array($row['state'],['released','held'],true)) {
        if ($row['wallet_entry_id']!==null) throw new RuntimeException('wallet_promotion_credit_conflict');
        return $result;
    }
    if ($row['state']!=='consumed') throw new RuntimeException('wallet_promotion_state_conflict');
    $entry=achbotWalletFindEntryLocked($db,$owner['id'],$uid,'wallet_topup_bonus',(string)$row['id'],0,$fact['bonus']);
    if (!$entry || $entry['id']!==(int)$row['wallet_entry_id']) throw new RuntimeException('wallet_promotion_credit_conflict');
    return $result+['balance'=>$entry['after']];
}
function achbotWalletTopupResultText(array $result): string {
    $principal=number_format($result['principal']);$bonus=number_format($result['bonus']);
    if ($result['state']==='released') return achbotMessageHtml('wallet_promotion.topup_released',['principal'=>$principal]);
    if ($result['state']==='held') return achbotMessageHtml('wallet_promotion.topup_pending',['principal'=>$principal,'bonus'=>$bonus]);
    return achbotMessageHtml('wallet_promotion.topup_credited',['principal'=>$principal,'bonus'=>$bonus,
        'total'=>number_format($result['principal']+$result['bonus']),'balance'=>number_format($result['balance'])]);
}
function achbotWalletTopupResultTextLocked(mysqli $db,array $pay): ?string {
    $result=achbotWalletTopupResultLocked($db,$pay);
    return $result===null?null:achbotWalletTopupResultText($result);
}

/** Use the existing local payment maintenance tick. Only already verified
 * principal can unlock a pending promotional credit; no provider replay. */
function achbotWalletTopupRecoverBatch(mysqli $db,int $primary,int $limit): int {
    if ($primary<=0 || $limit<=0) return 0;
    $limit=min($limit,100);$done=0;
    $q=achbotProviderStatement($db,"SELECT r.wallet_pay_id,r.userid FROM discount_redemptions r
        JOIN payment_attempts a ON a.pay_row_id=r.wallet_pay_id
        JOIN users u ON u.id=r.wallet_owner_row_id AND u.userid=r.userid
        WHERE r.state='held' AND a.wallet_funding_result='wallet_only' AND a.wallet_credit_entry_id IS NOT NULL
          AND CAST(JSON_VALUE(r.wallet_facts,'$.bonus') AS SIGNED)<=2147483647-u.wallet
        ORDER BY r.id LIMIT $limit",'',[]);
    $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    foreach ($rows as $row) {
        try {
            if (!$db->begin_transaction()) throw new RuntimeException('wallet_bonus_recovery_begin');
            $e=achbotReceiptCreditEvidenceLocked($db,(int)$row['wallet_pay_id'],(int)$row['userid']);
            $r=achbotWalletTopupSettleLocked($db,$e['pay'],$e['entry'],$primary);
            if (!$db->commit()) throw new RuntimeException('wallet_bonus_recovery_commit');
            if (($r['status']??null)==='credited') ++$done;
        } catch (Throwable $e) {
            try {$db->rollback();} catch (Throwable $ignored) {}
            error_log('achbot_wallet_bonus_recovery_deferred pay_id='.$row['wallet_pay_id'].' class='.get_class($e));
        }
    }
    return $done;
}
