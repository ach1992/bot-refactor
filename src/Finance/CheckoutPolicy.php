<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PaymentPolicyFacts.php';
require_once __DIR__.'/ReceiptMethods.php';
require_once __DIR__.'/PaymentLifecycle.php';

/** A source registration is the only place a method can acquire checkout
 * capabilities. Policy controls access, not the underlying availability. */
function achbotMethodPolicyDefault(string $method): array {
    if (achbotCheckoutMethodDefinition($method)===null)
        throw new InvalidArgumentException('payment_policy_unknown_method');
    return ['first_admission_constraints'=>[],
        'access'=>[achbotMethodPolicyPath('ordinary_access',achbotMethodPolicyLeaf('everyone'))],
        'global_requirements'=>[]];
}
/** Explicit source defaults for a genuinely unconfigured installation.
 * This does not parse or infer any legacy policy representation. */
function achbotMethodPolicyDefaultDocument(): array {
    $methods=[];
    foreach (array_keys(achbotCheckoutMethodRegistry()) as $method)
        $methods[$method]=achbotMethodPolicyDefault($method);
    return ['version'=>1,'methods'=>$methods];
}
function achbotMethodPolicyLegacyKeys(): array {
    return ['gatewayAudience','gatewayRules','gatewayRuleExemptUsers',
        'gatewayMaxAmountToman','gatewayAmountMode','gatewayPhoneAssurance'];
}
function achbotMethodPolicyCurrent(array $states,int $now): array {
    $keys=array_keys(achbotCheckoutMethodRegistry());
    $defs=achbotMethodPolicyDefinitions($now);
    if (array_key_exists('gatewayPaymentPolicies',$states)) {
        if (array_intersect(achbotMethodPolicyLegacyKeys(),array_keys($states)))
            throw new InvalidArgumentException('payment_policy_mixed_documents');
        return achbotMethodPolicyDocument($states['gatewayPaymentPolicies'],$keys,$defs);
    }
    if (array_intersect(achbotMethodPolicyLegacyKeys(),array_keys($states)))
        throw new InvalidArgumentException('payment_policy_migration_required');
    return achbotMethodPolicyDefaultDocument();
}
/** Current settings and actor facts belong to this transaction snapshot;
 * all method projections share the same clock and memoized facts. */
function achbotCheckoutPolicySnapshotLocked(mysqli $db,int $actor,string $type,int $amount,array $states,int $now): ?array {
    $route=achbotMethodPolicyRoute($type);
    if ($route===null || $amount<=0) return null;
    $context=achbotMethodPolicyContext($db,$actor,$amount,$route,$now,true);
    if ($context===null) return null;
    try {$document=achbotMethodPolicyCurrent($states,$now);}
    catch (InvalidArgumentException $error) {
        return ['invalid'=>$error->getMessage()];
    }
    return ['type'=>$type,'states'=>$states,'context'=>$context,
        'document'=>$document,'definitions'=>achbotMethodPolicyDefinitions($now)];
}
/** Flag and route capability are mandatory and cannot be granted by an
 * alternative policy path. Merchant/network availability is checked by
 * the actual adapter in the same issuance transaction. */
function achbotCheckoutPolicyDecision(?array $snapshot,string $method): array {
    if ($snapshot===null) return achbotMethodPolicyDecision('DENY','checkout_identity_or_context');
    if (isset($snapshot['invalid'])) return achbotMethodPolicyDecision('DEFERRED','payment_policy_invalid');
    $definition=achbotCheckoutMethodDefinition($method);
    $type=$snapshot['type'];
    $flag=achbotPayUxMethodFlag($method,$type);
    if ($definition===null || ($type==='INCREASE_WALLET' && !$definition['topup']) ||
        $flag===null || ($snapshot['states'][$flag]??null)!=='on')
        return achbotMethodPolicyDecision('DENY','checkout_method_disabled');
    $policy=$snapshot['document']['methods'][$method];
    $decision=achbotMethodPolicyEvaluate($policy,$snapshot['definitions'],$snapshot['context']);
    $decision=achbotMethodPolicyOrderActions($policy,$snapshot['definitions'],$snapshot['context'],$decision);
    $decision['fingerprint']=achbotMethodPolicyFingerprint($policy);
    return $decision;
}
function achbotCheckoutPolicyDecisionLocked(mysqli $db,int $actor,string $type,int $amount,array $states,string $method,int $now): array {
    return achbotCheckoutPolicyDecision(achbotCheckoutPolicySnapshotLocked($db,$actor,$type,$amount,$states,$now),$method);
}
function achbotCheckoutPolicyRequireAllowed(array $decision): void {
    if ($decision['status']==='ALLOW') return;
    if ($decision['status']==='NEEDS_ACTION' && achbotCheckoutPolicyPhoneAction($decision)!==null)
        throw new DomainException('checkout_phone_required');
    throw new DomainException('checkout_method_unavailable');
}
/** Existing customer transport supports one own-Contact flow. An Iranian
 * Contact satisfies both phone modes; the source-ranked action reflects
 * whether a less demanding proof can satisfy the policy. No charge on proof receipt.
 * Other proof kinds need their own registered transport before shipping. */
function achbotCheckoutPolicyPhoneAction(array $decision): ?array {
    if ($decision['status']!=='NEEDS_ACTION') return null;
    foreach ($decision['actions'] as $action)
        if ($action['kind']==='phone') return $action;
    return null;
}
function achbotCheckoutPolicyPhoneState(array $decision): array {
    $action=achbotCheckoutPolicyPhoneAction($decision);
    return ['status'=>$action!==null?'needed':($decision['status']==='ALLOW'?'satisfied':'unavailable'),
        'mode'=>$action['args']['mode']??'off',
        'fingerprint'=>achbotMethodPolicyFingerprint([$decision['fingerprint']??null,$action['id']??null])];
}
