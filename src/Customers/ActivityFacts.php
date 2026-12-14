<?php
declare(strict_types=1);

if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Finance/ServiceHistory.php';

/** Typed measures over original successful activity. Execution uses bounded
 * user pages, not one query per customer, and the same fact reader for
 * locked single-customer admission and set/preview selection. */
function achbotAudienceActivityMeasures(): array {
    return ['count','quantity','sum','mean','first_age','last_age','first_time','last_time','last_gap','mean_gap','median_gap','streak'];
}
function achbotActivityPaymentScopeMode(array $metrics): ?string {
    if (in_array($metrics,[['credited_topup'],['credited_payment']],true)) return 'receipt';
    return $metrics&&!array_diff($metrics,array_keys(achbotServiceSuccessMetrics()))?'service':null;
}
function achbotAudienceActivityDefinition(array $node,int $now): array {
    achbotAudienceFields($node,['kind','metrics','measure','operator','value'],['upper','period','scope','payment','calendar','max_gap_seconds','break_metrics']);
    $metrics=$node['metrics'];
    if (!is_array($metrics)||!array_is_list($metrics)||!$metrics ||
        count(array_filter($metrics,'is_string'))!==count($metrics) ||
        array_diff($metrics,array_merge(array_keys(achbotServiceHistoryTypes()),array_keys(achbotServiceSuccessMetrics()),['topup','credited_topup','credited_payment'])) ||
        count(array_unique($metrics))!==count($metrics))
        throw new InvalidArgumentException('audience_activity_metrics');
    if (!is_string($node['measure']) || !in_array($node['measure'],achbotAudienceActivityMeasures(),true))
        throw new InvalidArgumentException('audience_activity_measure');
    $measure=$node['measure'];$verified=achbotActivityPaymentScopeMode($metrics)!==null;
    if (($measure==='streak'||array_key_exists('calendar',$node))&&!$verified)
        throw new InvalidArgumentException('audience_activity_verified_event_required');
    if (array_key_exists('break_metrics',$node)) {
        $breaks=$node['break_metrics'];
        if ($measure!=='streak'||achbotActivityPaymentScopeMode($metrics)!=='service'||
            !is_array($breaks)||!array_is_list($breaks)||!$breaks||
            count(array_filter($breaks,'is_string'))!==count($breaks)||
            count(array_unique($breaks))!==count($breaks)||
            array_diff($breaks,array_keys(achbotServiceSuccessMetrics()))||array_intersect($breaks,$metrics))
            throw new InvalidArgumentException('audience_activity_break_metrics');
    }
    if (array_key_exists('max_gap_seconds',$node)) {
        if ($measure!=='streak') throw new InvalidArgumentException('audience_activity_gap_measure');
        achbotAudienceInt($node['max_gap_seconds'],1,intdiv(PHP_INT_MAX,1000000));
    }
    if (array_key_exists('calendar',$node)) {
        if (!is_array($node['calendar'])) throw new InvalidArgumentException('audience_activity_calendar');
        achbotAudienceCalendarValidate($node['calendar']);
    }
    if ($measure==='quantity' && $metrics!==['buy'] && $metrics!==['success_buy'])
        throw new InvalidArgumentException('audience_activity_quantity');
    foreach (achbotServiceSuccessMetrics() as $metric=>[$legacy])
        if (in_array($metric,$metrics,true) && in_array($legacy,$metrics,true))
            throw new InvalidArgumentException('audience_activity_duplicate_original');
    // Incoming Wallet credit and outgoing service expenditure are distinct
    // economic measures; adding them is not a meaningful net amount.
    $incoming=array_intersect($metrics,['topup','credited_topup','credited_payment']);
    if (in_array('credited_payment',$metrics,true)&&count($metrics)!==1)
        throw new InvalidArgumentException('audience_activity_duplicate_original');
    if (array_key_exists('payment',$node)) {
        $mode=achbotActivityPaymentScopeMode($metrics);
        if ($mode===null||!is_array($node['payment']))
            throw new InvalidArgumentException('audience_activity_payment_scope');
        require_once __DIR__.'/../Finance/PaymentMethodFacts.php';
        achbotPaymentScopeValidate($node['payment'],$mode==='receipt');
    }
    // These are two different evidence bases for the SAME original
    // recharge invoice; do not count a single receipt twice.
    if (count($incoming)>1 || (in_array($measure,['sum','mean'],true) && $incoming && count($metrics)!==1))
        throw new InvalidArgumentException('audience_activity_money_basis');
    achbotAudienceMeasureFields($node);
    if (isset($node['scope'])) {
        if (!is_array($node['scope'])) throw new InvalidArgumentException('audience_activity_scope');
        achbotAudienceFields($node['scope'],[],['servers','plans','categories']);
        foreach ($node['scope'] as $ids) achbotAudienceIds($ids);
        if ($incoming) throw new InvalidArgumentException('audience_activity_scope');
    } elseif (array_key_exists('scope',$node)) throw new InvalidArgumentException('audience_activity_scope');
    return $node;
}

function achbotAudienceMeasureFields(array $node): void {
    achbotAudienceInt($node['value']);
    if (!is_string($node['operator'])) throw new InvalidArgumentException('audience_comparison');
    if ($node['operator']==='between') {
        if (!array_key_exists('upper',$node)) throw new InvalidArgumentException('audience_activity_range');
        achbotAudienceInt($node['upper'],$node['value']);
    } else {
        achbotAudienceCompare($node['operator']);
        if (array_key_exists('upper',$node)) throw new InvalidArgumentException('audience_activity_range');
    }
    if (isset($node['period'])) {
        $period=$node['period'];
        if (!is_array($period)) throw new InvalidArgumentException('audience_activity_period');
        if (($period['kind']??null)==='rolling') {
            achbotAudienceFields($period,['kind','seconds']);
            achbotAudienceInt($period['seconds'],1);
        } elseif (($period['kind']??null)==='absolute') {
            achbotAudienceFields($period,['kind','from','to']);
            achbotAudienceInt($period['from'],1);
            achbotAudienceInt($period['to'],$period['from']);
        } else throw new InvalidArgumentException('audience_activity_period');
    } elseif (array_key_exists('period',$node)) throw new InvalidArgumentException('audience_activity_period');
}
function achbotAudiencePeriodFact(?array $period,?int $ts,int $now): ?bool {
    if ($period===null) return true;
    if ($ts===null||$ts<=0||$ts>$now) return null;
    $from=$period['kind']==='rolling'?$now-$period['seconds']:$period['from'];
    $to=$period['kind']==='rolling'?$now:$period['to'];
    return $ts>=$from && $ts<=$to;
}
function achbotAudienceCalendarZone(string $id): DateTimeZone {
    static $zones=null,$objects=[];
    $zones??=array_fill_keys(DateTimeZone::listIdentifiers(DateTimeZone::ALL_WITH_BC),true);
    if (!isset($zones[$id])) throw new InvalidArgumentException('audience_activity_timezone');
    return $objects[$id]??=new DateTimeZone($id);
}
/** Calendar is an optional independent filter on a verified actual event.
 * ISO weekdays refer to the local start day of an overnight window.
 * Start inclusive/end exclusive, both occurrences of a repeated DST
 * wall-clock time included. No invented UTC offset or request time. */
function achbotAudienceCalendarValidate(array $c): void {
    achbotAudienceFields($c,['timezone'],['weekdays','start','end']);
    if (!is_string($c['timezone'])) throw new InvalidArgumentException('audience_activity_timezone');
    achbotAudienceCalendarZone($c['timezone']);
    if (array_key_exists('weekdays',$c)) {
        $days=$c['weekdays'];
        if (!is_array($days)||!array_is_list($days)||!$days)
            throw new InvalidArgumentException('audience_activity_weekdays');
        foreach ($days as $d) achbotAudienceInt($d,1,7);
        if (count(array_unique($days))!==count($days)) throw new InvalidArgumentException('audience_activity_weekdays');
    }
    if (array_key_exists('start',$c)!==array_key_exists('end',$c))
        throw new InvalidArgumentException('audience_activity_hours');
    if (array_key_exists('start',$c)) {
        achbotAudienceInt($c['start'],0,86399);achbotAudienceInt($c['end'],0,86400);
        if ($c['start']===$c['end']) throw new InvalidArgumentException('audience_activity_hours');
    }
}
function achbotAudienceCalendarFact(?array $c,?int $ts,int $now): ?bool {
    if ($c===null || (!isset($c['weekdays'])&&!isset($c['start']))) return true;
    if ($ts===null||$ts<=0||$ts>$now) return null;
    $local=(new DateTimeImmutable('@'.$ts))->setTimezone(achbotAudienceCalendarZone($c['timezone']));
    $day=(int)$local->format('N');
    if (isset($c['start'])) {
        $s=(int)$local->format('G')*3600+(int)$local->format('i')*60+(int)$local->format('s');
        if ($c['start']<$c['end']) {
            if ($s<$c['start']||$s>=$c['end']) return false;
        } else {
            if ($s<$c['start']) {
                if ($s>=$c['end']) return false;
                $day=$day===1?7:$day-1;
            }
        }
    }
    return !isset($c['weekdays'])||in_array($day,$c['weekdays'],true);
}

function achbotAudienceScopeFact(array $scope,mixed $server,mixed $plan,mixed $category): ?bool {
    $unknown=false;
    foreach (['servers'=>$server,'plans'=>$plan,'categories'=>$category] as $key=>$value) {
        if (!isset($scope[$key])) continue;
        $v=achbotAudienceActivityInteger($value);
        if ($v===null||$v===0) $unknown=true;
        elseif (!isset($scope[$key][$v])) return false;
    }
    return $unknown?null:true;
}
function achbotAudienceLowerBoundFact(int $lower,bool $unknown,array $node): ?bool {
    if (!$unknown) return achbotAudienceRatioCompare($lower,1,$node);
    if ($node['operator']==='at_least' && $lower>=$node['value']) return true;
    if (in_array($node['operator'],['at_most','exactly'],true) && $lower>$node['value']) return false;
    if ($node['operator']==='between' && $lower>$node['upper']) return false;
    return null;
}
/** Compare exact nonnegative rational measures without rounding or multiplying
 * a large monetary threshold by a large sample count. */
function achbotAudienceRatioCompare(int $numerator,int $denominator,array $node): ?bool {
    if ($denominator<=0) return null;
    $whole=intdiv($numerator,$denominator);$rem=$numerator%$denominator;
    $cmp=static fn(int $v):int=>($whole<=>$v) ?: ($rem===0?0:1);
    $c=$cmp($node['value']);
    return match($node['operator']) {
        'at_least'=>$c>=0,'at_most'=>$c<=0,'exactly'=>$c===0,
        'between'=>$c>=0&&$cmp($node['upper'])<=0
    };
}
function achbotAudienceActivityAdd(int $a,int $b): int {
    if ($a<0||$b<0||$a>PHP_INT_MAX-$b) throw new RuntimeException('audience_activity_numeric_capacity');
    return $a+$b;
}
function achbotAudienceActivityInteger(mixed $value): ?int {
    if (is_int($value)) return $value>=0?$value:null;
    if (!is_string($value) || !preg_match('/^[0-9]+$/D',$value)) return null;
    return achbotCustomerHistoryInteger(ltrim($value,'0')?:'0');
}
function achbotAudienceActivityChronological(string $measure): bool {
    return in_array($measure,['first_age','last_age','first_time','last_time','last_gap','mean_gap','median_gap'],true);
}
function achbotAudienceActivityAccumulator(): array {
    return ['unknown'=>false,'count'=>0,'total'=>0,'first'=>null,'last'=>null,'last_gap'=>null,'gaps'=>[],
        'streak_previous_us'=>null,'streak_unplaced'=>false];
}
/** Integral history is shared by comparisons and exact benefit bases.
 * A provable lower bound is enough for some audience predicates, but
 * must never be mistaken for the exact next tier or milestone. */
function achbotAudienceActivityIntegralBound(array $a,array $node,int $now): array {
    $m=$node['measure'];
    if ($m==='streak') {
        // A legacy/corrupt possible event without a known position can
        // break a suffix anywhere. Never turn that into an exact streak.
        if ($a['streak_unplaced']) return [0,true];
        $end=min($now,$node['period']['to']??$now);
        if (isset($node['max_gap_seconds']) && $a['streak_previous_us']!==null &&
            $end-intdiv($a['streak_previous_us'],1000000)>$node['max_gap_seconds'])
            return [0,false];
        return [$a['count'],$a['unknown']];
    }
    if (!in_array($m,['count','quantity','sum'],true))
        throw new LogicException('audience_activity_integral_measure');
    return [$m==='count'?$a['count']:$a['total'],$a['unknown']];
}
function achbotAudienceActivityExactValue(array $a,array $node,int $now): ?int {
    [$value,$unknown]=achbotAudienceActivityIntegralBound($a,$node,$now);
    return $unknown?null:$value;
}
function achbotAudienceActivityResult(array $a,array $node,int $now): ?bool {
    $n=$a['count'];$m=$node['measure'];
    if (in_array($m,['count','quantity','sum','streak'],true)) {
        [$value,$unknown]=achbotAudienceActivityIntegralBound($a,$node,$now);
        return achbotAudienceLowerBoundFact($value,$unknown,$node);
    }
    if ($a['unknown']) return null;
    $den=1;$value=null;
    switch ($m) {
        case 'mean':$value=$a['total'];$den=$n;break;
        case 'first_age':$value=$a['first']===null?null:$now-$a['first'];break;
        case 'last_age':$value=$a['last']===null?null:$now-$a['last'];break;
        case 'first_time':$value=$a['first'];break;
        case 'last_time':$value=$a['last'];break;
        case 'last_gap':$value=$a['last_gap'];break;
        case 'mean_gap':if ($n>1) {$value=$a['last']-$a['first'];$den=$n-1;}break;
        case 'median_gap':
            if ($a['gaps']) {
                sort($a['gaps'],SORT_NUMERIC);$k=count($a['gaps']);$i=intdiv($k,2);
                if ($k%2) $value=$a['gaps'][$i];
                else {
                    // Compare the sum of the two central values over two.
                    // Timestamp values are bounded by the observation instant.
                    $value=achbotAudienceActivityAdd($a['gaps'][$i-1],$a['gaps'][$i]);$den=2;
                }
            }
            break;
    }
    return $value===null?null:achbotAudienceRatioCompare($value,$den,$node);
}
/** A known mismatch dominates incomplete scope or time evidence; an
 * otherwise possible event is UNKNOWN, not proof of absence. Historical
 * category is explicitly the current category of the original plan ID. */
function achbotAudienceActivityObserve(array &$a,array $node,int $now,array $scope,?int $ts,mixed $server,mixed $plan,mixed $category,mixed $amount,mixed $quantity,bool $proven=true): void {
    $measure=$node['measure'];$period=$node['period']??null;
    $scopeFact=achbotAudienceScopeFact($scope,$server,$plan,$category);
    $periodFact=achbotAudiencePeriodFact($period,$ts,$now);
    $calendarFact=achbotAudienceCalendarFact($node['calendar']??null,$ts,$now);
    if ($scopeFact===false||$periodFact===false||$calendarFact===false) return;
    $chronological=achbotAudienceActivityChronological($measure);$timed=$period!==null||$chronological||isset($node['calendar']);
    $validTime=$ts!==null&&$ts>0&&$ts<=$now;
    if (!$proven||$scopeFact===null||$periodFact===null||$calendarFact===null||($timed&&!$validTime)) {$a['unknown']=true;return;}
    $a['count']=achbotAudienceActivityAdd($a['count'],1);
    if (in_array($measure,['sum','mean','quantity'],true)) {
        $v=achbotAudienceActivityInteger($measure==='quantity'?$quantity:$amount);
        if ($v===null) {$a['unknown']=true;return;}
        $a['total']=achbotAudienceActivityAdd($a['total'],$v);
    }
    if ($chronological) {
        if ($a['first']===null) $a['first']=$ts;
        if ($a['last']!==null) {
            $gap=$ts-$a['last'];
            if ($gap<0) throw new RuntimeException('audience_activity_order');
            $a['last_gap']=$gap;
            if ($measure==='median_gap') $a['gaps'][]=$gap;
        }
        $a['last']=$ts;
    }
}
/** Count the current consecutive qualifying suffix of the selected event
 * stream, not all matching events. Scope/period select the universe;
 * payment/calendar qualifications may break it. Unknown timed events
 * leave only a lower bound until a later proven break. A proven time
 * gap resets that ambiguity. Unknown untimed events remain unplaced. */
function achbotAudienceStreakObserve(array &$a,array $node,int $now,array $scope,?int $ts,?int $us,
    mixed $server,mixed $plan,mixed $category,bool $proven,?bool $matched,?bool $breakBefore=false): void {
    $s=achbotAudienceScopeFact($scope,$server,$plan,$category);
    $p=achbotAudiencePeriodFact($node['period']??null,$ts,$now);
    if ($s===false||$p===false) return;
    if (!$proven||$ts===null||$us===null||$us<=0||$ts!==intdiv($us,1000000)||$ts>$now) {
        $a['streak_unplaced']=true;return;
    }
    $previous=$a['streak_previous_us'];
    if ($previous!==null) {
        if ($us<$previous) throw new RuntimeException('audience_activity_order');
        if (isset($node['max_gap_seconds'])&&$us-$previous>$node['max_gap_seconds']*1000000) {
            $a['count']=0;$a['unknown']=false;
        }
    }
    // The retained admission may prove an ended entitlement before
    // this success. Reset prior successes, not the success itself.
    // An unknown boundary cannot prove continuity through that event.
    if ($breakBefore!==false) {
        $possiblePrior=$a['count']>0||$a['unknown'];
        $a['count']=0;
        $a['unknown']=($breakBefore===null||$s!==true||$p!==true)&&$possiblePrior;
    }
    $a['streak_previous_us']=$us;
    $qualified=$s===true&&$p===true?
        achbotAudienceCombineFact('all',$matched,achbotAudienceCalendarFact($node['calendar']??null,$ts,$now)):null;
    if ($qualified===true) $a['count']=achbotAudienceActivityAdd($a['count'],1);
    else {$a['count']=0;$a['unknown']=$qualified===null;}
}

/** Known current opt-out excludes every possible historical anchor,
 * even if its exact event instant is unavailable. */
function achbotAudienceSubjectContinuousAt(array $subject,?int $instant): ?bool {
    $consent=$subject['current']['consent']??[];
    $current=achbotRenewConsentCurrentFact($consent);
    if ($current!==true) return $current;
    $clock=$subject['current']['admitted_at_us']??null;
    return is_int($clock)&&$instant!==null?
        achbotRenewConsentContinuousFact($consent,$instant,$clock):null;
}

/** A single stream per bounded physical user page; each source locks only
 * the requested owners in definitive admission. SQL sorting merges native
 * checkout and automatic renewal events. The PHP stream retains one
 * customer's interval distribution, never a second membership store. */
function achbotAudienceActivityFacts(mysqli $db,array $node,int $now,array $uids,bool $locked,?array $subject=null): array {
    return achbotAudienceActivityRead($db,$node,$now,$uids,$locked,$subject,'achbotAudienceActivityResult');
}
/** Exact, verified retained values, independent of a comparison threshold.
 * A missing/corrupt possible event remains UNKNOWN even if a lower bound
 * could prove a Boolean predicate. No speculative candidate is counted. */
function achbotAudienceActivityValues(mysqli $db,array $node,int $now,array $uids,bool $locked,?array $subject=null): array {
    achbotAudienceActivityDefinition($node,$now);
    if (achbotActivityPaymentScopeMode($node['metrics'])===null ||
        !in_array($node['measure'],['count','quantity','sum','streak'],true))
        throw new InvalidArgumentException('audience_activity_verified_integral_measure');
    return achbotAudienceActivityRead($db,$node,$now,$uids,$locked,$subject,'achbotAudienceActivityExactValue');
}
function achbotAudienceActivityRead(mysqli $db,array $node,int $now,array $uids,bool $locked,?array $subject,callable $project): array {
    if (!$uids) return [];
    $uids=achbotAudienceIds(array_values(array_unique($uids,SORT_REGULAR)));
    $empty=$project(achbotAudienceActivityAccumulator(),$node,$now);
    $result=array_fill_keys($uids,$empty);
    $scope=[];foreach ($node['scope']??[] as $field=>$ids) $scope[$field]=array_fill_keys($ids,true);
    $measure=$node['measure'];$chronological=achbotAudienceActivityChronological($measure);$streak=$measure==='streak';
    $topupAnchor=($subject['mode']??null)==='topup_anchor';
    // A proven opt-out invalidates every historical consent anchor.
    // It cannot be contradicted by an unpositioned historical event.
    if (($topupAnchor||!empty($subject['continuous']))&&
        achbotRenewConsentCurrentFact($subject['current']['consent']??[])===false) return $result;
    $resetOnEnd=$streak&&!empty($subject['reset_on_end']);
    $currentEnded=$resetOnEnd?($subject['current']['entitlement']['ended']??null):false;
    if ($currentEnded===true) return $result;
    if ($topupAnchor && $node['metrics']!==['credited_topup']) throw new LogicException('audience_topup_anchor_metrics');
    $timed=$chronological||$streak||isset($node['period'])||isset($node['calendar']);
    $sources=achbotServiceActivitySources([...$node['metrics'],...($node['break_metrics']??[])],$locked,in_array($measure,['sum','mean'],true),isset($node['payment']));
    $sql=[];$params=[];
    foreach ($sources as $source) {
        [$owner,$values]=achbotAudienceIn($source['owner'],$uids);
        $category=isset($scope['categories'])?
            '(SELECT sp.catid FROM server_plans sp WHERE sp.id=('.$source['plan'].')'.($locked?' FOR UPDATE':'').')':'NULL';
        // MariaDB can expose FLOOR of an unsigned BIGINT expression as
        // a binary-protocol DOUBLE. Normalize the common timestamp to the
        // signed integer seconds domain before UNION and PHP observation.
        $date=$timed?'CAST(FLOOR('.$source['date'].') AS SIGNED)':'NULL';
        $server=isset($scope['servers'])?$source['server']:'NULL';
        $plan=isset($scope['plans'])?$source['plan']:'NULL';
        $quantity=$measure==='quantity'?$source['quantity']:'NULL';
        // The shared UNION contains JSON text from proven-credit sources
        // and NULL from ordinary service history. Give both the same
        // explicit charset/collation, independent of session defaults and
        // MariaDB's version-specific JSON expression coercibility.
        $evidence="CAST(".($source['evidence']??'NULL')." AS CHAR CHARACTER SET utf8mb4) COLLATE utf8mb4_bin";
        $proofKind=(int)($source['proof_kind']??0);
        $us=($streak||$topupAnchor)?'CAST('.($source['event_us']??'NULL').' AS SIGNED)':'NULL';
        $eventId=$streak?($source['event_id']??'NULL'):'NULL';
        $sql[]='(SELECT '.$source['owner'].' AS uid,'.$date.' AS ts,'.$us.' AS event_us,'.$eventId.' AS event_id,'.
            $server.' AS server_id,'.$plan.' AS plan_id,'.$category.' AS category_id,'.
            $source['amount'].' AS amount,'.$quantity.' AS quantity,'.$proofKind.' AS proof_kind,'.$evidence.' AS evidence FROM '.$source['from'].
            ' WHERE ('.$owner.') AND ('.$source['predicate'].')'.($locked?' FOR UPDATE':'').')';
        array_push($params,...$values);
    }
    $stmt=achbotProviderStatement($db,implode(' UNION ALL ',$sql).' ORDER BY uid'.($streak?',event_us,event_id,proof_kind':($chronological?',ts':'')),str_repeat('i',count($params)),$params);
    $last=null;$a=achbotAudienceActivityAccumulator();
    try {
        if (!$stmt->bind_result($uid,$ts,$eventUs,$eventId,$server,$plan,$category,$amount,$quantity,$proofKind,$evidence))
            throw new RuntimeException('audience_activity_read');
        while (($ok=$stmt->fetch())===true) {
            $id=(int)$uid;
            if (!array_key_exists($id,$result)) throw new RuntimeException('audience_activity_identity');
            if ($last!==$id) {
                if ($last!==null) $result[$last]=$project($a,$node,$now);
                $last=$id;$a=achbotAudienceActivityAccumulator();
            }
            $proven=true;$matched=true;$membership=true;$fact=null;$breakBefore=false;
            if ((int)$proofKind===1) {
                $receipt=is_string($evidence)?achbotVerifiedReceiptActivityFact($evidence,in_array('credited_topup',$node['metrics'],true)):null;
                $amount=$receipt['amount']??null;$proven=$receipt!==null;
                if (!$proven) $ts=null;
                if (isset($node['payment'])) {
                    $matched=achbotPaymentScopeFact($node['payment'],$receipt);
                }
                if ($topupAnchor) {
                    // Credit belongs to the wallet owner, never to a particular
                    // debit. Compare its original ledger time to the exact
                    // subscription's current uninterrupted consent interval.
                    $instant=$proven?achbotAudienceActivityInteger($eventUs):null;
                    $matched=achbotAudienceCombineFact('all',$matched,
                        achbotAudienceSubjectContinuousAt($subject,$instant));
                }
            } elseif ((int)$proofKind===2) {
                try {$row=is_string($evidence)?json_decode($evidence,true,64,JSON_THROW_ON_ERROR):null;}
                catch (JsonException $e) {$row=null;}
                $fact=is_array($row)?achbotServiceFullSuccessFact($row):null;
                $proven=$fact!==null;
                if ($proven) {
                    $amount=$fact['net'];$quantity=$fact['quantity'];
                    if ($subject!==null) {
                        $membership=achbotServiceSubjectHistoryMatch($subject,$fact,$subject['mode']);
                        if ($membership===false) continue;
                    }
                    if (isset($node['break_metrics'])) {
                        // Only verified outcomes of explicitly selected reset
                        // routes enter the sequence as a known nonqualification.
                        $metric=achbotServiceSuccessMetric($fact['kind'],$fact['command_kind']);
                        $matched=$metric===null?null:in_array($metric,$node['metrics'],true);
                    }
                    if (isset($node['payment'])) {
                        $matched=achbotAudienceCombineFact('all',$matched,
                            achbotPaymentScopeFact($node['payment'],achbotServiceSuccessPaymentFact($row,$fact)));
                    }
                } else {
                    // A corrupt original quote cannot establish even a
                    // negative target/window match from its JSON fields.
                    $ts=$server=$plan=$category=null;
                }
            } elseif ((int)$proofKind===3) {
                $proven=false;
            }
            if ($subject!==null&&$fact!==null&&$proven&&((int)$proofKind===2)) {
                if (isset($subject['admission']))
                    $matched=achbotAudienceCombineFact('all',$matched,
                        achbotCommercialConditionFact($subject['admission'],['_subject'=>$fact['subject']]));
                if (!empty($subject['continuous'])) {
                    $matched=achbotAudienceCombineFact('all',$matched,
                        achbotAudienceSubjectContinuousAt($subject,$fact['successful_at_us']));
                }
                if ($resetOnEnd) $breakBefore=$membership===true?($fact['subject']['entitlement']['ended']??null):null;
                if ($membership===null) $matched=null;
            }
            if ($streak) {
                achbotAudienceStreakObserve($a,$node,$now,$scope,achbotAudienceActivityInteger($ts),
                    achbotAudienceActivityInteger($eventUs),$server,$plan,$category,$proven,$matched,$breakBefore);
            } else {
                if ($matched===false) continue;
                achbotAudienceActivityObserve($a,$node,$now,$scope,achbotAudienceActivityInteger($ts),$server,$plan,$category,$amount,$quantity,$proven&&$matched===true);
            }
        }
        if ($ok===false || $stmt->errno) throw new RuntimeException('audience_activity_read');
        if ($last!==null) $result[$last]=$project($a,$node,$now);
    } finally {$stmt->close();}
    if ($resetOnEnd&&$currentEnded===null) {
        // Either the current entitlement is ended (zero streak), or
        // the retained suffix applies. Only their common truth is proven.
        foreach ($result as &$fact) if ($fact!==$empty) $fact=null;
        unset($fact);
    }
    return $result;
}
