<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PromotionBenefits.php';
require_once __DIR__.'/../Customers/Audience.php';
require_once __DIR__.'/CommercialConditions.php';

/** Authoring presence only; validated terms still check all effect domains. */
function achbotPromotionHasConfiguredBenefit(int $amount,array $config): bool {
    return $amount>0 || isset($config['volume']) || isset($config['days']) || isset($config['benefit_pattern']);
}
/** One threshold selection for the existing price/unit and Wallet reward
 * effect owners. A selected row replaces the simple benefit, not the
 * eligibility conditions or allowance. The highest reached threshold is
 * the whole applicable effect; rows are never accumulated. */
function achbotBenefitPatternMetrics(string $mode): array {
    return $mode==='topup'?['price','history']:['price','quantity','days','volume','history'];
}
/** A historical basis is the same typed verified activity leaf, without
 * a Boolean comparison. Threshold rows, not the activity query, own the
 * numerical comparison. Retained history excludes the proposed operation. */
function achbotBenefitHistoryNode(array $history,string $mode): array {
    $kind=$history['kind']??null;
    if ($kind==='activity') $leaf=$history;
    elseif ($mode!=='topup'&&in_array($kind,['subject_activity','subject_topup_activity'],true)&&
        is_array($history['value']??null)) $leaf=$history['value'];
    else throw new InvalidArgumentException('benefit_pattern_history');
    if (($leaf['kind']??null)!=='activity'||array_intersect_key($leaf,['operator'=>true,'value'=>true,'upper'=>true,'negated'=>true])||
        array_key_exists('negated',$history)||!is_array($leaf['metrics']??null)||
        achbotActivityPaymentScopeMode($leaf['metrics'])===null||
        !in_array($leaf['measure']??null,['count','quantity','sum','streak'],true))
        throw new InvalidArgumentException('benefit_pattern_history');
    $leaf+=['operator'=>'exactly','value'=>0];
    achbotAudienceActivityDefinition($leaf,time());
    if ($kind==='activity') return $leaf;
    $history['value']=$leaf;
    achbotCommercialConditionValidate($history,'subject');
    return $history;
}
function achbotBenefitPatternHistory(array $config): ?array {
    return ($config['benefit_pattern']['metric']??null)==='history'?($config['benefit_pattern']['history']??null):null;
}
function achbotBenefitHistoryValue(mysqli $db,array $history,string $mode,int $uid,int $now,bool $locked,?array $subject=null): ?int {
    $node=achbotBenefitHistoryNode($history,$mode);
    if ($node['kind']!=='activity'&&$subject===null) return null;
    return achbotAudienceActivityValues($db,$node['kind']==='activity'?$node:$node['value'],$now,[$uid],$locked,$subject)[$uid];
}
/** Only the proposed original event may extend retained history. A
 * service quote cannot know its own verified net debit until its final
 * price is settled, so a service savings/unit tier may use prior sum,
 * while a recharge can project its known original principal. */
function achbotBenefitCandidateSupported(array $pattern,string $mode): bool {
    if (($pattern['metric']??null)!=='history') return false;
    $history=$pattern['history']??[];
    $kind=$history['kind']??null;
    if (!in_array($kind,['activity','subject_activity'],true)) return false;
    $leaf=$kind==='activity'?$history:($history['value']??[]);
    $domain=achbotActivityPaymentScopeMode($leaf['metrics']??[]);
    return $mode==='topup'?
        $domain==='receipt'&&in_array($leaf['measure']??null,['count','sum','streak'],true):
        $domain==='service'&&in_array($leaf['measure']??null,$mode==='reward'?['count','quantity','streak','sum']:['count','quantity','streak'],true);
}
function achbotBenefitOccurrenceValidate(array $pattern,string $mode): void {
    if (array_key_exists('candidate',$pattern) &&
        ($pattern['candidate']!==true||!achbotBenefitCandidateSupported($pattern,$mode)))
        throw new InvalidArgumentException('benefit_pattern_candidate');
    if (!array_key_exists('cadence',$pattern)) return;
    $c=$pattern['cadence'];
    if (!is_array($c)||!in_array($c['kind']??null,['once','every','milestones'],true))
        throw new InvalidArgumentException('benefit_pattern_cadence');
    achbotAudienceFields($c,$c['kind']==='every'?['kind','interval']:['kind'],['cycle']);
    if ($c['kind']!=='once'&&empty($pattern['candidate']))
        throw new InvalidArgumentException('benefit_pattern_cadence_candidate');
    if ($c['kind']==='every') {
        achbotAudienceInt($c['interval'],1);
        $history=$pattern['history'];
        $leaf=$history['kind']==='activity'?$history:$history['value'];
        if (!in_array($leaf['measure'],['count','streak'],true))
            throw new InvalidArgumentException('benefit_pattern_cadence_measure');
    }
    if (array_key_exists('cycle',$c)) {
        if (!is_array($c['cycle'])) throw new InvalidArgumentException('benefit_pattern_cycle');
        achbotAudienceFields($c['cycle'],['anchor','seconds']);
        achbotAudienceInt($c['cycle']['anchor'],1);
        achbotAudienceInt($c['cycle']['seconds'],1);
    }
}
/** A cycle is an explicitly authored absolute anchor and fixed duration.
 * Rolling observation windows and edits to the schedule are NOT cycles. */
function achbotBenefitPatternCycle(array $pattern,int $now): ?array {
    $cycle=$pattern['cadence']['cycle']??null;
    if ($cycle===null) return ['identity'=>'lifetime','from'=>null];
    if ($now<$cycle['anchor']) return null;
    $elapsed=$now-$cycle['anchor'];
    $index=intdiv($elapsed,$cycle['seconds']);
    return ['identity'=>implode(':',[$cycle['anchor'],$cycle['seconds'],$index]),
        'from'=>$now-$elapsed%$cycle['seconds']];
}
function achbotBenefitPatternHistoryAt(array $config,int $now): ?array {
    $history=achbotBenefitPatternHistory($config);
    if ($history===null) return null;
    $cycle=achbotBenefitPatternCycle($config['benefit_pattern'],$now);
    if ($cycle===null) return null;
    if ($cycle['from']===null) return $history;
    $leaf=&$history;
    if ($history['kind']!=='activity') $leaf=&$history['value'];
    $old=$leaf['period']??null;
    $from=$cycle['from'];$to=$now;
    if (($old['kind']??null)==='rolling') $from=max($from,$now-$old['seconds']);
    elseif ($old!==null) {$from=max($from,$old['from']);$to=min($to,$old['to']);}
    if ($to<$from) return null;
    $leaf['period']=['kind'=>'absolute','from'=>$from,'to'=>$to];
    return $history;
}
function achbotBenefitCandidateNeedsPayment(array $config): bool {
    $p=$config['benefit_pattern']??[];
    if (empty($p['candidate'])) return false;
    $history=$p['history'];
    return isset(($history['kind']==='activity'?$history:$history['value'])['payment']);
}
function achbotBenefitCandidatePayment(array $q,string $mode,bool $automatic=false): ?array {
    $payment=$q['_payment']??($q['policy']['service_payment']??null);
    if ($mode==='topup') return $payment;
    if ($automatic) return ['method'=>$q['price']===0?null:'wallet','network'=>null,'network_known'=>true,'origin'=>'automatic'];
    if ($payment===null) return null;
    if (($q['price']??null)===0) return ['method'=>null,'network'=>null,'network_known'=>true,'origin'=>'free'];
    return $payment+['origin'=>$payment['method']==='wallet'?'wallet':'direct'];
}
function achbotBenefitCandidatePaymentFact(array $config,array $q,string $mode,bool $automatic=false): ?bool {
    if (!achbotBenefitCandidateNeedsPayment($config)) return true;
    $h=$config['benefit_pattern']['history'];
    $leaf=$h['kind']==='activity'?$h:$h['value'];
    return achbotPaymentScopeFact($leaf['payment'],achbotBenefitCandidatePayment($q,$mode,$automatic));
}
/** Project an eligible candidate WITHOUT inserting a successful event.
 * The historical scanner owns all past event qualification. The current
 * event independently has to match the same typed filters. */
function achbotBenefitCandidateQualifies(array $pattern,array $history,array $q,string $mode,int $now,?array $subject,bool $automatic=false): ?bool {
    if (empty($pattern['candidate'])) return true;
    $leaf=$history['kind']==='activity'?$history:$history['value'];
    if ($mode!=='topup') {
        $metric=achbotServiceSuccessMetric((string)($q['kind']??''),$automatic?'automatic_renewal':'checkout');
        if ($metric===null||!in_array($metric,$leaf['metrics'],true)) return false;
    }
    $scope=[];foreach ($leaf['scope']??[] as $field=>$ids) $scope[$field]=array_fill_keys($ids,true);
    $checks=[achbotAudienceScopeFact($scope,$q['server_id']??null,$q['plan_id']??null,$q['_category_id']??null),
        achbotAudiencePeriodFact($leaf['period']??null,$now,$now),
        achbotAudienceCalendarFact($leaf['calendar']??null,$now,$now),
        achbotBenefitCandidatePaymentFact(['benefit_pattern'=>$pattern],$q,$mode,$automatic)];
    if ($history['kind']!=='activity') {
        $checks[]=$subject===null?null:true;
        if (isset($history['admission'])) $checks[]=achbotCommercialConditionFact($history['admission'],['_subject'=>$subject['current']??[]]);
        if (!empty($history['continuous'])) $checks[]=achbotRenewConsentCurrentFact($subject['current']['consent']??[]);
    }
    $result=true;foreach ($checks as $check) $result=achbotAudienceCombineFact('all',$result,$check);
    return $result;
}
function achbotBenefitCandidateDelta(array $pattern,array $history,array $q): ?int {
    if (empty($pattern['candidate'])) return 0;
    $leaf=$history['kind']==='activity'?$history:$history['value'];
    return match($leaf['measure']) {
        'count','streak'=>1,
        'quantity'=>achbotAudienceActivityInteger($q['quantity']??null),
        'sum'=>achbotAudienceActivityInteger($q['price']??null),
        default=>null
    };
}
function achbotBenefitProjectedValue(array $pattern,array $history,?int $prior,array $q): ?int {
    if ($prior===null) return null;
    $delta=achbotBenefitCandidateDelta($pattern,$history,$q);
    return $delta===null||$prior>PHP_INT_MAX-$delta?null:$prior+$delta;
}
/** Scope follows the explicitly chosen history identity; for a normal
 * transaction/whole-customer history the beneficiary is the customer.
 * Only a stable verified subject, never a mutable plan or username, is
 * included in the scope digest. */
function achbotBenefitAwardDescriptor(array $pattern,array $selected,int $now,?array $subject=null): ?array {
    if (!isset($pattern['cadence'])) return null;
    $cycle=achbotBenefitPatternCycle($pattern,$now);
    if ($cycle===null) return null;
    $h=$pattern['history']??[];
    $scope='customer';
    if (in_array($h['kind']??null,['subject_activity','subject_topup_activity'],true)) {
        if ($subject===null||!is_array($subject['identity']??null)) return null;
        $mode=$h['kind']==='subject_topup_activity'?'reference':$h['identity'];
        $identity=['identity'=>$subject['identity']];
        if ($mode==='reference') $identity['order_id']=$subject['order_id'];
        $scope=$mode.':'.hash('sha256',achbotServiceJson($identity));
    }
    return ['scope'=>$scope,'cycle'=>$cycle['identity'],
        'milestone'=>$pattern['cadence']['kind']==='once'?'once':(string)$selected['value']];
}
/** A unique award identity is deliberately independent of mutable rule
 * revision and quoted effect. The quote carries the original descriptor;
 * the redemption journal owns its reservation and terminal lifetime. */
function achbotBenefitAwardKey(array $fact,int $uid): ?string {
    $pattern=$fact['terms']['config']['benefit_pattern']??[];
    $c=$pattern['cadence']??null;
    if ($c===null) {
        if (array_key_exists('award',$fact)) throw new RuntimeException('discount_award_original_conflict');
        return null;
    }
    $a=$fact['award']??null;$selected=$fact['pattern']??null;$id=$fact['id']??$fact['rule_id']??null;
    if (!is_int($id)||$id<=0||$uid<=0||!is_array($a)||!is_array($selected)||
        !is_int($selected['value']??null)||$selected['value']<0)
        throw new RuntimeException('discount_award_original_conflict');
    achbotAudienceFields($a,['scope','cycle','milestone']);
    $h=$pattern['history']??[];$scope=$h['kind']??null;
    $prefix=$scope==='subject_topup_activity'?'reference':($scope==='subject_activity'?$h['identity']:null);
    if (!is_string($a['scope']) || ($prefix===null?$a['scope']!=='customer':
        !preg_match('/\A'.preg_quote($prefix,'/').':[a-f0-9]{64}\z/D',$a['scope'])))
        throw new RuntimeException('discount_award_scope_conflict');
    $cy=$c['cycle']??null;
    if (!is_string($a['cycle'])||($cy===null?$a['cycle']!=='lifetime':
        !preg_match('/\A'.preg_quote($cy['anchor'].':'.$cy['seconds'].':','/').'(?:0|[1-9][0-9]*)\z/D',$a['cycle'])))
        throw new RuntimeException('discount_award_cycle_conflict');
    $milestone=$c['kind']==='once'?'once':(string)$selected['value'];
    if ($a['milestone']!==$milestone||achbotBenefitPatternSelect($pattern,$selected['value'])!==$selected)
        throw new RuntimeException('discount_award_milestone_conflict');
    return hash('sha256',achbotServiceJson([$id,$uid,$a['scope'],$a['cycle'],$a['milestone']]));
}
function achbotBenefitAwardAvailable(mysqli $db,array $fact,int $uid,bool $locked): bool {
    $key=achbotBenefitAwardKey($fact,$uid);
    return $key===null||achbotProviderRow($db,'SELECT id FROM discount_redemptions WHERE award_active_key=?'.($locked?' FOR UPDATE':''),'s',[$key])===null;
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
    if (!in_array($mode,['campaign','coupon','topup','reward'],true)) throw new InvalidArgumentException('benefit_pattern_mode');
    achbotAudienceFields($pattern,['kind','metric','tiers'],['maximum','history','candidate','cadence']);
    if ($pattern['kind']!=='tiers'||!in_array($pattern['metric'],achbotBenefitPatternMetrics($mode),true)||
        !is_array($pattern['tiers'])||!array_is_list($pattern['tiers'])||!$pattern['tiers'])
        throw new InvalidArgumentException('benefit_pattern_shape');
    if ($pattern['metric']==='history') {
        if (!is_array($pattern['history']??null)) throw new InvalidArgumentException('benefit_pattern_history');
        achbotBenefitHistoryNode($pattern['history'],$mode);
    } elseif (array_key_exists('history',$pattern)) throw new InvalidArgumentException('benefit_pattern_history');
    achbotBenefitOccurrenceValidate($pattern,$mode);
    $previous=-1;
    foreach ($pattern['tiers'] as $tier) {
        if (!is_array($tier)) throw new InvalidArgumentException('benefit_pattern_tier');
        achbotAudienceFields($tier,['threshold','effects'],[]);
        $threshold=achbotAudienceInt($tier['threshold']);
        if ($threshold<=$previous) throw new InvalidArgumentException('benefit_pattern_threshold_order');
        $previous=$threshold;
        $effects=$tier['effects'];
        if (!is_array($effects)||!$effects) throw new InvalidArgumentException('benefit_pattern_effects');
        achbotAudienceFields($effects,[],in_array($mode,['topup','reward'],true)?['money']:['money','days','volume']);
        if (array_key_exists('money',$effects)) {
            $m=$effects['money'];
            if (!is_array($m)) throw new InvalidArgumentException('benefit_pattern_money');
            achbotAudienceFields($m,['type','amount'],['cap']);
            if (!in_array($m['type'],['amount','percent'],true)) throw new InvalidArgumentException('promotion_price_domain');
            achbotAudienceInt($m['amount'],1,$m['type']==='percent'&&!in_array($mode,['topup','reward'],true)?100:2147483647);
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
    $cadence=$pattern['cadence']??null;
    if (($cadence['kind']??null)==='every' && ($value===0||$value%$cadence['interval']!==0)) return null;
    $chosen=null;
    foreach ($pattern['tiers'] as $row) {
        if ($row['threshold']>$value) break;
        $chosen=$row;
    }
    if (($cadence['kind']??null)==='milestones' && ($chosen===null||$value!==$chosen['threshold'])) return null;
    return $chosen===null?null:['metric'=>$pattern['metric'],'value'=>$value,'threshold'=>$chosen['threshold'],'effects'=>$chosen['effects']];
}
/** Next reachable count threshold, not a reservation or prediction.
 * Only the explicitly candidate-inclusive count/streak contract supports
 * this projection. All other metrics remain ordinary quote evaluations. */
function achbotBenefitPatternNextCount(array $pattern,int $prior): ?int {
    if (($pattern['metric']??null)!=='history'||empty($pattern['candidate'])||$prior<0||$prior===PHP_INT_MAX) return null;
    $h=$pattern['history'];$leaf=$h['kind']==='activity'?$h:$h['value'];
    if (!in_array($leaf['measure'],['count','streak'],true)) return null;
    $minimum=$prior+1;$cadence=$pattern['cadence']??[];
    if (($cadence['kind']??null)==='milestones') {
        foreach ($pattern['tiers'] as $tier)
            if ($tier['threshold']>=$minimum) return $tier['threshold'];
        return null;
    }
    $next=max($minimum,$pattern['tiers'][0]['threshold']);
    if (($cadence['kind']??null)==='every') {
        $interval=$cadence['interval'];$rem=$next%$interval;
        $add=$rem===0?0:$interval-$rem;
        if ($next>PHP_INT_MAX-$add) return null;
        $next+=$add;
    } elseif (!isset($cadence['kind'])&&$prior>=$pattern['tiers'][0]['threshold']) {
        // For a repeating tier show progress towards the next increase.
        $next=null;
        foreach ($pattern['tiers'] as $tier)
            if ($tier['threshold']>=$minimum) {$next=$tier['threshold'];break;}
        if ($next===null) return null;
    }
    return achbotBenefitPatternSelect($pattern,$next)===null?null:$next;
}
function achbotBenefitPatternResolve(array $terms,array $base,?int $historyValue=null): ?array {
    $pattern=$terms['config']['benefit_pattern']??null;
    if ($pattern===null) return null;
    achbotBenefitPatternValidate($pattern,$terms['mode'],$terms['config']['routes']??[]);
    $value=$pattern['metric']==='history'?$historyValue:achbotBenefitPatternCurrentValue($pattern,$base);
    return $value===null?null:achbotBenefitPatternSelect($pattern,$value);
}
/** Historical quote/receipt replay uses the retained original value, not
 * a fresh query of a rolling window. Admission independently evaluates
 * the actual current value under the original owner lock. */
function achbotBenefitPatternOriginalSelection(array $terms,array $base,mixed $selected): ?array {
    $history=achbotBenefitPatternHistory($terms['config']??[]);
    $value=$history!==null&&is_array($selected)?($selected['value']??null):null;
    if ($value!==null&&(!is_int($value)||$value<0)) throw new InvalidArgumentException('benefit_pattern_value');
    $actual=achbotBenefitPatternResolve($terms,$base,$value);
    if ($actual!==$selected || (isset($terms['config']['benefit_pattern'])&&$actual===null))
        throw new InvalidArgumentException('benefit_pattern_original_selection');
    return $actual;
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
