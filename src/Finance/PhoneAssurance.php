<?php
declare(strict_types=1);

if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PaymentLifecycle.php';
require_once __DIR__.'/../Customers/Audience.php';
require_once __DIR__.'/../Customers/PhoneIdentity.php';

function achbotPhoneModes(): array {
    return ['off','mobile','iran_mobile'];
}
function achbotPhoneModeLabel(string $mode): string {
    return match($mode) {
        'off'=>achbotMessage('phone_admin.mode_off'),
        'mobile'=>achbotMessage('phone_admin.mode_mobile'),
        'iran_mobile'=>achbotMessage('phone_admin.mode_iran_mobile'),
        default=>throw new InvalidArgumentException('phone_mode_invalid')
    };
}
function achbotPhoneAssuranceDefault(): array {
    return ['mode'=>'off','exemption'=>null,'exempt_users'=>[]];
}

/** One versioned settings owner, independent of gateway-access exemptions.
 * A missing document/method is the unconfigured OFF default, not a fallback
 * to any legacy global gate. Explicit malformed documents are diagnosed. */
function achbotPhoneAssuranceDecode(mixed $raw,int $now): array {
    if (!is_array($raw) || count($raw)!==2 || ($raw['version']??null)!==1 ||
        !is_array($raw['methods']??null))
        throw new InvalidArgumentException('phone_policy_document');
    $methods=[];
    foreach ($raw['methods'] as $method=>$policy) {
        if (!is_string($method) || !array_key_exists($method,achbotPayUxAudienceMethods()) ||
            !is_array($policy) || count($policy)!==3 ||
            !in_array($policy['mode']??null,achbotPhoneModes(),true) ||
            !array_key_exists('exemption',$policy) ||
            !is_array($policy['exempt_users']??null) ||
            !array_is_list($policy['exempt_users']))
            throw new InvalidArgumentException('phone_policy_method');
        $ids=$policy['exempt_users'];
        if ($ids && achbotAudienceIds($ids)!==$ids)
            throw new InvalidArgumentException('phone_policy_exempt_ids');
        $exemption=$policy['exemption'];
        if ($exemption!==null) {
            if (!is_array($exemption)) throw new InvalidArgumentException('phone_policy_expression');
            // Validation is the actual shared compiler, not a parallel DSL.
            achbotAudienceCompile($exemption,$now);
        }
        $methods[$method]=['mode'=>$policy['mode'],'exemption'=>$exemption,'exempt_users'=>$ids];
    }
    return ['version'=>1,'methods'=>$methods];
}
function achbotPhoneAssuranceDocument(array $states,int $now): array {
    return array_key_exists('gatewayPhoneAssurance',$states)
        ?achbotPhoneAssuranceDecode($states['gatewayPhoneAssurance'],$now)
        :['version'=>1,'methods'=>[]];
}
function achbotPhoneAssurancePolicy(array $states,string $method,int $now): array {
    if (!array_key_exists($method,achbotPayUxAudienceMethods()))
        throw new InvalidArgumentException('phone_policy_unknown_method');
    return achbotPhoneAssuranceDocument($states,$now)['methods'][$method]??achbotPhoneAssuranceDefault();
}
function achbotPhoneAssuranceFingerprint(array $policy): string {
    return hash('sha256',json_encode($policy,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE));
}

/** Caller holds the current actor and settings lock in the existing first
 * admission transaction. Call only after normal eligibility succeeded.
 * No use of the amount alternative or gateway-access exemption here. */
function achbotPhoneAssuranceDecisionLocked(mysqli $db,int $actor,array $states,string $method,int $now): array {
    $policy=achbotPhoneAssurancePolicy($states,$method,$now);
    $result=['mode'=>$policy['mode'],'fingerprint'=>achbotPhoneAssuranceFingerprint($policy),'status'=>'off'];
    if ($policy['mode']==='off') return $result;
    $s=achbotProviderStatement($db,'SELECT * FROM users FORCE INDEX (idx_users_userid_v1) WHERE userid=? LIMIT 2 FOR UPDATE','i',[$actor]);
    $users=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
    if (count($users)!==1 || $actor<=0) throw new DomainException('phone_identity_unavailable');
    $user=$users[0];
    if (in_array($actor,$policy['exempt_users'],true) ||
        ($policy['exemption']!==null && achbotAudienceMatches($db,$actor,$policy['exemption'],$now,true)))
        $result['status']='exempt';
    elseif (achbotPhoneIdentitySatisfies($user,$policy['mode'])) $result['status']='satisfied';
    else $result['status']='needed';
    return $result;
}
