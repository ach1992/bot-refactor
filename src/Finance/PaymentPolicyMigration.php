<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PaymentPolicyFacts.php';
require_once __DIR__.'/PhoneAssurance.php';

/** One-time conversion of installed policy configuration. This is not a
 * legacy runtime evaluator. Keep original settings until the caller has
 * validated the entire replacement and can commit it atomically.
 */
function achbotMethodPolicyLegacyKeys(): array {
    return ['gatewayAudience','gatewayRules','gatewayRuleExemptUsers',
        'gatewayMaxAmountToman','gatewayAmountMode','gatewayPhoneAssurance'];
}
/** Lift groups into the single payment tree; retain the actual leaf meaning
 * from the shared audience definition. */
function achbotMethodPolicyFromAudience(array $node): array {
    $kind=$node['kind'];
    if ($kind==='all' || $kind==='any')
        return achbotMethodPolicyGroup($kind,array_map('achbotMethodPolicyFromAudience',$node['conditions']));
    return $kind==='everyone'?achbotMethodPolicyLeaf('everyone'):
        achbotMethodPolicyLeaf('customer',$node);
}
function achbotMethodPolicyFromGatewayRule(array $rule): array {
    $inner=[];$known=[];
    if ($rule['registration_age_days']>0) $inner[]=achbotMethodPolicyFromAudience([
        'kind'=>'registered','operator'=>'at_least','days'=>$rule['registration_age_days']]);
    foreach ($rule['metrics'] as $metric=>$value) {
        if ($value['count']===0 && $value['days']===0) continue;
        $args=['metric'=>$metric,'operator'=>'at_least','count'=>max(1,$value['count']),
            'days'=>$value['days'],'direction'=>$value['direction']];
        $inner[]=achbotMethodPolicyLeaf('history_count',$args);
        // An installed OR rule required every configured history count
        // to be known. Encode that requirement as a normal fact comparison,
        // not a special legacy group or runtime exception.
        $known[]=achbotMethodPolicyLeaf('history_count',array_replace($args,['count'=>0]));
    }
    $category=achbotMethodPolicyFromAudience(achbotAudienceCategory($rule['category'],true));
    if (!$inner) return $category;
    $all=$rule['match_all']??true;
    $parts=[$category];
    if (!$all && count($inner)>1) array_push($parts,...$known);
    $parts[]=achbotMethodPolicyGroup($all?'all':'any',$inner);
    return achbotMethodPolicyGroup('all',$parts);
}
function achbotMethodPolicyFromLegacy(array $states,array $methodKeys,int $now): array {
    $definitions=achbotMethodPolicyDefinitions($now);
    if (array_key_exists('gatewayPaymentPolicies',$states)) {
        // Mixed policy ownership is not a legitimate migration result.
        if (array_intersect(achbotMethodPolicyLegacyKeys(),array_keys($states)))
            throw new InvalidArgumentException('payment_policy_mixed_documents');
        return achbotMethodPolicyDocument($states['gatewayPaymentPolicies'],$methodKeys,$definitions);
    }
    $rules=null;
    if (array_key_exists('gatewayRules',$states)) {
        $rules=achbotGatewayRulesDecode($states['gatewayRules']);
        if ($rules===null) throw new InvalidArgumentException('payment_policy_legacy_rules');
    }
    $exempt=achbotGatewayRuleExemptUsersDecode(array_key_exists('gatewayRuleExemptUsers',$states)
        ?$states['gatewayRuleExemptUsers']:[]);
    if ($exempt===null) throw new InvalidArgumentException('payment_policy_legacy_exemptions');
    $phone=achbotPhoneAssuranceDocument($states,$now)['methods'];
    $methods=[];
    foreach ($methodKeys as $method) {
        $mode=achbotGatewayAmountMode($states,$method);
        $limit=achbotGatewayAmountLimit($states,$method);
        if ($mode===null || $limit===null) throw new InvalidArgumentException('payment_policy_legacy_amount');
        $constraints=[];$paths=[];$requirements=[];
        if ($limit>0) {
            $amount=achbotMethodPolicyLeaf('amount',['operator'=>'at_most','amount'=>$limit]);
            if ($mode==='cap') $constraints[]=$amount;
            else $paths[]=achbotMethodPolicyPath('amount_alternative',$amount);
        }
        if (!empty($exempt[$method])) $paths[]=achbotMethodPolicyPath('access_exempt_users',
            achbotMethodPolicyFromAudience(['kind'=>'users','ids'=>$exempt[$method]]));
        if ($rules!==null && array_key_exists($method,$rules['methods'])) {
            foreach ($rules['methods'][$method] as $rule)
                $paths[]=achbotMethodPolicyPath('category_'.$rule['category'],
                    achbotMethodPolicyFromGatewayRule($rule),$rule['enabled']);
        } else {
            $audience=array_key_exists('gatewayAudience',$states)?$states['gatewayAudience']:[];
            if (!is_array($audience)) throw new InvalidArgumentException('payment_policy_legacy_audience');
            foreach ($audience as $key=>$unused)
                if (!is_string($key)) throw new InvalidArgumentException('payment_policy_legacy_audience');
            $category=array_key_exists($method,$audience)?$audience[$method]:'all';
            if (!is_string($category) || !array_key_exists($category,achbotPayUxAudienceModes()))
                throw new InvalidArgumentException('payment_policy_legacy_audience');
            $paths[]=achbotMethodPolicyPath('ordinary_access',$category==='off'
                ?achbotMethodPolicyLeaf('nobody'):achbotMethodPolicyFromAudience(achbotAudienceCategory($category,true)));
        }
        $p=$phone[$method]??achbotPhoneAssuranceDefault();
        if ($p['mode']!=='off' || $p['exempt_users'] || $p['exemption']!==null) {
            $alternatives=[];
            if ($p['exempt_users']) $alternatives[]=achbotMethodPolicyFromAudience(
                ['kind'=>'users','ids'=>$p['exempt_users']]);
            if ($p['exemption']!==null) $alternatives[]=achbotMethodPolicyFromAudience($p['exemption']);
            // OFF retains saved exemptions in a paused requirement path.
            // There is no active old mode to preserve: mobile is only a
            // draft choice, requiring a later explicit enable/save.
            $alternatives[]=achbotMethodPolicyLeaf('phone',['mode'=>$p['mode']==='off'?'mobile':$p['mode']]);
            $requirements[]=achbotMethodPolicyPath('phone_requirement',
                achbotMethodPolicyGroup('any',$alternatives),$p['mode']!=='off');
        }
        $methods[$method]=['first_admission_constraints'=>$constraints,'access'=>$paths,
            'global_requirements'=>$requirements];
    }
    return achbotMethodPolicyDocument(['version'=>1,'methods'=>$methods],$methodKeys,$definitions);
}
/** Pure settings transformation; persistence, size/capacity, verification
 * and rollback remain owned by the migration transaction. */
function achbotMethodPolicyMigratedStates(array $states,array $methodKeys,int $now): array {
    $document=achbotMethodPolicyFromLegacy($states,$methodKeys,$now);
    foreach (achbotMethodPolicyLegacyKeys() as $key) unset($states[$key]);
    $states['gatewayPaymentPolicies']=$document;
    return $states;
}
