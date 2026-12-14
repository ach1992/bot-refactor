<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Purchase/AgentPricing.php';
require_once __DIR__.'/../Plans/Units.php';

/** Canonical commercial route identity, not a label, recipient role or
 * caller-supplied Telegram callback. Bulk and agents retain BUY semantics. */
function achbotPromotionRoute(array $request,bool $automatic=false): string {
    return match($request['kind']??null) {
        'BUY'=>match($request['variant']??null) {
            'standard'=>'standard','custom'=>'custom',default=>throw new InvalidArgumentException('promotion_purchase_variant')
        },
        'RENEW'=>$automatic?'auto_renew':'renew',
        'ADD_VOLUME'=>'volume',
        'ADD_TIME'=>'day',
        default=>throw new InvalidArgumentException('promotion_route')
    };
}
function achbotPromotionRoutes(): array {
    return ['standard','custom','renew','volume','day','auto_renew'];
}

/** Exact floor(a*b/d), bounded by the actual caller-supplied domain. Return
 * null only if the mathematically correct answer exceeds that bound.
 * Binary quotient/remainder accumulation avoids float or integer overflow
 * and needs no optional PHP extension. No policy limit on multipliers. */
function achbotPromotionRatio(int $a,int $b,int $d,int $bound): ?int {
    if ($a<0 || $b<0 || $d<=0 || $bound<0)
        throw new InvalidArgumentException('promotion_ratio_domain');
    if ($a===0 || $b===0) return 0;
    $q=intdiv($a,$d);$r=$a%$d;$whole=0;$rem=0;
    while ($b>0) {
        if ($b%2===1) {
            if ($q>$bound-$whole) return null;
            $whole+=$q;
            if ($rem>=$d-$r) {
                if ($whole===$bound) return null;
                ++$whole;$rem-=$d-$r;
            } else $rem+=$r;
        }
        $b=intdiv($b,2);
        if ($b===0) break;
        $carry=$r>=$d-$r?1:0;
        if ($bound<$carry || $q>intdiv($bound-$carry,2)) return null;
        $q=$q*2+$carry;
        $r=$carry?$r-($d-$r):$r+$r;
    }
    return $whole;
}

/** The Wallet stores a signed INT balance; a credit may span the full
 * difference between its endpoints. Explicit authored caps are applied
 * BEFORE deciding representability. No implicit percentage truncation. */
function achbotPromotionCreditAmount(int $principal,?array $money): int {
    if ($principal<0) throw new InvalidArgumentException('promotion_credit_basis');
    if ($money===null) return 0;
    $cap=$money['cap']??0;
    $bonus=$money['type']==='percent'?achbotPromotionRatio($principal,$money['amount'],100,PHP_INT_MAX):$money['amount'];
    if ($bonus===null) {
        if ($cap>0) return $cap;
        throw new DomainException('wallet_promotion_amount_out_of_range');
    }
    if ($cap>0) $bonus=min($bonus,$cap);
    if ($bonus>4294967295) throw new DomainException('wallet_promotion_amount_out_of_range');
    return $bonus;
}
/** One original reward/allowance; an explicit per-item policy grants
 * fixed Toman for each verified retained item, or percentage of their
 * exact original allocated net debit. The authored cap is per original.
 * A full-operation reward is unchanged; no partial reward by default. */
function achbotServiceRewardAmount(array $q,?array $money,bool $perItem,int $retained): int {
    require_once __DIR__.'/../Services/ResolutionFacts.php';
    $quantity=$q['quantity'];$price=$q['price'];
    if (!is_int($quantity)||$quantity<1||$retained<0||$retained>$quantity)
        throw new InvalidArgumentException('service_reward_quantity');
    if ($money===null||$retained===0||(!$perItem&&$retained!==$quantity)) return 0;
    if (!$perItem) return achbotPromotionCreditAmount($price,$money);
    $basis=$price-achbotServiceUnretainedAmount($price,$quantity,$retained);
    if ($money['type']==='percent') return achbotPromotionCreditAmount($basis,$money);
    $cap=$money['cap']??0;
    $total=achbotPromotionRatio($money['amount'],$retained,1,PHP_INT_MAX);
    if ($total===null) {
        if ($cap>0) return $cap;
        throw new DomainException('wallet_promotion_amount_out_of_range');
    }
    return achbotPromotionCreditAmount($basis,array_replace($money,['amount'=>$total]));
}
/** The installed coupon and automatic campaign use one price-saving
 * policy: floor percentage of current stage amount, fixed Toman, optional
 * ceiling. A positive cap is configured policy; 0 explicitly means none. */
function achbotPromotionPriceSaving(int $price,string $type,int $amount,int $min,int $max): int {
    if ($price<0 || $min<0 || $max<0 || $amount<0 ||
        !in_array($type,['percent','amount'],true) || ($type==='percent' && $amount>100))
        throw new InvalidArgumentException('promotion_price_domain');
    if ($price===0 || $price<$min || $amount===0) return 0;
    $saving=$type==='percent'?achbotPercentageAmount($price,$amount):$amount;
    if ($max>0) $saving=min($saving,$max);
    return min($price,$saving);
}

/** Return an extra whole-unit grant, not the total service allowance.
 * For example ratio 2/1 total is represented as extra ratio 1/1.
 * Fixed and rational additional units share the same intrinsic bounds.
 * An explicit cap can limit an intended grant; intrinsic storage/native
 * limits are not silent caps, and an unsupported grant is rejected. */
function achbotPromotionUnitBonus(int $base,?array $effect,int $maxTotal,int $scale,bool $fixedCrossAddon=false): int {
    if ($base<0 || $maxTotal<0 || $base>$maxTotal)
        throw new DomainException('promotion_base_units_invalid');
    if ($effect===null) return 0;
    $kind=$effect['kind']??null;
    $allowed=match($kind) {
        'fixed'=>['kind','value','cap'],
        'ratio'=>['kind','numerator','denominator','cap'],
        default=>throw new InvalidArgumentException('promotion_unit_kind')
    };
    if (array_diff(array_keys($effect),$allowed))
        throw new InvalidArgumentException('promotion_unit_fields');
    $cap=$effect['cap']??0;
    if (!is_int($cap) || $cap<0) throw new InvalidArgumentException('promotion_unit_cap');
    // An add-on's unpurchased dimension is zero, not the existing
    // entitlement. Only fixed cross-dimensional grants are meaningful;
    // the caller must separately prove finite Native compatibility.
    if ($base===0 && !($fixedCrossAddon && $kind==='fixed'))
        throw new DomainException('promotion_unlimited_or_absent_dimension');
    $available=intdiv($maxTotal-$base,$scale);
    if ($kind==='fixed') {
        $delta=$effect['value']??null;
        if (!is_int($delta) || $delta<=0) throw new InvalidArgumentException('promotion_unit_fixed');
        if ($cap>0) $delta=min($delta,$cap);
    } else {
        $n=$effect['numerator']??null;$d=$effect['denominator']??null;
        if (!is_int($n) || $n<=0 || !is_int($d) || $d<=0)
            throw new InvalidArgumentException('promotion_unit_ratio');
        // Compute only as far as the actual valid result, or an explicit
        // cap that the operator chose. Do not clip to provider capacity.
        $bound=$cap>0?min($available,$cap):$available;
        // floor(floor(native*n/d)/scale) equals floor(native*n/(d*scale)).
        // Bound the intermediate without overflowing the multiplication.
        $nativeBound=$bound*$scale;
        $nativeBound+=min(PHP_INT_MAX-$nativeBound,$scale-1);
        $ratio=achbotPromotionRatio($base,$n,$d,$nativeBound);
        $delta=$ratio===null?null:intdiv($ratio,$scale);
        if ($delta===null) {
            if ($cap>0 && $cap<=$available) $delta=$cap;
            else throw new DomainException('promotion_unit_overflow');
        }
    }
    if ($delta>$available) throw new DomainException('promotion_unit_overflow');
    return $delta;
}

/** Combine independent, sealed extra units on the SAME original units.
 * Use intrinsic storage bounds here, not today's time-dependent admission
 * window, so later reads of issued facts cannot expire their entitlements.
 * The first admission still validates the current actual service limits. */
function achbotPromotionComposeUnits(array $facts,?array $original=null): ?array {
    $base=$original===null?null:['days'=>$original['days'],'volume'=>$original['volume']];
    $extra=['days'=>0,'volume'=>0];
    $hasUnits=false;
    foreach ($facts as $fact) {
        $present=array_intersect(['base_days','base_volume','days','volume'],array_keys($fact));
        if (!$present) continue;
        if (count($present)!==4) throw new DomainException('promotion_quote_units_invalid');
        $hasUnits=true;
        $units=['days'=>$fact['base_days'],'volume'=>$fact['base_volume']];
        if ($base===null) $base=$units;
        if ($base!==$units) throw new DomainException('promotion_base_units_changed');
        foreach (['days','volume'] as $field) {
            $max=$field==='days'?achbotUnitDurationLimit(0):PHP_INT_MAX;
            $b=achbotUnitDecode($base[$field],$field);
            $v=achbotUnitDecode($fact[$field],$field);
            if ($b===null || $v===null || $v<$b || $v>$max ||
                ($v-$b)%achbotUnitScale($field)!==0 || $v-$b>$max-$b-$extra[$field])
                throw new DomainException('promotion_combined_units_invalid');
            $extra[$field]+=$v-$b;
        }
    }
    if ($base===null) return null;
    foreach (['days','volume'] as $field)
        if (!achbotUnitValid($base[$field],$field,true,0))
            throw new DomainException('promotion_base_units_invalid');
    return ['base_days'=>$base['days'],'base_volume'=>$base['volume'],
        'days'=>achbotUnitEncode(achbotUnitNative($base['days'],'days')+$extra['days'],'days'),
        'volume'=>achbotUnitEncode(achbotUnitNative($base['volume'],'volume')+$extra['volume'],'volume'),
        'has_unit_facts'=>$hasUnits];
}

/** A ratio requires a positive originally purchased dimension. A fixed
 * cross-dimensional add-on can be offered only with compatible Native facts. */
function achbotPromotionValidateRoutes(array $routes,?array $volume,?array $days): void {
    foreach ($routes as $route) if (!is_string($route)) throw new InvalidArgumentException('promotion_routes');
    if (!array_is_list($routes) || !$routes || array_diff($routes,achbotPromotionRoutes()) ||
        count(array_unique($routes))!==count($routes))
        throw new InvalidArgumentException('promotion_routes');
    if ((($volume['kind']??null)==='ratio' && in_array('day',$routes,true)) ||
        (($days['kind']??null)==='ratio' && in_array('volume',$routes,true)))
        throw new DomainException('promotion_route_dimension_unavailable');
}

/** Pure effective quote calculation. Pricing is per original checkout;
 * grants are per acquired subscription. The owner supplies current source
 * limits and the selected rule, not an independently executable operation. */
function achbotPromotionBenefits(array $base,array $effects,int $maxDays,int $maxVolume): array {
    if (!is_int($base['price']??null) || $base['price']<0 ||
        !achbotUnitValid($base['days']??null,'days',true,0) ||
        !achbotUnitValid($base['volume']??null,'volume',true,0))
        throw new InvalidArgumentException('promotion_quote_base');
    if (array_diff(array_keys($effects),['price','days','volume','min_price']))
        throw new InvalidArgumentException('promotion_effect_fields');
    $min=$effects['min_price']??0;
    if (!is_int($min) || $min<0) throw new InvalidArgumentException('promotion_min_price');
    if ($base['price']<$min) return ['price'=>$base['price'],'days'=>$base['days'],'volume'=>$base['volume'],
        'saving'=>0,'bonus_days'=>0,'bonus_volume'=>0];
    $money=$effects['price']??null;$saving=0;
    if ($money!==null) {
        if (!is_array($money) || array_diff(array_keys($money),['type','amount','cap']) ||
            !is_string($money['type']??null) || !is_int($money['amount']??null) ||
            $money['amount']<=0 || !is_int($money['cap']??0))
            throw new InvalidArgumentException('promotion_money_fields');
        $saving=achbotPromotionPriceSaving($base['price'],$money['type'],$money['amount'],0,$money['cap']??0);
    }
    $baseDays=achbotUnitNative($base['days'],'days');$baseVolume=achbotUnitNative($base['volume'],'volume');
    $days=achbotPromotionUnitBonus($baseDays,$effects['days']??null,$maxDays,86400,($base['kind']??null)==='ADD_VOLUME');
    $volume=achbotPromotionUnitBonus($baseVolume,$effects['volume']??null,$maxVolume,1073741824,($base['kind']??null)==='ADD_TIME');
    return ['price'=>$base['price']-$saving,'days'=>achbotUnitEncode($baseDays+$days*86400,'days'),
        'volume'=>achbotUnitEncode($baseVolume+$volume*1073741824,'volume'),'saving'=>$saving,'bonus_days'=>$days,'bonus_volume'=>$volume];
}
