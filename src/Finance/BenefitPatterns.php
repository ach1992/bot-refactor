<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PromotionBenefits.php';
require_once __DIR__.'/../Customers/Audience.php';

/** Authoring presence only; validated terms still check all effect domains. */
function achbotPromotionHasConfiguredBenefit(int $amount,array $config): bool {
    return $amount>0 || isset($config['volume']) || isset($config['days']) || isset($config['benefit_pattern']);
}
/** One threshold selection for the existing price/unit and Wallet reward
 * effect owners. A selected row replaces the simple benefit, not the
 * eligibility conditions or allowance. The highest reached threshold is
 * the whole applicable effect; rows are never accumulated. */
function achbotBenefitPatternMetrics(string $mode): array {
    return $mode==='topup'?['price']:['price','quantity','days','volume'];
}
function achbotBenefitPatternUnitValidate(array $effect): void {
    $kind=$effect['kind']??null;
    if ($kind==='fixed') {
        achbotAudienceFields($effect,['kind','value'],['cap']);
        achbotAudienceInt($effect['value'],1);
    } elseif ($kind==='ratio') {
        achbotAudienceFields($effect,['kind','numerator','denominator'],['cap']);
        achbotAudienceInt($effect['numerator'],1);achbotAudienceInt($effect['denominator'],1);
    } else throw new InvalidArgumentException('promotion_unit_kind');
    if (isset($effect['cap'])) achbotAudienceInt($effect['cap']);
    elseif (array_key_exists('cap',$effect)) throw new InvalidArgumentException('promotion_unit_cap');
}
function achbotBenefitPatternValidate(array $pattern,string $mode,array $routes=[]): void {
    if (!in_array($mode,['campaign','coupon','topup'],true)) throw new InvalidArgumentException('benefit_pattern_mode');
    achbotAudienceFields($pattern,['kind','metric','tiers'],['maximum']);
    if ($pattern['kind']!=='tiers'||!in_array($pattern['metric'],achbotBenefitPatternMetrics($mode),true)||
        !is_array($pattern['tiers'])||!array_is_list($pattern['tiers'])||!$pattern['tiers'])
        throw new InvalidArgumentException('benefit_pattern_shape');
    $previous=-1;
    foreach ($pattern['tiers'] as $tier) {
        if (!is_array($tier)) throw new InvalidArgumentException('benefit_pattern_tier');
        achbotAudienceFields($tier,['threshold','effects'],[]);
        $threshold=achbotAudienceInt($tier['threshold']);
        if ($threshold<=$previous) throw new InvalidArgumentException('benefit_pattern_threshold_order');
        $previous=$threshold;
        $effects=$tier['effects'];
        if (!is_array($effects)||!$effects) throw new InvalidArgumentException('benefit_pattern_effects');
        achbotAudienceFields($effects,[],$mode==='topup'?['money']:['money','days','volume']);
        if (array_key_exists('money',$effects)) {
            $m=$effects['money'];
            if (!is_array($m)) throw new InvalidArgumentException('benefit_pattern_money');
            achbotAudienceFields($m,['type','amount'],['cap']);
            if (!in_array($m['type'],['amount','percent'],true)) throw new InvalidArgumentException('promotion_price_domain');
            achbotAudienceInt($m['amount'],1,$m['type']==='percent'&&$mode!=='topup'?100:2147483647);
            if (array_key_exists('cap',$m)) achbotAudienceInt($m['cap'],0,2147483647);
        }
        foreach (['days','volume'] as $field) if (array_key_exists($field,$effects)) {
            if (!is_array($effects[$field])) throw new InvalidArgumentException('promotion_unit_kind');
            achbotBenefitPatternUnitValidate($effects[$field]);
        }
        if ($mode!=='topup') achbotPromotionValidateRoutes($routes,$effects['volume']??null,$effects['days']??null);
    }
    if (array_key_exists('maximum',$pattern)) {
        achbotAudienceInt($pattern['maximum']);
        if ($pattern['maximum']<$previous) throw new InvalidArgumentException('benefit_pattern_maximum_below_tier');
    }
}
/** The proposed stage is exact for current transaction metrics; an
 * unavailable hypothetical base is unknown, not a zero threshold. */
function achbotBenefitPatternCurrentValue(array $pattern,array $base): ?int {
    $metric=$pattern['metric'];$value=$base[$metric]??null;
    if (in_array($metric,['days','volume'],true))
        return achbotUnitDecode($value,$metric);
    return is_int($value)&&$value>=0?$value:null;
}
function achbotBenefitPatternSelect(array $pattern,int $value): ?array {
    if ($value<0) throw new InvalidArgumentException('benefit_pattern_value');
    if (isset($pattern['maximum'])&&$value>$pattern['maximum']) return null;
    $chosen=null;
    foreach ($pattern['tiers'] as $row) {
        if ($row['threshold']>$value) break;
        $chosen=$row;
    }
    return $chosen===null?null:['metric'=>$pattern['metric'],'value'=>$value,'threshold'=>$chosen['threshold'],'effects'=>$chosen['effects']];
}
function achbotBenefitPatternResolve(array $terms,array $base): ?array {
    $pattern=$terms['config']['benefit_pattern']??null;
    if ($pattern===null) return null;
    achbotBenefitPatternValidate($pattern,$terms['mode'],$terms['config']['routes']??[]);
    $value=achbotBenefitPatternCurrentValue($pattern,$base);
    return $value===null?null:achbotBenefitPatternSelect($pattern,$value);
}
/** Common money effect vocabulary, irrespective of whether the owner
 * later applies it as savings or credit on verified principal. */
function achbotBenefitPatternMoney(array $terms,?array $selected): ?array {
    if (isset($terms['config']['benefit_pattern'])) {
        $money=$selected['effects']['money']??null;
        if ($money===null) return null;
        $cap=$money['cap']??0;
        if ($terms['max']>0) $cap=$cap>0?min($cap,$terms['max']):$terms['max'];
        return ['type'=>$money['type'],'amount'=>$money['amount'],'cap'=>$cap];
    }
    return $terms['amount']>0?['type'=>$terms['type'],'amount'=>$terms['amount'],'cap'=>$terms['max']]:null;
}
