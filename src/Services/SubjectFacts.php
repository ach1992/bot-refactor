<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Panel/ServiceLifecycle.php';
require_once __DIR__.'/../Subscription/RenewalConsent.php';
require_once __DIR__.'/../Database/Lock.php';

/** An observation belongs to the exact owned local reference and the
 * authenticated Native incarnation, never to an arbitrary username. */
function achbotServiceSubjectReference(array $order): array {
    return ['order_id'=>(int)$order['id'],'userid'=>(int)$order['userid'],
        'server_id'=>(int)$order['server_id'],'plan_id'=>(int)$order['fileid'],
        'status'=>(int)$order['status'],'remark'=>$order['remark'],
        'uuid'=>(string)$order['uuid'],'expire_date'=>(int)$order['expire_date']];
}
function achbotServiceSubjectTargetDigest(array $target): string {
    return hash('sha256',json_encode($target,JSON_THROW_ON_ERROR|JSON_UNESCAPED_SLASHES|JSON_UNESCAPED_UNICODE));
}
function achbotServiceSubjectClock(mysqli $db): int {
    $row=achbotProviderRow($db,"SELECT TIMESTAMPDIFF(MICROSECOND,'1970-01-01 00:00:00',UTC_TIMESTAMP(6)) AS now_us");
    $now=filter_var($row['now_us']??null,FILTER_VALIDATE_INT,['options'=>['min_range'=>1]]);
    if ($now===false) throw new RuntimeException('service_subject_clock');
    return $now;
}
function achbotServiceSubjectOwnsLease(mysqli $db,string $lease): bool {
    return (int)(achbotProviderRow($db,'SELECT IS_USED_LOCK(?)=CONNECTION_ID() AS owned','s',[$lease])['owned']??0)===1;
}
function achbotServiceSubjectRelease(mysqli $db,?array $handle): void {
    if ($handle===null) return;
    try {$s=achbotProviderStatement($db,'SELECT RELEASE_LOCK(?)','s',[$handle['lease']]);$s->close();}
    catch (Throwable $ignored) {}
}

/** First renewal admission may collect optional history evidence. Failure
 * to observe is unknown, not a new restriction on ordinary checkout.
 * Never acquire this lease or perform Native I/O under a money lock. */
function achbotServiceSubjectObserve(mysqli $db,int $uid,int $orderId): ?array {
    if ($uid<=0 || $orderId<=0) return null;
    if ((int)(achbotProviderRow($db,'SELECT @@in_transaction AS tx')['tx']??1)!==0)
        throw new LogicException('service_subject_requires_autocommit');
    $handle=null;$retained=false;
    try {
        $o=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=? AND userid=?','ii',[$orderId,$uid]);
        if (!$o || (int)$o['status']!==1) return null;
        $adapter=achbotProviderDefinition(achbotProviderType($db,(int)$o['server_id']));
        if (!isset($adapter['service_account_lock'],$adapter['service_subject_observe'])) return null;
        $lease=achbotPhysicalSessionLockName($db,($adapter['service_account_lock'])($db,$orderId));
        if ((int)(achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS acquired','s',[$lease])['acquired']??0)!==1) return null;
        $handle=['lease'=>$lease];
        $live=($adapter['service_subject_observe'])($db,$orderId,$uid);
        if (($live['success']??false)!==true ||
            ($live['reference']??null)!==achbotServiceSubjectReference($o) ||
            ($live['observation']['verified']??false)!==true) return null;
        $handle['live']=$live;$retained=true;
        return $handle;
    } catch (Throwable $e) {
        achbotDiagnosticEvent('achbot.service.subject_observation',
            ['order_id'=>$orderId,'class'=>get_class($e)],'warning');
        return null;
    } finally {
        if (!$retained) achbotServiceSubjectRelease($db,$handle);
    }
}

/** Attach the smallest useful original proof while the caller owns the
 * exact order/target and the same session lease. Do not store remote raw
 * responses, URLs or credentials. The immutable original quote already
 * owns the target; its digest binds this observation to that target. */
function achbotServiceSubjectEvidenceLocked(mysqli $db,int $uid,array $q,array $target,?array $handle): ?array {
    if ($handle===null || ($q['order_id']??0)<=0) return null;
    $live=$handle['live']??[];
    if (($live['success']??false)!==true || ($live['target']??null)!==$target ||
        !achbotServiceSubjectOwnsLease($db,$handle['lease'])) return null;
    $o=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=? FOR UPDATE','i',[$q['order_id']]);
    if (!$o || (int)$o['userid']!==$uid || (int)$o['status']!==1 ||
        ($live['reference']??null)!==achbotServiceSubjectReference($o)) return null;
    $observed=$live['observed_at_us']??null;$now=achbotServiceSubjectClock($db);
    if (!is_int($observed) || $observed<=0 || $observed>$now ||
        ($live['observation']['verified']??false)!==true) return null;
    $since=filter_var($o['auto_renew_since_us']??null,FILTER_VALIDATE_INT,['options'=>['min_range'=>1]]);
    $on=achbotRenewConsentCurrentFact($o);
    $known=in_array($o['auto_renew_start_known']??null,[1,'1'],true);
    return ['version'=>1,'userid'=>$uid,'order_id'=>$q['order_id'],
        'target_sha256'=>achbotServiceSubjectTargetDigest($target),
        'observed_at_us'=>$observed,'admitted_at_us'=>$now,
        'observation'=>$live['observation'],
        'consent'=>['status'=>1,'autoRenew'=>$on===true?'on':($on===false?'off':null),
            'auto_renew_since_us'=>$on===true && $since!==false && $since<=$now?$since:null,
            'auto_renew_start_known'=>$known?1:0]];
}

/** Historical readers use the sealed original, not today's subscription.
 * No missing/invalid measurement establishes a positive or negative fact. */
function achbotServiceSubjectFacts(array $quote,int $uid): ?array {
    $q=$quote['request']??[];$target=$quote['target']??null;
    $e=$q['policy']['subject_evidence']??null;
    if (!is_array($e) || ($e['version']??null)!==1 || ($e['userid']??null)!==$uid ||
        ($q['order_id']??0)<=0 || ($e['order_id']??null)!==$q['order_id'] ||
        !is_array($target) || !is_string($e['target_sha256']??null) ||
        !hash_equals($e['target_sha256'],achbotServiceSubjectTargetDigest($target)) ||
        !is_int($e['observed_at_us']??null) || $e['observed_at_us']<=0 ||
        !is_int($e['admitted_at_us']??null) || $e['admitted_at_us']<$e['observed_at_us'] ||
        !is_array($e['observation']??null) || ($e['observation']['verified']??false)!==true ||
        !is_array($e['consent']??null)) return null;
    return ['entitlement'=>achbotServiceEntitlementFacts($e['observation'],intdiv($e['admitted_at_us'],1000000)),
        'consent'=>$e['consent'],'observed_at_us'=>$e['observed_at_us'],'admitted_at_us'=>$e['admitted_at_us']];
}
