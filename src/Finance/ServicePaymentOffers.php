<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PromotionRules.php';

/** The unissued service selector owns the original base and a set of
 * mutually exclusive advertised alternatives. Only the selected original
 * becomes a command/receipt; unchosen offers own no capacity. */
function achbotServicePaymentDependent(?array $fact): bool {
    return achbotPromotionConfigNeedsPayment($fact['terms']['config']??[]);
}
function achbotServicePaymentOfferUsable(array $offer,int $base,array $payment): bool {
    $price=achbotServicePaymentOfferPrice($offer,$base);
    if ($price===0&&$payment['method']!=='wallet'&&
        (achbotServicePaymentDependent($offer['campaign'])||achbotServicePaymentDependent($offer['coupon']))) return false;
    foreach ($offer as $fact) if ($fact!==null&&
        achbotBenefitCandidatePaymentFact($fact['terms']['config']??[],['price'=>$price,'_payment'=>$payment],$fact['terms']['mode'])!==true) return false;
    return true;
}
function achbotServicePaymentOfferFields(?array $campaign,?array $coupon=null): array {
    return ['campaign'=>$campaign,'coupon'=>$coupon];
}
function achbotServicePaymentOfferPrice(array $offer,int $base): int {
    foreach (['campaign','coupon'] as $key) {
        $f=$offer[$key];
        if ($f===null) continue;
        if ($f['base']!==$base) throw new RuntimeException('service_payment_offer_base_conflict');
        $base-=$f['saving'];
    }
    if ($base<0) throw new RuntimeException('service_payment_offer_amount_conflict');
    return $base;
}
/** Prefer the existing compact common offer whenever the choice makes no
 * difference and no winning predicate depends on it. */
function achbotServicePaymentOfferContext(array $context,int $base,array $offers): array {
    unset($context['service_offers'],$context['service_payment'],$context['campaign'],$context['discounts']);
    $first=reset($offers);
    if ($first===false) throw new LogicException('service_payment_offers_empty');
    $different=achbotServicePaymentDependent($first['campaign'])||achbotServicePaymentDependent($first['coupon'])||
        array_diff_key(achbotPromotionPaymentChoices(false),$offers)!==[];
    foreach ($offers as $offer) if ($offer!==$first) {$different=true;break;}
    if ($different) {$context['service_offers']=$offers;return [$context,$base];}
    if ($first['campaign']!==null) $context['campaign']=$first['campaign'];
    if ($first['coupon']!==null) $context['discounts']=[$first['coupon']];
    return [$context,achbotServicePaymentOfferPrice($first,$base)];
}
function achbotServicePaymentCampaignFieldsLocked(mysqli $db,int $uid,array $q,array $plan,int $now,array $context): array {
    $rules=achbotPromotionCandidateRulesLocked($db,$q,$plan,$now);
    $remaining=achbotPromotionPaymentChoices(false);
    $offers=array_fill_keys(array_keys($remaining),achbotServicePaymentOfferFields(null));
    foreach ($rules as $rule) {
        if (!$remaining) break;
        $terms=achbotPromotionTerms($rule,$now);
        $dependent=achbotPromotionConfigNeedsPayment($terms['config']??[]);
        $common=$dependent?null:achbotPromotionEvaluateLocked($db,$rule,$uid,$q,$plan,$now);
        foreach ($remaining as $key=>$payment) {
            $fact=$dependent?achbotPromotionEvaluateLocked($db,$rule,$uid,array_replace($q,['_payment'=>$payment]),$plan,$now):$common;
            if ($fact===null) continue;
            // No zero-value external receipt exists. A method-dependent
            // external offer cannot assert that such a receipt was chosen;
            // keep other eligible ordinary alternatives. Common free
            // service still uses the established free Wallet confirmation.
            if (!achbotServicePaymentOfferUsable(achbotServicePaymentOfferFields($fact),$q['price'],$payment)) continue;
            $offers[$key]=achbotServicePaymentOfferFields($fact);unset($remaining[$key]);
        }
    }
    return achbotServicePaymentOfferContext($context,$q['price'],$offers);
}

/** Validate source-owned facts without consulting mutable rule or provider
 * settings. The original quote arithmetic and unit composer own amounts. */
function achbotServicePaymentDraftOffers(array $pay): ?array {
    if (($pay['type']??null)==='INCREASE_WALLET') return null;
    $context=json_decode((string)($pay['checkout_draft_context']??''),true);
    if (!is_array($context)||!array_key_exists('service_offers',$context)) return null;
    $offers=$context['service_offers'];$choices=achbotPromotionPaymentChoices(false);
    if (isset($context['campaign'])||isset($context['discounts'])||isset($context['service_payment'])||
        !is_array($offers)||!$offers||array_diff_key($offers,$choices))
        throw new RuntimeException('service_payment_offers_invalid');
    $base=achbotPromotionDraftBase($pay,$context);
    foreach ($offers as $key=>$offer) {
        if (!is_array($offer)||count($offer)!==2||!array_key_exists('campaign',$offer)||!array_key_exists('coupon',$offer)||
            ($offer['campaign']!==null&&!is_array($offer['campaign']))||
            ($offer['coupon']!==null&&!is_array($offer['coupon'])))
            throw new RuntimeException('service_payment_offer_invalid');
        $policy=[];
        if ($offer['campaign']!==null) $policy['campaign']=$offer['campaign'];
        if ($offer['coupon']!==null) $policy['discounts']=[$offer['coupon']];
        $facts=achbotDiscountQuoteFacts(['request'=>['policy'=>$policy]]);
        if (isset($policy['campaign'],$policy['discounts'][0])&&!achbotPromotionCanStack($policy['campaign'],$policy['discounts'][0]['terms']))
            throw new RuntimeException('service_payment_offer_stack_conflict');
        if (!achbotServicePaymentOfferUsable($offer,$base['price'],$choices[$key]))
            throw new RuntimeException('service_payment_offer_zero_receipt');
        $stage=$base;
        foreach ([$offer['campaign'],$offer['coupon']] as $fact) if ($fact!==null) {
            $tree=$fact['terms']['config']['transaction_conditions']??null;
            if ($tree!==null&&achbotCommercialConditionFact($tree,array_replace($stage,['_payment'=>$choices[$key]]))!==true)
                throw new RuntimeException('service_payment_offer_condition_conflict');
            $stage['price']-=$fact['saving'];
        }
        // Composition checks exact original dimensions and capacity.
        achbotPromotionComposeUnits($facts,$base);
    }
    return $offers;
}
function achbotServicePaymentDraftHasCoupon(array $pay): bool {
    $offers=achbotServicePaymentDraftOffers($pay);
    if ($offers===null) return isset(json_decode((string)$pay['checkout_draft_context'],true)['discounts'][0]);
    foreach ($offers as $offer) if ($offer['coupon']!==null) return true;
    return false;
}
function achbotServicePaymentDraftCanCoupon(array $pay): bool {
    $offers=achbotServicePaymentDraftOffers($pay);
    if ($offers===null) {
        $c=json_decode((string)$pay['checkout_draft_context'],true)['campaign']??null;
        return $c===null||($c['terms']['config']['stack']??false)===true;
    }
    foreach ($offers as $offer) if ($offer['campaign']===null||($offer['campaign']['terms']['config']['stack']??false)===true) return true;
    return false;
}
/** Project one actual selected choice for policy checks and definitive
 * admission. No mutation: callers can use the same projection for UI,
 * preflight and issuance. The chosen row is committed with the command. */
function achbotServicePaymentSelect(array $pay,array $payment): array {
    $offers=achbotServicePaymentDraftOffers($pay);
    if ($offers===null) return $pay;
    $offer=$offers[achbotPaymentChoiceKey($payment)]??null;
    if ($offer===null) throw new DomainException('discount_quote_changed');
    $context=json_decode((string)$pay['checkout_draft_context'],true,32,JSON_THROW_ON_ERROR);
    unset($context['service_offers']);
    $context['service_payment']=$payment;
    if ($offer['campaign']!==null) $context['campaign']=$offer['campaign'];
    if ($offer['coupon']!==null) $context['discounts']=[$offer['coupon']];
    $pay['price']=achbotServicePaymentOfferPrice($offer,(int)$pay['price']);
    $pay['checkout_draft_context']=achbotServiceJson($context);
    return $pay;
}
function achbotServicePaymentSelectLocked(mysqli $db,array $pay,string $method,?string $network): array {
    if (achbotServicePaymentDraftOffers($pay)===null) {
        if (achbotServicePaymentOriginalChoice($pay)!==null && (int)($pay['checkout_operation_id']??0)<=0)
            throw new RuntimeException('service_payment_original_unbound');
        return $pay;
    }
    return achbotServicePaymentSelect($pay,achbotPromotionPaymentChoiceLocked($db,$method,$network));
}
function achbotServicePaymentCommitLocked(mysqli $db,array $original,array $selected): void {
    if ($selected['checkout_draft_context']===$original['checkout_draft_context']) return;
    $q=achbotProviderStatement($db,'UPDATE pays SET price=?,checkout_draft_context=?
        WHERE id=? AND checkout_operation_id IS NULL AND checkout_draft_context=?','isis',
        [(int)$selected['price'],$selected['checkout_draft_context'],(int)$original['id'],$original['checkout_draft_context']]);
    $n=$q->affected_rows;$q->close();
    if ($n!==1) throw new RuntimeException('service_payment_selection_write');
}
function achbotServicePaymentOriginalChoice(array $pay): ?array {
    $context=json_decode((string)($pay['checkout_draft_context']??''),true);
    if (!is_array($context)||!array_key_exists('service_payment',$context)) return null;
    $payment=$context['service_payment'];
    if (isset($context['service_offers'])||!is_array($payment)||
        !is_string($payment['method']??null)||!array_key_exists('network',$payment)||
        (!is_string($payment['network'])&&$payment['network']!==null)||
        achbotSelectedPaymentMethodFacts($payment['method'],$payment['network'])!==$payment)
        throw new RuntimeException('service_payment_original_choice_conflict');
    return $payment;
}
