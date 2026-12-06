<?php
/**
 * AChBot per-gateway eligibility rules. No DDL or external provider effects.
 * Count original confirmed credits and completed services, never a funding-only
 * receipt as a completed purchase. Dates remain original request times.
 */
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
require_once __DIR__ . '/../../messages/loader.php'; // ACHBOT_TEXT_CATALOG
require_once __DIR__.'/../Customers/Audience.php';

function achbotGatewayRuleCategories(): array {
    return array_diff_key(achbotPayUxAudienceModes(),['off'=>true]);
}
function achbotGatewayRuleMetrics(): array {
    return [
        'buy'=>\achbotMessage('payment_settings.gateway_rules.gateway_rule_metrics.text.7021d6f38e'),'renew'=>\achbotMessage('payment_settings.gateway_rules.gateway_rule_metrics.text.3225fab3cd'),'volume'=>\achbotMessage('payment_settings.gateway_rules.gateway_rule_metrics.text.4bbbd988ad'),
        'time'=>\achbotMessage('payment_settings.gateway_rules.gateway_rule_metrics.text.070602773a'),'topup'=>\achbotMessage('labels.labels.payment_type.label.991ae08d64')
    ];
}
function achbotGatewayRuleBlank(string $category): array {
    $metrics=[];
    foreach (achbotGatewayRuleMetrics() as $key=>$label) {
        $metrics[$key]=['count'=>0,'days'=>0,'direction'=>'older'];
    }
    return [
        'category'=>$category,'enabled'=>true,'registration_age_days'=>0,
        'metrics'=>$metrics,'match_all'=>true
    ];
}
/** Valid, nonnegative JSON integers. Days must be safe for seconds arithmetic. */
function achbotGatewayRuleInteger($number,bool $days=false): bool {
    return is_int($number) && $number>=0 &&
        (!$days || $number<=intdiv(PHP_INT_MAX,86400));
}
function achbotGatewayRuleValidate(array $rule): bool {
    $keys=array_keys($rule);
    if (!in_array($keys,[
        ['category','enabled','registration_age_days','metrics'],
        ['category','enabled','registration_age_days','metrics','match_all']
        ],true) || (array_key_exists('match_all',$rule) && !is_bool($rule['match_all'])) ||
        !is_string($rule['category']) ||
        !array_key_exists($rule['category'],achbotGatewayRuleCategories()) ||
        !is_bool($rule['enabled']) ||
        !achbotGatewayRuleInteger($rule['registration_age_days'],true) ||
        !is_array($rule['metrics']) ||
        array_keys($rule['metrics'])!==array_keys(achbotGatewayRuleMetrics()))
        return false;
    foreach ($rule['metrics'] as $metric) {
        if (!is_array($metric) ||
            array_keys($metric)!==['count','days','direction'] ||
            !achbotGatewayRuleInteger($metric['count']) ||
            !achbotGatewayRuleInteger($metric['days'],true) ||
            !in_array($metric['direction'],['older','recent'],true)) return false;
    }
    return true;
}
/**
 * null denotes malformed document; method omission denotes legacy fallback.
 * Method presence with [] is deliberately deny-all, never fallback to legacy.
 */
function achbotGatewayRulesDecode($raw): ?array {
    if (!is_array($raw) || array_keys($raw)!==['version','methods'] ||
        $raw['version']!==1 || !is_array($raw['methods'])) return null;
    foreach ($raw['methods'] as $method=>$entries) {
        if (!is_string($method) ||
            !array_key_exists($method,achbotPayUxAudienceMethods()) ||
            !is_array($entries) || !array_is_list($entries) ||
            count($entries)>count(achbotGatewayRuleCategories())) return null;
        $seen=[];
        foreach ($entries as $rule) {
            if (!is_array($rule) || !achbotGatewayRuleValidate($rule) ||
                isset($seen[$rule['category']])) return null;
            $seen[$rule['category']]=true;
        }
    }
    return $raw;
}
/** Optional per-method allowlist stored in BOT_STATES; strict on corruption. */
function achbotGatewayRuleExemptUsersDecode($raw): ?array {
    if (!is_array($raw)) return null;
    foreach ($raw as $method=>$ids) {
        if (!is_string($method) ||
            !array_key_exists($method,achbotPayUxAudienceMethods()) ||
            !is_array($ids) || !array_is_list($ids)) return null;
        $seen=[];
        foreach ($ids as $id) {
            if (!is_int($id) || $id<=0 || isset($seen[$id])) return null;
            $seen[$id]=true;
        }
    }
    return $raw;
}
/** Optional method cap. Missing/null/zero is unlimited, invalid explicit
 * value is not. Accept decimal strings from ordinary direct SQL JSON edits. */
function achbotGatewayAmountNumber($value): ?int {
    if (is_int($value)) return $value>=0?$value:null;
    if (!is_string($value) || preg_match('/\A[0-9]+\z/D',trim($value))!==1) return null;
    $digits=ltrim(trim($value),'0');
    if ($digits==='') return 0;
    $n=filter_var($digits,FILTER_VALIDATE_INT,['options'=>['min_range'=>0]]);
    return $n===false?null:$n;
}
function achbotGatewayAmountLimit(array $states,string $method): ?int {
    $map=$states['gatewayMaxAmountToman']??[];
    if (!is_array($map) || ($map && array_is_list($map))) return null;
    return achbotGatewayAmountNumber($map[$method]??0);
}
/** The existing scalar limit remains authoritative. An omitted mode
 * preserves the installed cap policy; an explicit invalid mode denies
 * this method rather than silently changing its eligibility. */
function achbotGatewayAmountMode(array $states,string $method): ?string {
    $map=array_key_exists('gatewayAmountMode',$states)?$states['gatewayAmountMode']:[];
    if (!is_array($map) || ($map && array_is_list($map))) return null;
    $mode=array_key_exists($method,$map)?$map[$method]:'cap';
    return in_array($mode,['cap','fallback'],true)?$mode:null;
}
