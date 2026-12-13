<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/ReceiptMethods.php';

/** One vocabulary for payment method and incoming network scope. Registry
 * keys, not translated labels, are the stable authored identities. The
 * existing invoice/proof owners validate an original before projecting it.
 * This module neither performs payment nor changes method availability. */
function achbotSelectedPaymentMethodFacts(string $method,?string $network): ?array {
    $def=achbotCheckoutMethodDefinition($method);
    if ($def===null) return null;
    foreach ($def['choices'] as $choice) {
        if (($choice['network']??null)!==$network) continue;
        return ['method'=>$method,'network'=>$network,
            'network_known'=>$network!==null || empty($def['receipt']['incoming_network_unobserved'])];
    }
    return null;
}
function achbotPaymentChoiceKey(array $fact): string {
    return $fact['method'].':'.($fact['network']??'');
}
/** Available registry identities, independent of live eligibility. The
 * method selector still owns the actual enabled/configured choices. */
function achbotPromotionPaymentChoices(bool $receiptOnly): array {
    $out=[];
    foreach (achbotCheckoutMethodRegistry() as $method=>$def) {
        if ($receiptOnly && (empty($def['topup'])||!isset($def['receipt']))) continue;
        foreach ($def['choices'] as $choice) {
            $fact=achbotSelectedPaymentMethodFacts($method,$choice['network']);
            if ($fact!==null) $out[achbotPaymentChoiceKey($fact)]=$fact;
        }
    }
    return $out;
}
function achbotReceiptPromotionChoices(): array {return achbotPromotionPaymentChoices(true);}

/** Resolve a manual network only through the actual registered choice or
 * the configured single destination, never a guessed chain. */
function achbotPromotionPaymentChoiceLocked(mysqli $db,string $method,?string $network): array {
    $choice=achbotSelectedPaymentMethodFacts($method,$network);
    if ($choice===null && $network===null && achbotCreditMethodHas($method,'manual_quote')) {
        require_once __DIR__.'/ReceiptHelpers.php';
        $configured=achbotManualConfigurations($method,achbotPayUxCurrentDocumentLocked($db,'PAYMENT_KEYS')??[]);
        if (count($configured)===1) {
            $network=array_key_first($configured);
            $choice=achbotSelectedPaymentMethodFacts($method,$network===''?null:$network);
        }
    }
    if ($choice===null) throw new DomainException('manual_quote_unavailable');
    return $choice;
}
function achbotPaymentScopeOptions(string $field,bool $receiptOnly=true): array {
    if ($field==='origins' && !$receiptOnly) return [
        'direct'=>achbotMessage('payment.promotions.funding_direct'),
        'wallet'=>achbotMessage('payment.promotions.funding_wallet'),
        'automatic'=>achbotMessage('payment.promotions.funding_automatic'),
        'free'=>achbotMessage('payment.promotions.funding_free')];
    $methods=achbotCheckoutMethodRegistry();$out=[];
    foreach ($methods as $key=>$m) {
        if ($receiptOnly && !isset($m['receipt'])) continue;
        if ($field==='methods') {$out[$key]=($m['label'])();continue;}
        if ($field!=='networks') throw new InvalidArgumentException('payment_scope_field');
        foreach ($m['choices'] as $choice) if (is_string($choice['network']??null))
            $out[$choice['network']]=$choice['network'];
    }
    return $out;
}
function achbotPaymentScopeValidate(array $scope,bool $receiptOnly=true): void {
    if (!$scope || array_diff(array_keys($scope),$receiptOnly?['methods','networks']:['methods','networks','origins']))
        throw new InvalidArgumentException('payment_scope_fields');
    foreach ($scope as $field=>$ids) {
        $options=achbotPaymentScopeOptions($field,$receiptOnly);
        if (!is_array($ids)||!array_is_list($ids)||!$ids||
            count(array_filter($ids,'is_string'))!==count($ids)||
            count(array_unique($ids))!==count($ids)||array_diff($ids,array_keys($options)))
            throw new InvalidArgumentException('payment_scope_values');
    }
}
/** Project the incoming network named by a validated original receipt
 * intent, not an invented blockchain attestation. For hosted settlement,
 * its payout asset/currency is not proof of the customer's incoming chain.
 * Distinguish not applicable from unobserved even under NOT. */
function achbotOriginalReceiptMethodFacts(array $attempt): array {
    $method=(string)($attempt['provider']??'');
    $def=achbotCreditMethodDefinition($method);
    if ($def===null) throw new RuntimeException('payment_credit_method_unsupported');
    $networks=[];
    foreach ($def['checkout']['choices'] as $choice)
        if (is_string($choice['network']??null)) $networks[]=$choice['network'];
    $network=null;$known=empty($def['incoming_network_unobserved']);
    if ($networks) {
        $intent=achbotManualIntentDecode((string)($attempt['checkout_url']??''),$method);
        $network=$intent['network']??null;
        $known=is_string($network)&&in_array($network,$networks,true)&&
            $network===($attempt['settlement_currency']??null);
        if (!$known) $network=null;
    }
    return ['method'=>$method,'network'=>$network,'network_known'=>$known];
}
function achbotPaymentScopeFact(array $scope,?array $fact): ?bool {
    if (!$scope) return true;
    if ($fact===null) return null;
    $unknown=false;
    foreach (['methods'=>'method','origins'=>'origin','networks'=>'network'] as $field=>$key) {
        if (!isset($scope[$field])) continue;
        if (!array_key_exists($key,$fact) || ($key==='network' && ($fact['network_known']??null)!==true)) {
            $unknown=true;continue;
        }
        // A proven mismatch dominates an independent unknown field.
        // NULL method/network can also mean a known absence of money.
        if (!in_array($fact[$key],$scope[$field],true)) return false;
    }
    return $unknown?null:true;
}
