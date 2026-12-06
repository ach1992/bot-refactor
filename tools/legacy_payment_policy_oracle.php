<?php
declare(strict_types=1);

/**
 * Test-only original-source comparison oracle, from main
 * 70f35741f4ebdc6bd817a1f2140d2c769ca9d98b.
 * Legacy predicate semantics are preserved for migration regression,
 * never loaded by checkout, settings writers, or packaged runtime.
 */
require_once __DIR__.'/../src/Finance/PaymentLifecycle.php';
require_once __DIR__.'/../src/Finance/PhoneAssurance.php';

function achbotGatewayRuleMatchesUser(mysqli $db,int $userId,array $rule,
                                      array $user,bool $final,int $now): bool {
    $category=$rule['category'];
    if (!$rule['enabled']) return false;
    $conditions=[];
    if ($rule['registration_age_days']>0) {
        $raw=(string)($user['date']??'');
        $date=preg_match('/\A[1-9][0-9]*\z/D',$raw)===1
            ? filter_var($raw,FILTER_VALIDATE_INT,
                ['options'=>['min_range'=>1,'max_range'=>$now]]) : false;
        // Missing/invalid age never satisfies that condition. In OR mode,
        // independently verified history may still satisfy another condition.
        $conditions[]=($date!==false &&
            $now-$date >= $rule['registration_age_days']*86400);
    }
    if ($category!=='all' &&
        !achbotAudienceMatches($db,$userId,achbotAudienceCategory($category,true),$now,$final)) return false;
    foreach ($rule['metrics'] as $key=>$value) {
        if ($value['count']===0 && $value['days']===0) continue;
        $found=achbotCustomerHistoryCount($db,$userId,$key,
            $value['days'],$value['direction'],$final,$now);
        $required=$value['count']===0?1:$value['count'];
        // An unknown current transaction count cannot be bypassed through OR.
        if ($found===null) return false;
        $conditions[]=($found >= $required);
    }
    if (!$conditions) return true; // Category-only rule, as before.
    return ($rule['match_all']??true)
        ? !in_array(false,$conditions,true)
        : in_array(true,$conditions,true);
}
/** Check a fully validated method policy using one unique current user. */
function achbotGatewayRulesAllow(mysqli $db,int $userId,array $rules,
                                 bool $final): bool {
    if (!$rules || $userId<=0) return false;
    $stmt=$db->prepare('SELECT id,is_agent,date FROM users'.
        ($final?' FORCE INDEX (idx_users_userid_v1)':'').
        ' WHERE userid=? LIMIT 2'.($final?' FOR UPDATE':''));
    if (!$stmt) throw new RuntimeException('rule_user_prepare');
    $stmt->bind_param('i',$userId);
    if (!$stmt->execute()) throw new RuntimeException('rule_user_read');
    $people=$stmt->get_result()->fetch_all(MYSQLI_ASSOC);$stmt->close();
    if (count($people)!==1) return false;
    $now=time();
    foreach ($rules as $rule) {
        if (achbotGatewayRuleMatchesUser($db,$userId,$rule,$people[0],$final,$now))
            return true;
    }
    return false;
}

/** A shared snapshot is supplied only by a caller owning the current
 * settings lock when $final is true; never pass request state for admission.
 * $amountFallback is an independently satisfied, positive invoice threshold
 * from the locked checkout decision, not permission to skip policy or identity
 * validation. No category/history query is required for that alternative. */
function achbotPayUxAudienceAllowedInState(mysqli $db,string $method,int $userId,array $states,
    bool $final=false,?string $subjectType=null,bool $amountFallback=false): bool {
    if ($userId<=0 || !array_key_exists($method,achbotPayUxAudienceMethods())) return false;
    try {
        // Gateway availability is independent from the audience rule.
        // Only a final financial authorization requires persisted flags;
        // preview/menu checks remain presentation-only.
        if ($final || $amountFallback) {
            $primaryFlag=achbotPayUxMethodFlag($method,$subjectType);
            if ($primaryFlag===null || ($states[$primaryFlag]??null)!=='on')
                return false;
        }
        // New rule documents are versioned and strictly validated. A missing
        // method retains its exact legacy audience policy.
        $rules=null;
        if (array_key_exists('gatewayRules',$states)) {
            $rules=achbotGatewayRulesDecode($states['gatewayRules']);
            if ($rules===null) return false;
        }
        $exempt=achbotGatewayRuleExemptUsersDecode(
            array_key_exists('gatewayRuleExemptUsers',$states)
                ? $states['gatewayRuleExemptUsers'] : []);
        if ($exempt===null) return false;
        $hasRulePolicy=$rules!==null && array_key_exists($method,$rules['methods']);
        // An amount alternative may bypass an ordinary negative audience
        // decision (including off/empty rules), not malformed policy.
        if (!$hasRulePolicy) {
            $configured=array_key_exists('gatewayAudience',$states)?$states['gatewayAudience']:[];
            if (!is_array($configured)) return false;
            // Associative JSON decoding also accepts lists and numeric
            // object keys. Neither is a per-method map; do not let an
            // absent method in a malformed map default to unrestricted.
            foreach ($configured as $key=>$ignored)
                if (!is_string($key)) return false;
            $mode=array_key_exists($method,$configured)?$configured[$method]:'all';
            if (!is_string($mode) || !array_key_exists($mode,achbotPayUxAudienceModes()))
                return false;
        }
        if ($amountFallback || in_array($userId,$exempt[$method]??[],true)) {
            // Neither explicit alternative grants an ambiguous/nonexistent
            // customer access or revives a disabled gateway flag.
            $stmt=$db->prepare('SELECT id FROM users'.
                ($final?' FORCE INDEX (idx_users_userid_v1)':'').
                ' WHERE userid=? LIMIT 2'.($final?' FOR UPDATE':''));
            if (!$stmt) throw new RuntimeException('audience_alternative_identity_prepare');
            $stmt->bind_param('i',$userId);
            if (!$stmt->execute()) throw new RuntimeException('audience_alternative_identity_read');
            $people=$stmt->get_result()->fetch_all(MYSQLI_ASSOC);$stmt->close();
            return count($people)===1;
        }
        if ($hasRulePolicy)
            return achbotGatewayRulesAllow($db,$userId,
                $rules['methods'][$method],$final);
        if ($mode==='off') return false;
        if ($mode==='all') return true;
        require_once __DIR__.'/../src/Customers/Audience.php';
        return achbotAudienceMatches($db,$userId,achbotAudienceCategory($mode,true),time(),$final);
    } catch (Throwable $error) {
        error_log('achbot_gateway_audience_guard_deferred method='.$method.
            ' code='.(int)$error->getCode().' class='.get_class($error));
        return false;
    }
}

/** One amount + audience decision for method display and first admission.
 * Cap mode is AND (zero means unlimited for the eligible audience).
 * Fallback mode is OR (zero means the alternative is absent); either way
 * the real enabled flag and a valid policy are mandatory. Use the final
 * original Toman amount, not individual items or merchant-side adjustments.
 * A hosted original-link reopen historically rechecks current audience/flag,
 * not the hard cap; it may also satisfy the current amount alternative. */
function achbotCheckoutMethodAllowedLocked(mysqli $db,string $method,int $actor,array $states,
    string $type,int $price,bool $originalAttempt=false): bool {
    $mode=achbotGatewayAmountMode($states,$method);
    if ($price<0 || $mode===null) return false;
    if ($mode==='cap' && $originalAttempt)
        return achbotPayUxAudienceAllowedInState($db,$method,$actor,$states,true,$type);
    $limit=achbotGatewayAmountLimit($states,$method);
    if ($limit===null) return false;
    if ($mode==='cap' && $limit>0 && $price>$limit) return false;
    $alternative=$mode==='fallback' && $limit>0 && $price>0 && $price<=$limit;
    return achbotPayUxAudienceAllowedInState($db,$method,$actor,$states,true,$type,$alternative);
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
