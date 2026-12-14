<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PromotionRules.php';
require_once __DIR__.'/PromotionAdministration.php';

/** Service credit is independent of immediate price/unit benefits. Evaluate
 * it against the final payable and the original purchased dimensions, not
 * against incoming receipt value or extra units granted by a discount. */
function achbotServiceRewardBase(array $q): array {
    return array_replace($q,achbotPromotionOriginalQuoteUnits($q));
}
function achbotServiceRewardStackAllowed(array $q,array $terms,?array $priceFacts=null): bool {
    // A read-only simulation may have transient facts without persistent
    // IDs. Admission continues to validate the original sealed facts.
    return !($priceFacts??achbotDiscountQuoteFacts(['request'=>$q]))||($terms['config']['stack']??false)===true;
}
function achbotServiceRewardChooseLocked(mysqli $db,int $uid,array $q,array $plan,int $now,bool $automatic=false,?array $rules=null): ?array {
    $base=achbotServiceRewardBase($q);
    foreach ($rules??achbotPromotionCandidateRulesLocked($db,$base,$plan,$now,$automatic,'reward') as $rule) {
        $terms=achbotPromotionTerms($rule,$now);
        if ($terms===null||!achbotServiceRewardStackAllowed($q,$terms)) continue;
        $fact=achbotPromotionEvaluateLocked($db,$rule,$uid,$base,$plan,$now,$automatic);
        if ($fact!==null) return $fact;
    }
    return null;
}
/** Observe progress in the existing checkout without changing its price,
 * acquiring capacity, calling Native or inferring missing proof. An issued
 * promise is never replaced by a different current rule in this view. */
function achbotServiceRewardCheckoutProgress(mysqli $db,array $view): ?array {
    $pay=$view['pay'];$uid=(int)$pay['user_id'];$q=$view['quote'];$plan=$view['plan'];
    // Unselected method-specific prices/rewards are not one common basis.
    if (isset($view['context']['service_offers'])) return null;
    $promised=$view['context']['service_reward']??null;
    return achbotAudienceConsistent($db,false,static function()use($db,$uid,$q,$plan,$promised):?array {
        $now=time();$rules=achbotPromotionActiveCandidates($db,$now,'reward');
        if (!$rules) return null;
        $user=achbotProviderRow($db,'SELECT MIN(id) AS id,COUNT(*) AS n FROM users WHERE userid=?','i',[$uid]);
        if ((int)($user['n']??0)!==1) return null;
        if (($q['order_id']??0)>0) {
            $order=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=? AND userid=? AND status=1','ii',[$q['order_id'],$uid]);
            if ($order!==null) $q['_subject']=achbotServiceSubjectLocalContext($order,achbotServiceSubjectClock($db));
        }
        $base=achbotServiceRewardBase($q);usort($rules,'achbotPromotionPriorityCompare');$progress=null;
        foreach ($rules as $rule) {
            $terms=achbotPromotionTerms($rule,$now);
            if ($terms===null||!achbotServiceRewardStackAllowed($q,$terms)) continue;
            $reason=null;$unknown=false;$attr=null;$memo=null;$candidate=[];
            $fact=achbotPromotionEvaluate($db,$rule,$uid,$base,$plan,$now,false,false,(int)$user['id'],
                $reason,$unknown,$attr,false,null,$memo,$candidate);
            if ($unknown) return null;
            if ($fact!==null) {
                if ($promised===null||$fact['id']!==$promised['id']||$fact['revision']!==$promised['revision']) return null;
                return $candidate?:null;
            }
            if ($candidate&&$progress===null) $progress=$candidate;
        }
        return $promised===null?$progress:null;
    });
}
/** A stored promise is immutable. Recompute its amount/tier from the
 * original final price and retained original selection, never from live
 * policy or the Wallet balance at settlement. */
function achbotServiceRewardQuoteFact(array $q,int $uid,bool $automatic=false): ?array {
    if (!array_key_exists('service_reward',$q['policy']??[])) return null;
    $f=$q['policy']['service_reward'];
    if (!is_array($f)||!is_int($f['id']??null)||$f['id']<=0||
        !is_string($f['revision']??null)||!preg_match('/\A[a-f0-9]{64}\z/D',$f['revision'])||
        ($f['base']??null)!==$q['price']||($f['saving']??null)!==0||
        !is_int($f['reward']??null)||$f['reward']<=0||
        !is_array($f['terms']??null)||($f['terms']['mode']??null)!=='reward'||
        ($f['route']??null)!==achbotPromotionRoute($q,$automatic)||!is_array($f['segments']??null))
        throw new RuntimeException('service_reward_original_fact');
    achbotAudienceFields($f,['id','revision','base','saving','reward','terms','route','segments'],['pattern','award']);
    $terms=$f['terms'];$c=$terms['config']??null;
    if (!is_array($c)||!in_array($f['route'],$c['routes']??[],true)||
        !is_int($terms['min']??null)||$q['price']<$terms['min']||
        !achbotServiceRewardStackAllowed($q,$terms))
        throw new RuntimeException('service_reward_original_terms');
    $base=achbotServiceRewardBase($q);
    $selected=achbotBenefitPatternOriginalSelection($terms,$base,$f['pattern']??null);
    if (achbotServiceRewardAmount($q,achbotBenefitPatternMoney($terms,$selected),
        ($c['reward_delivery']??null)==='per_item',$q['quantity'])!==$f['reward'])
        throw new RuntimeException('service_reward_original_amount');
    achbotBenefitAwardKey($f,$uid);
    $payment=$automatic?achbotSelectedPaymentMethodFacts('wallet',null):($q['_payment']??$q['policy']['service_payment']??null);
    if (isset($c['transaction_conditions'])&&
        achbotCommercialConditionFact($c['transaction_conditions'],array_replace($base,['_payment'=>$payment]))!==true)
        throw new RuntimeException('service_reward_original_condition');
    if (achbotBenefitCandidatePaymentFact($c,array_replace($base,['_payment'=>$payment]),'reward',$automatic)!==true)
        throw new RuntimeException('service_reward_original_method');
    return $f;
}
/** Revalidate only a displayed promise before admission. A stale promise
 * needs reselection, never silently issue changed economics. An absent
 * offer does not limit an otherwise valid ordinary operation. */
function achbotServiceRewardRevalidateLocked(mysqli $db,int $uid,array &$q,array $plan,bool $automatic=false): ?array {
    $f=achbotServiceRewardQuoteFact($q,$uid,$automatic);
    if ($f===null) return null;
    $rule=achbotPromotionAdminRule($db,$f['id'],'reward',true);
    if (!$rule) throw new DomainException('discount_quote_changed');
    $reason=null;$attribution=null;
    $actual=achbotPromotionEvaluateLocked($db,$rule,$uid,achbotServiceRewardBase($q),$plan,time(),$automatic,$reason,$attribution,true);
    if ($actual!==$f||!is_array($attribution)) throw new DomainException('discount_quote_changed');
    $q['policy']['promotion_audience'][]=$attribution;
    return $f;
}

/** NULL means not yet terminal; zero means terminal without an award.
 * Partial resolution is not promoted to a full-success history event.
 * The selected original tier, rate and cap stay pinned. */
function achbotServiceRewardEarnedAmount(array $op,array $quote,array $fact): ?int {
    $q=$quote['request'];
    if ($op['resolution_kind']!==null) {
        if (($fact['terms']['config']['reward_delivery']??null)!=='per_item'||$op['kind']!=='BUY'||
            $op['resolution_kind']!=='refunded') return 0;
        require_once __DIR__.'/../Services/ResolutionFacts.php';
        $shape=achbotServiceResolutionShape($op,$q);
        $selected=achbotBenefitPatternOriginalSelection($fact['terms'],achbotServiceRewardBase($q),$fact['pattern']??null);
        return achbotServiceRewardAmount($q,achbotBenefitPatternMoney($fact['terms'],$selected),true,$shape['retained']);
    }
    if ($op['stage']==='cancelled') return 0;
    if ($op['stage']!=='completed') return null;
    if ($op['refund_entry_id']!==null||(int)$op['cancelled_count']!==0||
        (int)$op['successful_at_us']<=0) throw new RuntimeException('service_reward_success_missing');
    return $fact['reward'];
}
/** Verify the retained prefix using the same authenticated original
 * delivery evidence as terminal resolution reports. No current order or
 * provider observation is needed; later delivery compaction is supported. */
function achbotServiceRewardPartialEvidenceLocked(mysqli $db,array $op,array $quote): void {
    require_once __DIR__.'/../Services/ResolutionFacts.php';
    require_once __DIR__.'/DeliveryRetention.php';
    $shape=achbotServiceResolutionMoneyLocked($db,$op,$quote);
    if ($shape['retained']<=0||$op['kind']!=='BUY'||$op['resolution_kind']!=='refunded')
        throw new RuntimeException('service_reward_partial_missing');
    $s=achbotProviderStatement($db,'SELECT * FROM payment_delivery_intents WHERE service_operation_id=? ORDER BY ordinal FOR UPDATE','i',[(int)$op['id']]);
    $lines=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
    if (count($lines)!==$shape['retained']) throw new RuntimeException('service_reward_partial_lines');
    foreach ($lines as $i=>$d) achbotServiceDeliveryHistoricalEvidenceLocked($db,$op,$quote,$d,$i+1,false);
}
/** The existing journal amount is the reserved maximum until terminal
 * outcome; for an explicit partial award it becomes the exact earned
 * amount in the SAME terminal transaction. The sealed quote always
 * preserves the original advertised maximum and its rule/revision.
 * A NULL cadence key still has unique operation+rule. */
function achbotServiceRewardClaimLocked(mysqli $db,array $op,array $quote,bool $finalizing=false): ?array {
    $uid=(int)$op['userid'];$automatic=$op['command_kind']==='automatic_renewal';
    $f=achbotServiceRewardQuoteFact($quote['request'],$uid,$automatic);
    if ($f===null) return null;
    $rule=achbotPromotionAdminRule($db,$f['id'],'reward',true);
    $r=achbotProviderRow($db,'SELECT * FROM discount_redemptions WHERE discount_id=? AND service_operation_id=? FOR UPDATE',
        'ii',[$f['id'],(int)$op['id']]);
    if (!$rule||!$r||(int)$r['userid']!==$uid||!in_array($r['state'],['held','consumed','released'],true)||
        ($r['state']==='consumed')!==($r['wallet_entry_id']!==null))
        throw new RuntimeException('service_reward_original_claim');
    $earned=$finalizing?null:achbotServiceRewardEarnedAmount($op,$quote,$f);
    $amount=$earned>0?$earned:$f['reward'];
    $states=match($r['state']) {
        'consumed'=>['earned'],
        'released'=>['released'],
        'held'=>$earned>0?['earned']:['reserved']
    };
    if ((int)$r['service_reward_toman']!==$amount ||
        ($r['state']==='consumed'&&($finalizing||!($earned>0))) ||
        (!$finalizing&&(($earned===0&&$r['state']!=='released')||
            ($earned!==0&&$r['state']==='released'))))
        throw new RuntimeException('service_reward_original_state');
    achbotDiscountVerifyAward($f,$uid,$r,$states);
    return [$rule,$r,$f];
}
/** Called by both normal completion paths and terminal resolution in
 * their owning transaction. Never post a credit or perform transport.
 * Full success is committed immediately after this transition. */
function achbotServiceRewardFinalizeLocked(mysqli $db,array $op,array $quote,bool $earned): void {
    $claim=achbotServiceRewardClaimLocked($db,$op,$quote,true);
    if ($claim===null) return;
    [, $r,$f]=$claim;$uid=(int)$op['userid'];
    $amount=$earned?$f['reward']:achbotServiceRewardEarnedAmount($op,$quote,$f);
    if ($amount>0) {
        if ($r['state']!=='held') throw new RuntimeException('service_reward_original_state');
        if (!$earned) achbotServiceRewardPartialEvidenceLocked($db,$op,$quote);
        achbotDiscountAwardStateLocked($db,$r,$f,$uid,'earned');
        if ($amount!==$f['reward']) {
            $s=achbotProviderStatement($db,"UPDATE discount_redemptions SET service_reward_toman=? WHERE id=? AND state='held' AND service_reward_toman=?",
                'iii',[$amount,(int)$r['id'],$f['reward']]);
            $n=$s->affected_rows;$s->close();
            if ($n!==1) throw new RuntimeException('service_reward_partial_amount_write');
        }
        return;
    }
    if ($r['state']==='released') return;
    if ($r['state']!=='held'||$r['award_state']==='earned') throw new RuntimeException('service_reward_release_conflict');
    $s=achbotProviderStatement($db,"UPDATE discount_redemptions SET state='released',released_at=NOW(6),
        terminal_reason='service_unsuccessful',award_state=IF(award_key IS NULL,NULL,'released')
        WHERE id=? AND state='held'",'i',[(int)$r['id']]);
    $n=$s->affected_rows;$s->close();
    if ($n!==1) throw new RuntimeException('service_reward_release_write');
}

/** Verify the original service and exact debit/refund in the same
 * transaction as posting. No live Native calls or service replay. */
function achbotServiceRewardSuccessLocked(mysqli $db,array $op,array $quote,array $owner,array $fact): int {
    $amount=achbotServiceRewardEarnedAmount($op,$quote,$fact);
    if (!($amount>0)||(int)$op['user_row_id']!==$owner['id']||
        !in_array($op['command_kind'],['checkout','automatic_renewal'],true))
        throw new RuntimeException('service_reward_success_missing');
    achbotServiceVerifyFundingLocked($db,$op,$owner);
    if ((int)$op['price_toman']!==$fact['base']) throw new RuntimeException('service_reward_original_amount');
    if ($op['resolution_kind']!==null) achbotServiceRewardPartialEvidenceLocked($db,$op,$quote);
    require_once __DIR__.'/ServiceReports.php';
    $funding=achbotServiceReportFundingLocked($db,$op,$quote);
    if ($op['command_kind']==='checkout'&&$funding['receipt']===null) {
        $pay=achbotProviderRow($db,'SELECT state FROM pays WHERE checkout_operation_id=? FOR UPDATE','i',[(int)$op['id']]);
        if (($pay['state']??null)!=='paid_with_wallet') throw new RuntimeException('service_reward_original_funding');
    }
    $q=$quote['request'];$actual=$funding['receipt']===null?achbotSelectedPaymentMethodFacts('wallet',null):
        achbotOriginalReceiptMethodFacts($funding['receipt']['attempt']);
    $pin=$q['policy']['service_payment']??null;
    if ($pin!==null&&$pin!==$actual) throw new RuntimeException('service_reward_original_method');
    if (achbotServiceRewardQuoteFact(array_replace($q,['_payment'=>$actual]),(int)$op['userid'],
        $op['command_kind']==='automatic_renewal')!==$fact)
        throw new RuntimeException('service_reward_original_fact');
    return $amount;
}
/** Independent local settlement. It owns the same Wallet lock, rule
 * quota, original journal and report outbox as top-up/gift credits. */
function achbotServiceRewardSettleLocked(mysqli $db,int $uid,int $id,int $primary): ?array {
    require_once __DIR__.'/WalletPromotions.php';
    [$op,$quote,$owner]=achbotServiceReadLocked($db,$uid,$id);
    $claim=achbotServiceRewardClaimLocked($db,$op,$quote);
    if ($claim===null) return null;
    [$rule,$row,$fact]=$claim;
    if ($row['state']==='released') return ['status'=>'released','bonus'=>$fact['reward']];
    if (achbotServiceRewardEarnedAmount($op,$quote,$fact)===null)
        return ['status'=>'reserved','bonus'=>$fact['reward']];
    $amount=achbotServiceRewardSuccessLocked($db,$op,$quote,$owner,$fact);
    $result=achbotWalletPromotionPostLocked($db,$rule,$row,$owner,$amount,'wallet_service_reward',0,$primary);
    if ($row['state']==='held'&&$result['status']==='credited') {
        $entry=$result['entry'];$e=achbotWalletReportEntryLocked($db,$entry['id']);
        $context=achbotWalletReportContextLocked($db,$e);
        achbotFollowupStoreLocked($db,null,null,'wallet_movement','customer','send',(string)$uid,null,$context['fingerprint'],[
            'text'=>achbotMessageHtml('wallet_promotion.service_reward_credited',[
                'bonus'=>number_format($amount),'balance'=>number_format($entry['after'])]),
            'keys'=>null,'mode'=>'HTML'],$entry['id']);
    }
    return $result;
}
/** Reproduce a verified deferred award observation from its immutable
 * original claim. This is not a promise of another credit. The observation
 * remains historically true if a later credit succeeds before delivery. */
function achbotServiceRewardPendingSourceLocked(mysqli $db,array $op,array $quote): ?array {
    $claim=achbotServiceRewardClaimLocked($db,$op,$quote);
    if ($claim===null) return null;
    [, $row,$fact]=$claim;
    if (!in_array($row['state'],['held','consumed'],true)||
        !((int)($amount=achbotServiceRewardEarnedAmount($op,$quote,$fact))>0)) return null;
    if (achbotServiceRewardSuccessLocked($db,$op,$quote,achbotWalletLockOwnerLocked($db,(int)$op['userid']),$fact)!==$amount)
        throw new RuntimeException('service_reward_notice_amount');
    $fingerprint=hash('sha256',achbotServiceJson(['service_reward_pending',(int)$op['id'],
        (int)$op['userid'],(int)$op['user_row_id'],$op['quote_sha256'],(int)$row['id'],$amount]));
    return ['fingerprint'=>$fingerprint,'state'=>$row['state'],'content'=>[
        'text'=>achbotMessageHtml('wallet_promotion.service_reward_pending',['bonus'=>number_format($amount)]),
        'keys'=>null,'mode'=>'HTML']];
}
function achbotServiceRewardNotifyDeferred(mysqli $db,int $uid,int $id): void {
    try {
        if (!$db->begin_transaction()) throw new RuntimeException('service_reward_notice_begin');
        [$op,$quote]=achbotServiceReadLocked($db,$uid,$id);
        $source=achbotServiceRewardPendingSourceLocked($db,$op,$quote);
        if ($source!==null&&$source['state']==='held') {
            require_once __DIR__.'/FollowupOutbox.php';
            $old=achbotProviderRow($db,"SELECT id FROM payment_followup_intents
                WHERE service_operation_id=? AND stage='service_reward_pending' AND role='service_customer'
                  AND recipient=? FOR UPDATE",'is',[$id,(string)$uid]);
            if ($old===null) achbotFollowupStoreLocked($db,null,$id,'service_reward_pending','service_customer',
                'send',(string)$uid,null,$source['fingerprint'],$source['content']);
        }
        if (!$db->commit()) throw new RuntimeException('service_reward_notice_commit');
    } catch (Throwable $e) {
        try {$db->rollback();} catch (Throwable $ignored) {}
        achbotDiagnosticEvent('achbot.finance.service_reward_notice_deferred',['service_operation_id'=>$id,'actor_id'=>$uid]+achbotDiagnosticLocalFailure($e),'warning');
    }
}
function achbotServiceRewardTrySettle(mysqli $db,int $uid,int $id,int $primary): ?array {
    try {
        if (!$db->begin_transaction()) throw new RuntimeException('service_reward_begin');
        $result=achbotServiceRewardSettleLocked($db,$uid,$id,$primary);
        if (!$db->commit()) throw new RuntimeException('service_reward_commit');
        if (($result['status']??null)==='pending') achbotServiceRewardNotifyDeferred($db,$uid,$id);
        return $result;
    } catch (Throwable $e) {
        try {$db->rollback();} catch (Throwable $ignored) {}
        achbotDiagnosticEvent('achbot.finance.service_reward_deferred',['service_operation_id'=>$id,'actor_id'=>$uid]+achbotDiagnosticLocalFailure($e),'error');
        achbotServiceRewardNotifyDeferred($db,$uid,$id);
        return null;
    }
}
/** Reuse the local payment maintenance tick. Unfunded, pending Native,
 * terminal unsuccessful and currently overflowing claims are not selected.
 * No repeat lifetime cap, extra scheduler, or synthetic service request. */
function achbotServiceRewardRecoverBatch(mysqli $db,int $primary,int $limit): int {
    if ($primary<=0||$limit<=0) return 0;
    $q=achbotProviderStatement($db,"SELECT r.id AS redemption_id,r.service_operation_id AS id,r.userid FROM discount_redemptions r
        JOIN discounts d ON d.id=r.discount_id AND d.rule_mode='reward'
        JOIN service_operations o ON o.id=r.service_operation_id
        JOIN users u ON u.id=o.user_row_id AND u.userid=r.userid
        WHERE r.state='held' AND r.service_reward_toman IS NOT NULL AND o.stage='completed'
          AND (o.successful_at_us IS NOT NULL AND o.resolution_kind IS NULL OR o.kind='BUY' AND o.resolution_kind='refunded')
          AND r.service_reward_toman<=2147483647-u.wallet
        ORDER BY r.recovery_order_at,r.id LIMIT ?",'i',[$limit]);
    $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();$done=0;
    foreach ($rows as $r) {
        try {
            achbotDiscountRecoveryAttempt($db,(int)$r['redemption_id']);
            if ((achbotServiceRewardTrySettle($db,(int)$r['userid'],(int)$r['id'],$primary)['status']??null)==='credited') ++$done;
        } catch (Throwable $e) {
            achbotDiagnosticEvent('achbot.finance.service_reward_recovery_deferred',['service_operation_id'=>(int)$r['id']]+achbotDiagnosticLocalFailure($e),'error');
        }
    }
    return $done;
}
