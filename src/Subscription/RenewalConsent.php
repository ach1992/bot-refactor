<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** Current continuous opt-in is a local subscription-reference fact, not
 * evidence of a successful automatic renewal or the global bot setting.
 * Use UTC epoch microseconds, independent of database session time zone. */
function achbotRenewConsentAssignment(string $next): string {
    return match($next) {
        'on'=>"autoRenew='on',auto_renew_since_us=TIMESTAMPDIFF(MICROSECOND,'1970-01-01 00:00:00',UTC_TIMESTAMP(6)),auto_renew_start_known=1",
        'off'=>"autoRenew='off',auto_renew_since_us=NULL,auto_renew_start_known=0",
        default=>throw new InvalidArgumentException('renew_consent_state')
    };
}

/** The caller owns current actor authorization, the locked original order,
 * and the surrounding transaction. A transition and its evidence are one
 * write; the existing compare-and-set still controls the actual consent. */
function achbotRenewConsentToggleLocked(mysqli $db,int $id,int $owner,string $current): string {
    if (!in_array($current,['on','off'],true))
        throw new RuntimeException('renew_consent_state_unverified');
    $next=$current==='on'?'off':'on';
    $stmt=$db->prepare('UPDATE orders_list SET '.achbotRenewConsentAssignment($next).
        ' WHERE id=? AND userid=? AND autoRenew=? AND status=1');
    if (!$stmt) throw new RuntimeException('renew_consent_update_unconfirmed');
    try {
        $stmt->bind_param('iis',$id,$owner,$current);
        if (!$stmt->execute() || $stmt->affected_rows!==1)
            throw new RuntimeException('renew_consent_update_unconfirmed');
    } finally {$stmt->close();}
    return $next;
}

/** Only the recorded on/off flag on an active local reference is evidence.
 * A NULL or malformed legacy flag is not a proven opt-out. */
function achbotRenewConsentCurrentFact(array $order): ?bool {
    $status=$order['status']??null;
    if (in_array($status,[0,'0'],true)) return false;
    if (!in_array($status,[1,'1'],true)) return null;
    return match($order['autoRenew']??null) {'on'=>true,'off'=>false,default=>null};
}

/** Is consent provably uninterrupted from the requested instant?
 * The caller supplies the instant and observation clock in epoch us, and
 * must first establish current owner/reference and Native incarnation if
 * using this local fact for an exact-subscription incentive.
 * An upgrade baseline proves a lower bound, not the original enable time. */
function achbotRenewConsentContinuousFact(array $order,int $fromUs,int $nowUs): ?bool {
    if ($fromUs<=0 || $fromUs>$nowUs) return null;
    $current=achbotRenewConsentCurrentFact($order);
    if ($current!==true) return $current;
    $raw=$order['auto_renew_since_us']??null;
    if (!is_int($raw) && !(is_string($raw) && preg_match('/^[1-9][0-9]*$/D',$raw))) return null;
    $since=filter_var($raw,FILTER_VALIDATE_INT,['options'=>['min_range'=>1]]);
    if ($since===false || $since>$nowUs) return null;
    $known=$order['auto_renew_start_known']??null;
    if (!in_array($known,[0,1,'0','1'],true)) return null;
    if ($since<=$fromUs) return true;
    return (int)$known===1?false:null;
}
