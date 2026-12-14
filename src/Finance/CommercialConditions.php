<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Customers/Audience.php';
require_once __DIR__.'/../Services/SubjectFacts.php';
require_once __DIR__.'/../Plans/Units.php';
require_once __DIR__.'/PaymentMethodFacts.php';

/** One typed condition tree for actual commercial subjects and proposed
 * transaction inputs. Named customer groups remain a separate domain.
 * Use native seconds/bytes and original purchased units (before gifts).
 * Unknown is not false, including under negation. */
function achbotCommercialConditionKinds(string $domain): array {
    return match($domain) {
        'subject'=>[
            'subject_ended'=>'bool','subject_before_end'=>'bool',
            'subject_time_unlimited'=>'bool','subject_volume_unlimited'=>'bool',
            'subject_remaining_time'=>'seconds','subject_remaining_volume'=>'bytes',
            'subject_time_percent'=>'percent','subject_volume_percent'=>'percent',
            'subject_auto_renew'=>'bool','subject_continuous'=>'seconds',
            'subject_consent_anchor'=>'instant','subject_activity'=>'activity',
            'subject_topup_activity'=>'activity'],
        'transaction'=>[
            'transaction_quantity'=>'number','transaction_price'=>'toman',
            'transaction_time'=>'seconds','transaction_volume'=>'bytes',
            'transaction_method'=>'methods','transaction_network'=>'networks'],
        'topup'=>['transaction_price'=>'toman','transaction_method'=>'methods','transaction_network'=>'networks'],
        default=>throw new InvalidArgumentException('commercial_condition_domain')
    };
}
function achbotCommercialConditionValidate(array $node,string $domain): void {
    $kind=$node['kind']??null;
    if (!is_string($kind)) throw new InvalidArgumentException('commercial_condition_kind');
    if (array_key_exists('negated',$node) && $node['negated']!==true)
        throw new InvalidArgumentException('commercial_condition_negation');
    if ($kind==='everyone') {achbotAudienceFields($node,['kind'],['negated']);return;}
    if (in_array($kind,['all','any'],true)) {
        achbotAudienceFields($node,['kind','conditions'],['negated']);
        if (!is_array($node['conditions']) || !array_is_list($node['conditions']) || !$node['conditions'])
            throw new InvalidArgumentException('commercial_condition_group');
        foreach ($node['conditions'] as $child) {
            if (!is_array($child)) throw new InvalidArgumentException('commercial_condition_group');
            achbotCommercialConditionValidate($child,$domain);
        }
        return;
    }
    $type=achbotCommercialConditionKinds($domain)[$kind]??null;
    if ($type===null) throw new InvalidArgumentException('commercial_condition_kind');
    if ($type==='activity') {
        if ($kind==='subject_topup_activity') {
            achbotAudienceFields($node,['kind','value'],['negated']);
            $leaf=$node['value'];
            if (!is_array($leaf)||($leaf['kind']??null)!=='activity'||($leaf['metrics']??null)!==['credited_topup'])
                throw new InvalidArgumentException('commercial_subject_topup_activity');
            achbotAudienceActivityDefinition($leaf,time());
            return;
        }
        achbotAudienceFields($node,['kind','value','identity'],['negated','admission','continuous','reset_on_end']);
        if (!in_array($node['identity'],['reference','physical'],true)||!is_array($node['value']))
            throw new InvalidArgumentException('commercial_subject_activity');
        $leaf=$node['value'];
        if (($leaf['kind']??null)!=='activity') throw new InvalidArgumentException('commercial_subject_activity');
        achbotAudienceActivityDefinition($leaf,time());
        if (achbotActivityPaymentScopeMode($leaf['metrics'])!=='service'||
            in_array('success_buy',[...$leaf['metrics'],...($leaf['break_metrics']??[])],true))
            throw new InvalidArgumentException('commercial_subject_activity');
        if (array_key_exists('continuous',$node)&&($node['continuous']!==true||$node['identity']!=='reference'))
            throw new InvalidArgumentException('commercial_subject_continuity');
        if (array_key_exists('reset_on_end',$node)&&($node['reset_on_end']!==true||$leaf['measure']!=='streak'))
            throw new InvalidArgumentException('commercial_subject_end_reset');
        if (array_key_exists('admission',$node)) {
            if (!is_array($node['admission'])) throw new InvalidArgumentException('commercial_subject_activity');
            achbotCommercialHistoricalAdmissionValidate($node['admission']);
        }
        return;
    }
    if (in_array($type,['methods','networks'],true)) {
        achbotAudienceFields($node,['kind','value'],['negated']);
        achbotPaymentScopeValidate([$type=>$node['value']],$domain==='topup');
        return;
    }
    if ($type==='bool') {
        achbotAudienceFields($node,['kind','value'],['negated']);
        if (!is_bool($node['value'])) throw new InvalidArgumentException('commercial_condition_boolean');
        return;
    }
    if ($type==='instant') {
        achbotAudienceFields($node,['kind','value'],['negated']);
        achbotAudienceInt($node['value'],1,intdiv(PHP_INT_MAX,1000000));
        return;
    }
    achbotAudienceFields($node,['kind','operator','value'],['upper','negated']);
    achbotAudienceMeasureFields($node);
    if ($type==='percent') {
        achbotAudienceInt($node['value'],0,100);
        if (isset($node['upper'])) achbotAudienceInt($node['upper'],$node['value'],100);
    }
    if ($kind==='subject_continuous') {
        achbotAudienceInt($node['value'],0,intdiv(PHP_INT_MAX,1000000));
        if (isset($node['upper'])) achbotAudienceInt($node['upper'],$node['value'],intdiv(PHP_INT_MAX,1000000));
    }
}
/** Historical qualifiers reuse the base subject predicates, never a
 * recursively evaluated subject-history query. */
function achbotCommercialHistoricalAdmissionValidate(array $node): void {
    if (in_array($node['kind']??null,['subject_activity','subject_topup_activity'],true)) throw new InvalidArgumentException('commercial_subject_activity_recursive');
    if (in_array($node['kind']??null,['all','any'],true)) {
        foreach ($node['conditions']??[] as $child) {
            if (!is_array($child)) throw new InvalidArgumentException('commercial_subject_activity');
            achbotCommercialHistoricalAdmissionValidate($child);
        }
    }
    achbotCommercialConditionValidate($node,'subject');
}
function achbotCommercialConditionNeedsPayment(array $node): bool {
    if (isset($node['conditions'])) {
        foreach ($node['conditions'] as $child) if (achbotCommercialConditionNeedsPayment($child)) return true;
        return false;
    }
    return in_array($node['kind'],['transaction_method','transaction_network'],true);
}
function achbotCommercialConditionNeedsNative(array $node): bool {
    if (isset($node['conditions'])) {
        foreach ($node['conditions'] as $child) if (achbotCommercialConditionNeedsNative($child)) return true;
        return false;
    }
    if ($node['kind']==='subject_activity'&&!empty($node['reset_on_end'])) return true;
    return in_array($node['kind'],['subject_ended','subject_before_end','subject_time_unlimited','subject_volume_unlimited',
        'subject_remaining_time','subject_remaining_volume','subject_time_percent','subject_volume_percent'],true);
}
function achbotCommercialConditionCompare(int $comparison,array $node,?int $upper=null): bool {
    return match($node['operator']) {
        'at_least'=>$comparison>=0,'at_most'=>$comparison<=0,'exactly'=>$comparison===0,
        'between'=>$comparison>=0 && $upper!==null && $upper<=0
    };
}
/** For old observed opt-in starts, elapsed consent is only a lower bound.
 * Compare exact microseconds; never round a 29.9-day span to 30 days. */
function achbotCommercialContinuousFact(array $subject,array $node): ?bool {
    $o=$subject['consent']??[];$now=$subject['admitted_at_us']??null;
    $on=achbotRenewConsentCurrentFact($o);
    if ($on!==true) return $on;
    $since=$o['auto_renew_since_us']??null;$known=$o['auto_renew_start_known']??null;
    if (!is_int($now)||!is_int($since)||$since<=0||$since>$now||!in_array($known,[0,1],true)) return null;
    if ($node['kind']==='subject_consent_anchor')
        return achbotRenewConsentContinuousFact($o,$node['value']*1000000,$now);
    $duration=$now-$since;$threshold=$node['value']*1000000;
    $upper=isset($node['upper'])?$node['upper']*1000000:null;
    $cmp=$duration<=>$threshold;$ucmp=$upper===null?null:($duration<=>$upper);
    if ($known===1) return achbotCommercialConditionCompare($cmp,$node,$ucmp);
    if ($node['operator']==='at_least' && $cmp>=0) return true;
    if (in_array($node['operator'],['exactly','at_most'],true) && $cmp>0) return false;
    if ($node['operator']==='between' && $ucmp>0) return false;
    return null;
}
function achbotCommercialConditionFact(array $node,array $q,?callable $history=null): ?bool {
    $kind=$node['kind'];$result=null;
    if ($kind==='everyone') $result=true;
    elseif (in_array($kind,['all','any'],true)) {
        $result=$kind==='all';
        foreach ($node['conditions'] as $child) {
            $result=achbotAudienceCombineFact($kind,$result,achbotCommercialConditionFact($child,$q,$history));
            if ($result===($kind==='any')) break;
        }
    } elseif (in_array($kind,['subject_activity','subject_topup_activity'],true)) $result=$history===null?null:$history($node);
    elseif (str_starts_with($kind,'subject_')) {
        $s=$q['_subject']??[];$e=$s['entitlement']??[];
        if (in_array($kind,['subject_continuous','subject_consent_anchor'],true))
            $result=achbotCommercialContinuousFact($s,$node);
        elseif (in_array($kind,['subject_time_percent','subject_volume_percent'],true)) {
            $ratio=$e[$kind==='subject_time_percent'?'time_ratio':'volume_ratio']??null;
            $cmp=achbotServiceRemainingPercentCompare($ratio,$node['value']);
            if ($cmp!==null) $result=achbotCommercialConditionCompare($cmp,$node,
                isset($node['upper'])?achbotServiceRemainingPercentCompare($ratio,$node['upper']):null);
        } else {
            $value=match($kind) {
                'subject_ended'=>$e['ended']??null,
                'subject_before_end'=>is_bool($e['ended']??null)?!$e['ended']:null,
                'subject_auto_renew'=>achbotRenewConsentCurrentFact($s['consent']??[]),
                default=>$e[substr($kind,8)]??null
            };
            if (is_bool($value)) $result=$value===$node['value'];
            elseif (is_int($value)) $result=achbotAudienceRatioCompare($value,1,$node);
        }
    } elseif (in_array($kind,['transaction_method','transaction_network'],true)) {
        $field=$kind==='transaction_method'?'methods':'networks';
        $result=achbotPaymentScopeFact([$field=>$node['value']],$q['_payment']??null);
    } else {
        $value=match($kind) {
            'transaction_quantity'=>$q['quantity']??null,'transaction_price'=>$q['price']??null,
            'transaction_time'=>isset($q['days'])&&$q['days']!==0?achbotUnitDecode($q['days'],'days'):null,
            'transaction_volume'=>isset($q['volume'])&&$q['volume']!==0?achbotUnitDecode($q['volume'],'volume'):null,
            default=>null
        };
        if (is_int($value)&&$value>=0) $result=achbotAudienceRatioCompare($value,1,$node);
    }
    return isset($node['negated']) && $result!==null?!$result:$result;
}
function achbotCommercialConditionsFact(array $config,array $q,?callable $history=null): ?bool {
    $result=true;
    foreach (['subject_conditions','transaction_conditions'] as $key)
        if (isset($config[$key]))
            $result=achbotAudienceCombineFact('all',$result,achbotCommercialConditionFact($config[$key],$q,$history));
    return $result;
}
