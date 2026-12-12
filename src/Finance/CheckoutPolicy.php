<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PaymentPolicyFacts.php';
require_once __DIR__.'/ReceiptMethods.php';
require_once __DIR__.'/PaymentLifecycle.php';

/** A source registration is the only place a method can acquire checkout
 * capabilities. Policy controls access, not the underlying availability. */
function achbotMethodPolicyDefault(string $method): array {
    $definition=achbotCheckoutMethodDefinition($method);
    if ($definition===null)
        throw new InvalidArgumentException('payment_policy_unknown_method');
    $initial=$definition['policy_default']??null;
    if (!in_array($initial,['everyone','nobody'],true))
        throw new LogicException('payment_policy_source_default');
    return ['mandatory'=>[],
        'access'=>[achbotMethodPolicyPath('ordinary_access',achbotMethodPolicyLeaf($initial))]];
}
/** The source registration declares the document revision in which its
 * key first became mandatory. Never change an existing key's introduction
 * revision. A missing method is valid ONLY in an exact earlier roster. */
function achbotMethodPolicyRegistryRevisions(): array {
    $revisions=[];
    foreach (achbotCheckoutMethodRegistry() as $method=>$definition) {
        $since=$definition['policy_since']??null;
        if (!is_int($since) || $since<1)
            throw new LogicException('payment_policy_source_revision');
        $revisions[$method]=$since;
    }
    return $revisions;
}
function achbotMethodPolicyRegistryVersion(): int {
    return max(achbotMethodPolicyRegistryRevisions());
}
/** Explicit source defaults for a genuinely unconfigured installation. */
function achbotMethodPolicyDefaultDocument(): array {
    $methods=[];
    foreach (array_keys(achbotCheckoutMethodRegistry()) as $method)
        $methods[$method]=achbotMethodPolicyDefault($method);
    return ['version'=>achbotMethodPolicyRegistryVersion(),'methods'=>$methods];
}
/** Validate the exact historical roster BEFORE expanding. Unknown version,
 * missing historical entries, unexpected keys or invalid existing policies
 * never receive defaults. Expansion is read-only; a subsequent explicit
 * editor Save or operator migration persists the current revision. */
function achbotMethodPolicyRegisteredDocument(mixed $raw,int $now): array {
    $revisions=achbotMethodPolicyRegistryRevisions();
    $version=is_array($raw)?($raw['version']??null):null;
    if (!is_int($version) || !in_array($version,$revisions,true))
        throw new InvalidArgumentException('payment_policy_methods');
    $roster=array_keys(array_filter($revisions,static fn($since)=>$since<=$version));
    $old=achbotMethodPolicyDocument($raw,$roster,achbotMethodPolicyDefinitions($now),$version);
    $methods=[];
    foreach ($revisions as $method=>$since)
        $methods[$method]=$since<=$version?$old['methods'][$method]:achbotMethodPolicyDefault($method);
    return ['version'=>max($revisions),'methods'=>$methods];
}
function achbotMethodPolicyLegacyKeys(): array {
    return ['gatewayAudience','gatewayRules','gatewayRuleExemptUsers',
        'gatewayMaxAmountToman','gatewayAmountMode','gatewayPhoneAssurance'];
}
/** The canonical/legacy documents and source-registered availability flags
 * are the payment policy's raw settings boundary. Other settings retain
 * their existing semantics; no global duplicate-key restriction in runtime. */
function achbotMethodPolicyDocumentKeys(): array {
    return array_merge(['gatewayPaymentPolicies'],achbotMethodPolicyLegacyKeys());
}
function achbotMethodPolicyAvailabilityKeys(): array {
    $keys=[];
    foreach (achbotCheckoutMethodRegistry() as $definition)
        foreach ($definition['flags'] as $key) $keys[$key]=true;
    return array_keys($keys);
}
function achbotMethodPolicyAmbiguities(array $inspection): array {
    if (!$inspection['duplicates']) return [];
    return array_intersect_key($inspection['duplicates'],array_fill_keys(
        array_merge(achbotMethodPolicyDocumentKeys(),achbotMethodPolicyAvailabilityKeys()),true));
}
function achbotMethodPolicyAssertUnambiguousDocument(array $ambiguities): void {
    if (array_intersect_key($ambiguities,array_fill_keys(achbotMethodPolicyDocumentKeys(),true)))
        throw new InvalidArgumentException('payment_policy_duplicate_json_key');
}
/** A read-only projection, never written back. Ambiguous policy data is
 * explicitly invalid (not absent/default); only an ambiguous availability
 * flag becomes unavailable. Unrelated settings, including original invoice
 * timing and recovery, remain readable. */
function achbotMethodPolicyProjectState(array $states,array $ambiguities): array {
    if (!$ambiguities) return $states;
    try {achbotMethodPolicyAssertUnambiguousDocument($ambiguities);}
    catch (InvalidArgumentException $error) {$states['gatewayPaymentPolicies']=null;}
    foreach (achbotMethodPolicyAvailabilityKeys() as $key)
        if (isset($ambiguities[$key])) $states[$key]=null;
    return $states;
}
function achbotMethodPolicyCurrent(array $states,int $now): array {
    if (array_key_exists('gatewayPaymentPolicies',$states)) {
        if (array_intersect(achbotMethodPolicyLegacyKeys(),array_keys($states)))
            throw new InvalidArgumentException('payment_policy_mixed_documents');
        return achbotMethodPolicyRegisteredDocument($states['gatewayPaymentPolicies'],$now);
    }
    if (array_intersect(achbotMethodPolicyLegacyKeys(),array_keys($states)))
        throw new InvalidArgumentException('payment_policy_migration_required');
    return achbotMethodPolicyDefaultDocument();
}
/** Current settings and actor facts belong to this transaction snapshot;
 * all method projections share the same clock and memoized facts. */
function achbotCheckoutPolicySnapshotLocked(mysqli $db,int $actor,string $type,int $amount,array $states,int $now): ?array {
    return achbotCheckoutPolicySnapshot($db,$actor,$type,$amount,$states,$now,true);
}
function achbotCheckoutPolicySnapshot(mysqli $db,int $actor,string $type,int $amount,array $states,int $now,bool $locked,
    ?array $observedUser=null,?array &$readMemo=null): ?array {
    if ($locked&&($observedUser!==null||$readMemo!==null)) throw new LogicException('payment_policy_observation_context');
    $route=achbotMethodPolicyRoute($type);
    if ($route===null || $amount<=0) return null;
    $context=achbotMethodPolicyContext($db,$actor,$amount,$route,$now,$locked,$observedUser);
    if ($context===null) return null;
    // The normalized policy is source-global within this read snapshot;
    // the actor, amount, route and their fact memo always remain local.
    if ($readMemo!==null&&array_key_exists('policy',$readMemo)) $policy=$readMemo['policy'];
    else {
        try {$policy=['document'=>achbotMethodPolicyCurrent($states,$now),'definitions'=>achbotMethodPolicyDefinitions($now)];}
        catch (InvalidArgumentException $error) {$policy=['invalid'=>$error->getMessage()];}
        if ($readMemo!==null) $readMemo['policy']=$policy;
    }
    if (isset($policy['invalid'])) return $policy;
    return ['type'=>$type,'states'=>$states,'context'=>$context]+$policy;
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
