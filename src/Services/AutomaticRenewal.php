<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Funding.php';
require_once __DIR__.'/Ownership.php';
require_once __DIR__.'/SubjectFacts.php';
require_once __DIR__.'/../Panel/ServiceLifecycle.php';
require_once __DIR__.'/../Purchase/AgentPricing.php';
require_once __DIR__.'/../Finance/PromotionRules.php';
require_once __DIR__.'/../Subscription/RenewalConsent.php';

/** Same existing cycle and discount policy; no payment invoice or second
 * renewal executor. The scheduler receives a durable service operation ID. */
function achbotServiceAutoRenewOrderEligible(?array $o,int $owner): bool {
    return $o!==null && (int)$o['userid']===$owner && (int)$o['status']===1 &&
        (int)$o['fileid']>0 &&
        $o['autoRenew']==='on' && $o['remark']!=='';
}
function achbotServiceAutoRenewAdmit(mysqli $db,int $orderId,int $userId,array $botState): array {
    if (($botState['renewAutoState']??'off')!=='on' || $orderId<=0 || $userId<=0)
        return ['status'=>'ineligible'];
    if ((int)(achbotProviderRow($db,'SELECT @@in_transaction AS tx')['tx']??1)!==0)
        throw new LogicException('service_auto_requires_autocommit');
    $lock=null;
    try {
        $initial=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=?','i',[$orderId]);
        if (!achbotServiceAutoRenewOrderEligible($initial,$userId)) return ['status'=>'ineligible'];
        $sid=(int)$initial['server_id'];
        if (!achbotServerCommerceAvailable($db,$sid,false)) return ['status'=>'server_renewal_disabled'];
        $adapter=achbotProviderDefinition(achbotProviderType($db,$sid));
        if (!isset($adapter['service_account_lock'],$adapter['service_subject_observe'],$adapter['service_auto_reserve']))
            return ['status'=>'ineligible'];
        $name=achbotPhysicalSessionLockName($db,($adapter['service_account_lock'])($db,$orderId));
        $held=achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS acquired','s',[$name]);
        if ((int)($held['acquired']??0)!==1) return ['status'=>'account_busy'];
        $lock=$name;
        $old=achbotProviderRow($db,"SELECT id,userid FROM service_operations
            WHERE command_kind='automatic_renewal' AND subject_order_id=?
                AND stage IN ('funded','prepared','dispatching','applied') ORDER BY id DESC LIMIT 1",'i',[$orderId]);
        if ($old) {
            if ((int)$old['userid']!==$userId) throw new RuntimeException('service_auto_cycle_owner');
            return ['status'=>'already_claimed','id'=>(int)$old['id']];
        }
        // All Native I/O happens before locking the owner's money.
        $live=($adapter['service_subject_observe'])($db,$orderId,$userId);
        if (!$live['success']) return ['status'=>($live['reason']??'')==='service_edit_account_busy'?'account_busy':'deferred',
            'reason'=>$live['reason']??'service_auto_observation_failed'];
        $thresholds=achbotAutoRenewThresholds($botState);
        if ($thresholds===null) throw new RuntimeException('service_auto_threshold_invalid');
        if (!achbotServiceLifecycle($live['observation'],time(),$thresholds)['renew']) return ['status'=>'ineligible'];

        // The provider's current expiry, not the stale local expiry, defines
        // the renewal cycle. A refunded cycle can be retried only after the
        // operator-disabled automatic renewal has been deliberately reenabled.
        $cycle=$orderId.':'.(int)($live['observation']['expire']??0);
        $old=achbotProviderRow($db,"SELECT id,userid,resolution_kind FROM service_operations
            WHERE command_kind='automatic_renewal' AND subject_order_id=? AND
                (command_ref=? OR command_ref LIKE CONCAT(?,':%')) ORDER BY id DESC LIMIT 1",'iss',[$orderId,$cycle,$cycle]);
        if ($old) {
            if ((int)$old['userid']!==$userId) throw new RuntimeException('service_auto_cycle_owner');
            if ($old['resolution_kind']!=='refunded') return ['status'=>'already_claimed','id'=>(int)$old['id']];
            $cycle.=':'.(int)$old['id'];
        }

        if (!$db->begin_transaction()) throw new RuntimeException('service_auto_begin');
        $owner=achbotWalletLockOwnerLocked($db,$userId);
        $o=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=? FOR UPDATE','i',[$orderId]);
        if (!achbotServiceAutoRenewOrderEligible($o,$userId) ||
            (int)$o['expire_date']!==(int)$initial['expire_date'] ||
            (int)$o['server_id']!==$sid || (int)$o['fileid']!==(int)$initial['fileid']) {
            $db->rollback();return ['status'=>'ineligible'];
        }
        $planId=(int)$o['fileid'];
        $p=achbotProviderRow($db,'SELECT * FROM server_plans WHERE id=? FOR UPDATE','i',[$planId]);
        $amount=achbotServiceNonnegative($p['price']??null);
        $days=achbotPlanUnit($p??[],'days');
        $volume=achbotPlanUnit($p??[],'volume',true);
        if (!$p || $amount===null || $amount<=0 || $amount>2147483647 ||
            $days===null || $volume===null) {
            $db->rollback();return ['status'=>'invalid_plan'];
        }
        require_once __DIR__.'/../Finance/PaymentLifecycle.php';
        $current=achbotPayUxCurrentStatesLocked($db);
        if ($current===null || achbotManagedServicePlan($db,$o,'RENEW',$current,true,true)===null) {
            $db->rollback();return ['status'=>'ineligible'];
        }
        // The sweep's settings snapshot only narrows preliminary work.
        // Admission uses the current settings row under the money/owner locks.
        $thresholds=achbotAutoRenewThresholds($current);
        if ($thresholds===null) throw new RuntimeException('service_auto_threshold_invalid');
        if (!achbotServiceLifecycle($live['observation'],time(),$thresholds)['renew']) {
            $db->rollback();return ['status'=>'ineligible'];
        }
        $u=achbotProviderRow($db,'SELECT is_agent,discount_percent FROM users WHERE id=? FOR UPDATE','i',[$owner['id']]);
        [$amount,$agent,$percent]=achbotAgencyPrice($u,$current,$planId,$sid,$amount);
        if ($agent && $percent===null) {$db->rollback();return ['status'=>'invalid_discount'];}
        $q=achbotServiceQuoteRequest(['kind'=>'RENEW','variant'=>'managed','price'=>$amount,
            'server_id'=>$sid,'plan_id'=>$planId,'order_id'=>$orderId,'quantity'=>1,
            'days'=>$days,'volume'=>$volume,'remark'=>$o['remark'],'uuid'=>(string)$o['uuid'],
            'policy'=>['automatic_renewal'=>['cycle'=>$cycle,'reference'=>'rn_'.bin2hex(random_bytes(16)),
                'wallet_before'=>$owner['wallet'],'wallet_after'=>$owner['wallet']-$amount,
                'thresholds'=>$thresholds]]]);
        $local=achbotServiceLocalTargetLocked($db,$userId,$q,true);
        if ($local['identity']!==$live['target'] || !achbotServiceSubjectOwnsLease($db,$lock)) {
            $db->rollback();return ['status'=>'deferred','reason'=>'service_auto_target_changed'];
        }
        achbotServiceSubjectContextLocked($db,$userId,$q,$local['identity'],['lease'=>$lock,'live'=>$live],true);
        $campaign=achbotPromotionChooseLocked($db,$userId,$q,$p,time(),true);
        if ($campaign!==null) {
            $q=achbotPromotionApplyCampaign($q,$campaign);
            $amount-=$campaign['saving'];$q['price']=$amount;
            $q['policy']['automatic_renewal']['wallet_after']=$owner['wallet']-$amount;
        }
        $facts=achbotPromotionRevalidateLocked($db,$userId,$q,$p,true);
        // Serialize against a concurrent cycle through the physical lease;
        // even if an earlier COMMIT reply was lost, never reissue/reprice.
        $old=achbotProviderRow($db,"SELECT id,userid FROM service_operations
            WHERE command_kind='automatic_renewal' AND command_ref=? FOR UPDATE",'s',[$cycle]);
        if ($old) {
            if ((int)$old['userid']!==$userId) throw new RuntimeException('service_auto_cycle_owner');
            $db->rollback();return ['status'=>'already_claimed','id'=>(int)$old['id']];
        }
        if (!achbotServiceWalletSufficient($owner['wallet'],$amount)) {
            // A real refused command records this committed disable event.
            // Do not consume the funded-cycle identity: a later deliberate
            // re-enable can renew the same subscription when balance suffices.
            $ref=$cycle.':'.$q['policy']['automatic_renewal']['reference'];
            $refusedQuote=$q;
            if ($campaign!==null) {
                // No quota is held for a refusal. Record the exact attempted
                // benefit as informational evidence, not an admitted grant.
                $refusedQuote['days']=$campaign['base_days'];$refusedQuote['volume']=$campaign['base_volume'];
                unset($refusedQuote['policy']['campaign']);
                $refusedQuote['policy']['promotion_refusal']=$campaign;
            }
            $refusal=achbotServiceIssueLocked($db,$userId,'automatic_renewal_refusal',$ref,$refusedQuote);
            achbotServiceCancelUnfundedLocked($db,$userId,$refusal);
            $s=achbotProviderStatement($db,"UPDATE service_operations SET failure_code='wallet_balance_insufficient'
                WHERE id=? AND stage='cancelled'",'i',[$refusal]);$n=$s->affected_rows;$s->close();
            if ($n!==1) throw new RuntimeException('service_auto_refusal_write');
            $s=achbotProviderStatement($db,'UPDATE orders_list SET '.achbotRenewConsentAssignment('off')." WHERE id=? AND userid=? AND autoRenew='on'",
                'ii',[$orderId,$userId]);$n=$s->affected_rows;$s->close();
            if ($n!==1) throw new RuntimeException('service_auto_disable_unconfirmed');
            [$refused,$original]=achbotServiceReadLocked($db,$userId,$refusal);
            require_once __DIR__.'/../Finance/ServiceReports.php';
            achbotServiceAutoRenewStageLowWalletLocked($db,$refused,$original);
            if (!$db->commit()) throw new RuntimeException('service_auto_disable_unconfirmed');
            return ['status'=>'insufficient_funds','user_id'=>$userId,'remark'=>$o['remark'],
                'amount'=>$amount,'wallet'=>$owner['wallet']];
        }
        require_once __DIR__.'/../Finance/ServiceRewards.php';
        $reward=achbotServiceRewardChooseLocked($db,$userId,$q,$p,time(),true);
        if ($reward!==null) {
            $q['policy']['service_reward']=$reward;
            $facts[]=achbotServiceRewardRevalidateLocked($db,$userId,$q,$p,true);
        }
        $id=achbotServiceIssueLocked($db,$userId,'automatic_renewal',$cycle,$q);
        achbotDiscountHoldLocked($db,$id,$userId,$facts);
        if (achbotServiceFundLocked($db,$userId,$id)!=='funded')
            throw new RuntimeException('service_auto_funding_refused');
        [$op,$quote]=achbotServiceReadLocked($db,$userId,$id);
        // Reserve the real account in this same commit. A second alias can
        // neither charge itself nor start a competing native renewal.
        ($adapter['service_auto_reserve'])($db,$op,$quote,$live);
        if (!$db->commit()) throw new RuntimeException('service_auto_commit_unconfirmed');
        return ['status'=>'funded','id'=>$id];
    } catch (Throwable $e) {
        try {$db->rollback();} catch (Throwable $ignored) {}
        $reason=$e instanceof DomainException || ($e instanceof RuntimeException &&
            preg_match('/^(?:service|provider|pg)_[a-z0-9_]+$/D',$e->getMessage()))?
            $e->getMessage():'service_auto_local_failed';
        achbotDiagnosticEvent('achbot.service.auto_renewal',['order_id'=>$orderId,'reason'=>$reason,
            'class'=>get_class($e)],'error');
        return ['status'=>'deferred','reason'=>$reason];
    } finally {
        if ($lock!==null) {
            try {$s=achbotProviderStatement($db,'SELECT RELEASE_LOCK(?)','s',[$lock]);$s->close();}
            catch (Throwable $ignored) {}
        }
    }
}
