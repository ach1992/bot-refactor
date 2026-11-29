<?php
/** Shared monetary arithmetic and agency discount policy. */
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}

/** Exact floor(amount * percent / 100), without an overflowing product. */
function achbotPercentageAmount(int $amount,int $percent): int {
    if ($amount<0 || $percent<0 || $percent>100)
        throw new InvalidArgumentException('price_percentage_invalid');
    return intdiv($amount,100)*$percent+intdiv(($amount%100)*$percent,100);
}

/** Resolve the configured plan/server override, then the default.
 * NULL means malformed, not permission for a free purchase. */
function achbotAgencyDiscountPercent(array $user,array $state,int $planId,int $serverId): ?int {
    $raw=$user['discount_percent']??'';
    if (!is_string($raw)) return null;
    $raw=trim($raw);
    $discounts=$raw===''?[]:json_decode($raw,true);
    if (!is_array($discounts)) return null;
    $scope=($state['agencyPlanDiscount']??'off')==='on'?'plans':'servers';
    $id=$scope==='plans'?$planId:$serverId;
    $overrides=$discounts[$scope]??[];
    if (!is_array($overrides)) return null;
    $percent=$overrides[$id]??$discounts['normal']??0;
    if (!(is_int($percent) || (is_string($percent) && preg_match('/^[0-9]{1,3}$/D',$percent))) ||
        (int)$percent<0 || (int)$percent>100) return null;
    return (int)$percent;
}

function achbotAgencyActive(array $user,array $state): bool {
    return (int)($user['is_agent']??0)===1 && ($state['agencyState']??'off')==='on';
}

function achbotAgencyQuotePolicy(array $user,array $state,int $planId,int $serverId): array {
    $active=achbotAgencyActive($user,$state);
    return ['active'=>$active,'percent'=>$active?achbotAgencyDiscountPercent($user,$state,$planId,$serverId):0];
}

/** Agency pricing follows current entitlement, not the purchase route
 * or the original subscription's administrative classification. */
function achbotAgencyPrice(array $user,array $state,int $planId,int $serverId,int $basePrice): array {
    $policy=achbotAgencyQuotePolicy($user,$state,$planId,$serverId);
    return [$basePrice<0?$basePrice:$basePrice-achbotPercentageAmount($basePrice,$policy['percent']??0),
        $policy['active'],$policy['percent']];
}

function achbotExistingServicePrice(array $user,array $state,array $order,int $basePrice): int {
    return achbotAgencyPrice($user,$state,(int)$order['fileid'],(int)$order['server_id'],$basePrice)[0];
}


/** Current commercial customer sales; administrative provisioning and
 * trial/automatic-renewal switches remain independent. */
function achbotCustomerSaleAllowed(array $states,int $actor,int $primary): bool {
    return ($states['sellState']??'off')==='on' || ($primary>0 && $actor===$primary);
}

/** Both positive custom dimensions must be free for a raw zero quote. */
function achbotCustomRatesAreZero(array $owner,array $states,int $planId,int $serverId): bool {
    foreach (['gbPrice','dayPrice'] as $key) {
        if (!isset($states[$key]) || filter_var($states[$key],FILTER_VALIDATE_INT,['options'=>['min_range'=>0]])===false)
            return false;
        if (achbotAgencyPrice($owner,$states,$planId,$serverId,(int)$states[$key])[0]!==0) return false;
    }
    return true;
}

/** Standard commercial pricing applies agency rounding to the whole
 * checkout, not to each item. Primary-admin free purchases stay explicit. */
function achbotStandardPurchasePrice(array $user,array $state,int $planId,int $serverId,
    int $cataloguePrice,int $quantity,int $actor,int $primary): ?int {
    if ($cataloguePrice<=0 || $quantity<=0 || $quantity>intdiv(PHP_INT_MAX,$cataloguePrice)) return null;
    [$price]=achbotAgencyPrice($user,$state,$planId,$serverId,$cataloguePrice*$quantity);
    if ($primary>0 && $actor===$primary) $price=0;
    return $price<=2147483647?$price:null;
}

/** Custom pricing rounds each configured per-unit rate before multiplying.
 * Preserve the route's independent GB/day arithmetic and persisted domain. */
function achbotCustomPurchasePrice(array $user,array $state,int $planId,int $serverId,int $volume,int $days): ?int {
    if ($volume<=0 || $days<=0) return null;
    $rates=[];
    foreach (['gbPrice','dayPrice'] as $key) {
        $rate=filter_var($state[$key]??null,FILTER_VALIDATE_INT,['options'=>['min_range'=>0]]);
        if ($rate===false) return null;
        $rates[]=achbotAgencyPrice($user,$state,$planId,$serverId,$rate)[0];
    }
    [$gb,$day]=$rates;
    if ($gb>intdiv(2147483647,$volume) || $day>intdiv(2147483647-$volume*$gb,$days)) return null;
    return $volume*$gb+$days*$day;
}
