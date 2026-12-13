<?php
declare(strict_types=1);

if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/HistoryFacts.php';
require_once __DIR__.'/../Presentation/Text.php';

/**
 * Product-local customer facts, not payment-method or advertising permission.
 * The same typed condition compiles for one user, count and keyset selection.
 * Only source-owned SQL fragments can become query text; every configured
 * value is a parameter. A SQL NULL represents unknown, not a negative fact.
 */
function achbotAudienceFields(array $node,array $required,array $optional=[]): void {
    if (array_diff($required,array_keys($node)) || array_diff(array_keys($node),array_merge($required,$optional)))
        throw new InvalidArgumentException('audience_fields');
}
function achbotAudienceInt(mixed $n,int $minimum=0,int $maximum=PHP_INT_MAX): int {
    if (!is_int($n) || $n<$minimum || $n>$maximum)
        throw new InvalidArgumentException('audience_integer');
    return $n;
}
function achbotAudienceDays(mixed $n): int {
    return achbotAudienceInt($n,0,intdiv(PHP_INT_MAX,86400));
}
function achbotAudienceIds(mixed $ids): array {
    if (!is_array($ids) || !array_is_list($ids) || !$ids)
        throw new InvalidArgumentException('audience_ids');
    foreach ($ids as $id) achbotAudienceInt($id,1);
    return array_values(array_unique($ids,SORT_REGULAR));
}
function achbotAudienceIn(string $column,array $ids): array {
    $ids=achbotAudienceIds($ids);
    return [$column.' IN ('.implode(',',array_fill(0,count($ids),'?')).')',$ids];
}
function achbotAudienceJoin(string $operator,array $parts): array {
    if (!$parts) throw new InvalidArgumentException('audience_empty_group');
    $sql=[];$params=[];
    foreach ($parts as [$fragment,$values]) {
        $sql[]='('.$fragment.')';
        array_push($params,...$values);
    }
    return ['('.implode(' '.$operator.' ',$sql).')',$params];
}

/** Exact optional scope; selected dimensions are AND, values within are OR.
 * Categories mean the actual current plan category, not implicit descendants. */
function achbotAudienceOrderScope(array $scope): array {
    achbotAudienceFields($scope,[],['servers','plans','categories']);
    $parts=[];
    foreach (['servers'=>'o.server_id','plans'=>'o.fileid','categories'=>'sp.catid'] as $field=>$column) {
        if (!array_key_exists($field,$scope)) continue;
        [$sql,$params]=achbotAudienceIn($column,achbotAudienceIds($scope[$field]));
        if ($field==='categories')
            $sql='EXISTS (SELECT 1 FROM server_plans sp WHERE sp.id=o.fileid AND '.$sql.')';
        $parts[]=[$sql,$params];
    }
    return $parts?achbotAudienceJoin('AND',$parts):['1',[]];
}
function achbotAudienceOrderStatus(string $mode,int $now,int $days): array {
    $condition=match($mode) {
        'stored'=>'1',
        'valid'=>'o.status=1 AND (o.expire_date=0 OR o.expire_date>?)',
        'expired'=>'o.expire_date>0 AND o.expire_date<=?',
        'expiring'=>'o.status=1 AND o.expire_date>? AND o.expire_date<=?',
        default=>throw new InvalidArgumentException('audience_subscription_status')
    };
    $params=[];
    if ($mode!=='stored') $params[]=$now;
    if ($mode==='expiring') {
        // No arbitrary horizon; clamp only to the representable expiry
        // timestamp of the actual database field.
        $remaining=max(0,2147483647-$now);
        $params[]=$days>intdiv($remaining,86400)?2147483647:$now+$days*86400;
    }
    return [$condition,$params];
}
function achbotAudienceOrderExists(string $mode,array $scope,int $now,int $days,bool $final): array {
    [$where,$params]=achbotAudienceOrderScope($scope);
    [$condition,$timeParams]=achbotAudienceOrderStatus($mode,$now,$days);
    array_push($params,...$timeParams);
    return ['EXISTS (SELECT 1 FROM orders_list o'.($final?' FORCE INDEX (idx_orders_userid_v1)':'').
        ' WHERE o.userid=u.userid AND '.$where.' AND '.$condition.($final?' LIMIT 1 FOR UPDATE':'').')',$params];
}
function achbotAudienceCompare(string $operator): string {
    return match($operator) {
        'at_least'=>'>=','at_most'=>'<=','exactly'=>'=',
        default=>throw new InvalidArgumentException('audience_comparison')
    };
}

/** Build a count or sum from the same activity/sales facts used by the
 * established reports. A windowed predicate is UNKNOWN if a qualifying
 * original fact has no reliable request instant. All-time retains it.
 * Each locking subquery reads only its indexed customer range. */
function achbotAudienceAggregate(array $sources,string $operator,int $threshold,
    int $days,int $now,bool $final,bool $strictDates=true,bool $money=false): array {
    $counts=[];$unknown=[];$values=[];$unknownValues=[];
    foreach ($sources as $source) {
        $where=$source['owner'].'=u.userid AND '.$source['predicate'];
        $date=$source['date'];$lock=$final?' FOR UPDATE':'';
        if ($money && isset($source['unknown'])) {
            $unknown[]='EXISTS (SELECT 1 FROM '.$source['from'].' WHERE '.$source['owner'].
                '=u.userid AND '.$source['unknown'].($final?' LIMIT 1 FOR UPDATE':'').')';
        }
        if ($days>0) {
            if ($strictDates) {
                $unknown[]='EXISTS (SELECT 1 FROM '.$source['from'].' WHERE '.$where.
                    " AND ($date IS NULL OR $date<=0 OR $date>?)".($final?' LIMIT 1 FOR UPDATE':'').')';
                $unknownValues[]=$now;
            }
            $where.=" AND $date>0 AND $date<=? AND $date>=?";
            array_push($values,$now,$now-$days*86400);
        }
        $aggregate=$money?'COALESCE(SUM('.$source['amount'].'),0)':'COUNT(*)';
        $counts[]='(SELECT '.$aggregate.' FROM '.$source['from'].' WHERE '.$where.$lock.')';
    }
    $comparison='('.implode(' + ',$counts).') '.achbotAudienceCompare($operator).' ?';
    $values[]=$threshold;
    if ($unknown)
        return ['CASE WHEN '.implode(' OR ',$unknown).' THEN NULL ELSE ('.$comparison.') END',array_merge($unknownValues,$values)];
    return [$comparison,$values];
}

function achbotAudienceCompile(array $node,int $now,bool $final=false): array {
    if ($now<=0 || !is_string($node['kind']??null))
        throw new InvalidArgumentException('audience_kind');
    if (array_key_exists('negated',$node)) {
        if ($node['negated']!==true) throw new InvalidArgumentException('audience_negation');
        unset($node['negated']);
        [$sql,$params]=achbotAudienceCompile($node,$now,$final);
        return ['NOT ('.$sql.')',$params];
    }
    switch ($node['kind']) {
        case 'all':
        case 'any':
            achbotAudienceFields($node,['kind','conditions']);
            if (!is_array($node['conditions']) || !array_is_list($node['conditions']))
                throw new InvalidArgumentException('audience_conditions');
            $parts=[];
            foreach ($node['conditions'] as $condition) {
                if (!is_array($condition)) throw new InvalidArgumentException('audience_condition');
                $parts[]=achbotAudienceCompile($condition,$now,$final);
            }
            return achbotAudienceJoin($node['kind']==='all'?'AND':'OR',$parts);
        case 'everyone':
            achbotAudienceFields($node,['kind']);
            return ['1',[]];
        case 'agent':
            achbotAudienceFields($node,['kind','value']);
            if (!is_bool($node['value'])) throw new InvalidArgumentException('audience_agent');
            return [$node['value']?'u.is_agent=1':'u.is_agent<>1',[]];
        case 'users':
            achbotAudienceFields($node,['kind','ids']);
            return achbotAudienceIn('u.userid',achbotAudienceIds($node['ids']));
        case 'registered':
            achbotAudienceFields($node,['kind','operator','days']);
            $op=achbotAudienceCompare($node['operator']);
            $days=achbotAudienceDays($node['days']);
            // A malformed or future registration instant is unknown even
            // for a comparison which would otherwise include a new user.
            return ["CASE WHEN u.date REGEXP '^[1-9][0-9]*$' THEN
                CASE WHEN CAST(u.date AS DECIMAL(65,0))<=? THEN
                (? - CAST(u.date AS DECIMAL(65,0))) $op ? ELSE NULL END
                ELSE NULL END",[$now,$now,$days*86400]];
        case 'history':
            achbotAudienceFields($node,['kind','metric','operator','count'],['days']);
            $metric=$node['metric'];
            if (!is_string($metric)) throw new InvalidArgumentException('audience_metric');
            return achbotAudienceAggregate(achbotCustomerHistorySources($metric,$final),$node['operator'],
                achbotAudienceInt($node['count']),achbotAudienceDays($node['days']??0),$now,$final);
        case 'subscription':
            achbotAudienceFields($node,['kind','status'],['scope','days']);
            $scope=$node['scope']??[];
            if (!is_array($scope)) throw new InvalidArgumentException('audience_subscription_scope');
            $mode=$node['status'];$days=achbotAudienceDays($node['days']??0);
            if ($mode==='expiring' && $days===0 || $mode!=='expiring' && array_key_exists('days',$node))
                throw new InvalidArgumentException('audience_subscription_window');
            if ($mode==='expired_without_valid') {
                [$valid,$a]=achbotAudienceOrderExists('valid',$scope,$now,0,$final);
                [$expired,$b]=achbotAudienceOrderExists('expired',$scope,$now,0,$final);
                return ['(NOT '.$valid.' AND '.$expired.')',array_merge($a,$b)];
            }
            $negative=match($mode){'no_stored'=>'stored','no_valid'=>'valid',default=>null};
            [$sql,$params]=achbotAudienceOrderExists($negative??$mode,$scope,$now,$days,$final);
            return [$negative===null?$sql:'NOT '.$sql,$params];
        case 'wallet':
            achbotAudienceFields($node,['kind','operator','amount']);
            return ['u.wallet '.achbotAudienceCompare($node['operator']).' ?',[achbotAudienceInt($node['amount'],-2147483648,2147483647)]];
        case 'referred':
            achbotAudienceFields($node,['kind'],['referrer']);
            return array_key_exists('referrer',$node)?
                ['u.refered_by=?',[achbotAudienceInt($node['referrer'],1)]]:
                ['COALESCE(u.refered_by,0)>0',[]];
        case 'trial_received':
            achbotAudienceFields($node,['kind']);
            // A reserved/used flag or a plan which is free today is not
            // proof that the original trial was actually provisioned/delivered.
            return ["EXISTS (SELECT 1 FROM orders_list o".($final?' FORCE INDEX (idx_orders_userid_v1)':'').
                " JOIN service_effects e ON e.id=o.provider_effect_id AND e.order_id=o.id
                JOIN payment_delivery_intents d ON d.effect_id=e.id AND d.order_id=o.id AND d.user_id=o.userid
                WHERE o.userid=u.userid AND e.actor_userid=u.userid AND e.source_kind='free_trial'
                AND e.effect_kind='create' AND e.state='local_recorded' AND d.service_operation_id IS NULL AND d.state='acknowledged'".
                ($final?' LIMIT 1 FOR UPDATE':'').')',[]];
        case 'net_spend':
            achbotAudienceFields($node,['kind','operator','amount'],['days']);
            $sources=achbotServiceSalesSources($final,array_keys(achbotServiceHistoryTypes()));
            return achbotAudienceAggregate($sources,$node['operator'],achbotAudienceInt($node['amount']),
                achbotAudienceDays($node['days']??0),$now,$final,true,true);
        case 'abandoned_buy':
            achbotAudienceFields($node,['kind'],['days']);
            require_once __DIR__.'/../Finance/PaymentLifecycle.php';
            $days=achbotAudienceDays($node['days']??0);
            // Payment lifecycle owns positive unadmitted absence and
            // authoritative terminal nonfunding of admitted originals.
            $where="p.user_id=u.userid AND ".achbotPayUxAbandonedBuySql($final);
            $params=[];
            if ($days>0) {
                $where.=" AND p.request_date>0 AND p.request_date<=? AND p.request_date>=?";
                $params=[$now,$now-$days*86400];
            }
            return ['EXISTS (SELECT 1 FROM pays p'.($final?' FORCE INDEX (idx_pays_user_v1)':'').
                ' WHERE '.$where.($final?' LIMIT 1 FOR UPDATE':'').')',$params];
        default:throw new InvalidArgumentException('audience_kind');
    }
}

/** Keep existing installed audience meanings explicit. The stored-order
 * and date/status-valid predicates must never silently become synonyms. */
function achbotAudienceCategory(string $mode,bool $locallyValid=false): array {
    return match($mode) {
        'all'=>['kind'=>'everyone'],
        'agents','non_agents'=>['kind'=>'agent','value'=>$mode==='agents'],
        'buyers','non_buyers'=>['kind'=>'history','metric'=>'buy',
            'operator'=>$mode==='buyers'?'at_least':'exactly','count'=>$mode==='buyers'?1:0],
        'has_active_order','no_active_order'=>['kind'=>'subscription','status'=>
            ($mode==='no_active_order'?'no_':'').($locallyValid?'valid':'stored')],
        default=>throw new InvalidArgumentException('audience_category')
    };
}
/** The native prepared-statement parameter counter is 16 bits. The
 * caller accounts for its actual query parameters; partition execution,
 * never restrict the definition. All leaves use the original compiler. */
function achbotAudienceExecutionPlan(array $definition,int $now,bool $final=false,int $overhead=1,bool $inGraph=false): array {
    $budget=65535-$overhead;
    if ($budget<=0) throw new LogicException('audience_execution_budget');
    if ($now<=0 || !is_string($definition['kind']??null)) throw new InvalidArgumentException('audience_kind');
    $plan=static fn($node)=>achbotAudienceExecutionPlan($node,$now,$final,$overhead,$inGraph);
    $kind=$definition['kind'];
    if (array_key_exists('negated',$definition)) {
        if ($definition['negated']!==true) throw new InvalidArgumentException('audience_negation');
        unset($definition['negated']);
        $child=$plan($definition);
        if (isset($child['compiled'])) {
            [$sql,$params]=$child['compiled'];return ['compiled'=>['NOT ('.$sql.')',$params]];
        }
        return ['kind'=>'not','children'=>[$child]];
    }
    if ($kind==='segment_frozen') {
        // A resolved named group and a prospective raw reference can be
        // composed in the same observation. Each frozen graph owns its
        // independent reference scope and memo, including nested graphs.
        achbotAudienceFields($definition,['kind','root','groups']);
        if (!is_array($definition['root'])||!is_array($definition['groups'])||!$definition['groups'])
            throw new InvalidArgumentException('segment_snapshot_invalid');
        $groups=[];$uses=[];
        $build=static function(array $node) use($now,$final,$overhead,&$uses):array {
            achbotAudienceCollectReferences($node,$uses);
            return achbotAudienceExecutionPlan($node,$now,$final,$overhead,true);
        };
        foreach ($definition['groups'] as $id=>$node) {
            achbotAudienceInt($id,1);
            if ($node!==null&&!is_array($node)) throw new InvalidArgumentException('segment_snapshot_invalid');
            $groups[$id]=$node===null?['compiled'=>['NULL',[]]]:$build($node);
        }
        $root=$build($definition['root']);
        return ['kind'=>'frozen','root'=>$root,'groups'=>$groups,'uses'=>$uses];
    }
    if ($kind==='segment_ref') {
        if (!$inGraph) throw new InvalidArgumentException('segment_reference_unresolved');
        achbotAudienceFields($definition,['kind','segments']);
        $children=array_map(static fn($id)=>['kind'=>'reference','id'=>$id],achbotAudienceIds($definition['segments']));
        return count($children)===1?$children[0]:['kind'=>'any','children'=>$children];
    }
    if ($kind==='all'||$kind==='any') {
        achbotAudienceFields($definition,['kind','conditions']);
        if (!is_array($definition['conditions']) || !array_is_list($definition['conditions']) || !$definition['conditions'])
            throw new InvalidArgumentException('audience_empty_group');
        // Combine consecutive small SQL predicates. Rich facts enter the
        // same row-aligned plan, never an independent membership evaluator.
        $children=[];$batch=[];$size=0;
        foreach ($definition['conditions'] as $node) {
            if (!is_array($node)) throw new InvalidArgumentException('audience_condition');
            $part=$plan($node);
            $n=isset($part['compiled'])?count($part['compiled'][1]):null;
            if ($batch && ($n===null||$size+$n>$budget)) {
                $children[]=['compiled'=>achbotAudienceJoin($kind==='all'?'AND':'OR',$batch)];
                $batch=[];$size=0;
            }
            if ($n===null) $children[]=$part;
            else {$batch[]=$part['compiled'];$size+=$n;}
        }
        if ($batch) $children[]=['compiled'=>achbotAudienceJoin($kind==='all'?'AND':'OR',$batch)];
        if (count($children)===1) return $children[0];
        return ['kind'=>$kind,'children'=>$children];
    }
    if (achbotAudienceCampaignFactKind($kind))
        return ['kind'=>'fact','definition'=>achbotAudienceCampaignFactDefinition($definition,$now),'now'=>$now];
    if (achbotAudienceRichFactKind($kind))
        return ['kind'=>'fact','definition'=>achbotAudienceRichFactDefinition($definition,$now),'now'=>$now];
    $compiled=achbotAudienceCompile($definition,$now,$final);
    if (count($compiled[1])<=$budget) return ['compiled'=>$compiled];
    if ($kind==='users') return ['kind'=>'any','children'=>array_map(
        static fn($ids)=>$plan(['kind'=>'users','ids'=>$ids]),
        array_chunk(achbotAudienceIds($definition['ids']),$budget))];
    if ($kind==='subscription') {
        // Negation is outside the union of existential subqueries.
        // Expired-without-valid needs both facts across the ENTIRE scope.
        $status=$definition['status'];
        if ($status==='expired_without_valid') return ['kind'=>'all','children'=>[
            ['kind'=>'not','children'=>[$plan(array_replace($definition,['status'=>'valid']))]],
            $plan(array_replace($definition,['status'=>'expired']))
        ]];
        if (in_array($status,['no_stored','no_valid'],true)) return ['kind'=>'not','children'=>[
            $plan(array_replace($definition,['status'=>substr($status,3)]))
        ]];
        // Partition one dimension at a time. Recursion over other dimensions
        // represents the Cartesian union of complete AND-constrained scopes,
        // not the union of independently satisfied dimensions/orders.
        $scope=$definition['scope']??[];$largest=null;$ids=[];
        foreach ($scope as $field=>$values) {
            $unique=achbotAudienceIds($values);
            if (count($unique)>count($ids)) {$largest=$field;$ids=$unique;}
        }
        if (count($ids)>1) {
            $children=[];
            foreach (array_chunk($ids,intdiv(count($ids)+1,2)) as $chunk) {
                $next=$definition;$next['scope'][$largest]=$chunk;$children[]=$plan($next);
            }
            return ['kind'=>'any','children'=>$children];
        }
    }
    // Current typed scalar leaves have a fixed small parameter count.
    // This is an internal query-budget invariant, not a selection limit.
    throw new LogicException('audience_execution_leaf_budget');
}
/** Validate a typed definition, including facts that need a bounded
 * execution plan rather than one correlated SQL scalar. */
function achbotAudienceValidate(array $definition,int $now): void {
    // Source validation can compile reference nodes without resolving their
    // membership. Frozen graphs are internal evaluation evidence only.
    $references=[];
    achbotAudienceCollectReferences($definition,$references,true);
    achbotAudienceExecutionPlan($definition,$now,false,1,true);
}
/** Count reference occurrences without copying or rewriting condition trees.
 * Only condition children are visited, not potentially large scalar lists. */
function achbotAudienceCollectReferences(array $node,array &$counts,bool $authoring=false): void {
    $kind=$node['kind']??null;
    if ($kind==='segment_ref') {
        achbotAudienceFields($node,['kind','segments'],['negated']);
        if (array_key_exists('negated',$node)&&$node['negated']!==true)
            throw new InvalidArgumentException('audience_negation');
        foreach (achbotAudienceIds($node['segments']) as $id)
            $counts[$id]=($counts[$id]??0)+1;
        return;
    }
    if ($authoring && ($kind==='segment_frozen'||(is_string($kind)&&achbotAudienceCampaignFactKind($kind))))
        throw new InvalidArgumentException('audience_kind');
    if (($kind==='all'||$kind==='any') && is_array($node['conditions']??null))
        foreach ($node['conditions'] as $child)
            if (is_array($child)) achbotAudienceCollectReferences($child,$counts,$authoring);
}
function achbotAudienceRichConditionKind(string $kind): bool {
    return $kind==='segment_ref'||achbotAudienceRichFactKind($kind);
}
function achbotAudienceHasReferences(array $node): bool {
    if (($node['kind']??null)==='segment_ref') return true;
    if (in_array($node['kind']??null,['all','any'],true) && is_array($node['conditions']??null))
        foreach ($node['conditions'] as $child)
            if (is_array($child)&&achbotAudienceHasReferences($child)) return true;
    return false;
}
function achbotAudienceReferenceIds(array $node): array {
    $counts=[];
    achbotAudienceCollectReferences($node,$counts);
    return array_keys($counts);
}
/** Lazy load the existing segment owner only for definitions that need it.
 * The caller owns the same observation/admission transaction as the facts. */
function achbotAudienceResolveReferences(mysqli $db,array $node,int $now,bool $locked=false,?int $rootId=null): array {
    if (!achbotAudienceHasReferences($node)) return ['definition'=>$node,'dependencies'=>[]];
    require_once __DIR__.'/Segments.php';
    return achbotSegmentResolveGraph($db,$node,$now,$locked,$rootId);
}
/** SQL three-valued AND/OR: a definite false/true dominates unknown
 * respectively. Never treat NULL as a negative observation. */
function achbotAudienceCombineFact(string $kind,?bool $a,?bool $b): ?bool {
    return $kind==='all'?
        ($a===false||$b===false?false:($a===null||$b===null?null:true)):
        ($a===true||$b===true?true:($a===null||$b===null?null:false));
}
/** Own a consistent snapshot only for standalone decomposed evaluation.
 * Existing preview/admission transactions retain their ownership. */
function achbotAudienceConsistent(mysqli $db,bool $final,callable $read): mixed {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']===1) return $read();
    if (!$db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') ||
        !$db->begin_transaction($final?0:MYSQLI_TRANS_START_READ_ONLY|MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT))
        throw new RuntimeException('audience_snapshot_begin');
    try {
        $result=$read();
        if (!$db->commit()) throw new RuntimeException('audience_snapshot_commit');
        return $result;
    } catch (Throwable $e) {$db->rollback();throw $e;}
}
/** Memoized reference evaluation is confined to one customer or one
 * physical page of a frozen graph. Retain repeated results only until their
 * last reference; never persist a second membership store. */
function achbotAudienceReferenceResult(int $id,?array $references,?array &$memo,callable $evaluate): mixed {
    if ($references===null||!array_key_exists($id,$references)||$memo===null)
        throw new RuntimeException('segment_snapshot_invalid');
    if (isset($memo['active'][$id])) throw new DomainException('segment_reference_cycle');
    if (array_key_exists($id,$memo['values'])) $value=$memo['values'][$id];
    else {
        $memo['active'][$id]=true;
        try {$value=$evaluate($references[$id]);}
        finally {unset($memo['active'][$id]);}
        if (($memo['uses'][$id]??0)>1) $memo['values'][$id]=$value;
    }
    if (--$memo['uses'][$id]===0) unset($memo['values'][$id]);
    return $value;
}
function achbotAudiencePlanMatchFact(mysqli $db,int $userRowId,array $plan,bool $final,?array $references=null,?array &$memo=null): ?bool {
    if (($plan['kind']??null)==='frozen') {
        $cache=['active'=>[],'values'=>[],'uses'=>$plan['uses']];
        return achbotAudiencePlanMatchFact($db,$userRowId,$plan['root'],$final,$plan['groups'],$cache);
    }
    if (($plan['kind']??null)==='reference')
        return achbotAudienceReferenceResult($plan['id'],$references,$memo,
            static function($child) use($db,$userRowId,$final,$references,&$memo):?bool {
                return achbotAudiencePlanMatchFact($db,$userRowId,$child,$final,$references,$memo);
            });
    if (isset($plan['compiled'])) {
        [$sql,$params]=$plan['compiled'];
        $fact=achbotProviderRow($db,'SELECT ('.$sql.') AS matched FROM users u WHERE u.id=?'.
            ($final?' FOR UPDATE':''),str_repeat('i',count($params)+1),array_merge($params,[$userRowId]));
        if ($fact===null || !array_key_exists('matched',$fact) || !in_array($fact['matched'],[null,0,1,'0','1'],true))
            throw new RuntimeException('payment_policy_customer_fact');
        return $fact['matched']===null?null:(bool)$fact['matched'];
    }
    if ($plan['kind']==='fact') {
        $row=achbotProviderRow($db,'SELECT userid FROM users WHERE id=?'.($final?' FOR UPDATE':''),'i',[$userRowId]);
        if (!$row) throw new RuntimeException('payment_policy_customer_fact');
        $uid=(int)$row['userid'];
        if ($uid<=0) return null;
        $facts=achbotAudienceRichFactRead($db,$plan['definition'],$plan['now'],[$uid],$final);
        return $facts[$uid];
    }
    $kind=$plan['kind'];
    if ($kind==='not') {
        $fact=achbotAudiencePlanMatchFact($db,$userRowId,$plan['children'][0],$final,$references,$memo);
        return $fact===null?null:!$fact;
    }
    $matched=$kind==='all';
    foreach ($plan['children'] as $child)
        $matched=achbotAudienceCombineFact($kind,$matched,achbotAudiencePlanMatchFact($db,$userRowId,$child,$final,$references,$memo));
    return $matched;
}
function achbotAudienceMatchFact(mysqli $db,int $userRowId,array $definition,int $now,bool $final=false): ?bool {
    if (achbotAudienceHasReferences($definition))
        return achbotAudienceConsistent($db,$final,static fn()=>achbotAudienceMatchFact($db,$userRowId,
            achbotAudienceResolveReferences($db,$definition,$now,$final)['definition'],$now,$final));
    $plan=achbotAudienceExecutionPlan($definition,$now,$final);
    $read=static fn()=>achbotAudiencePlanMatchFact($db,$userRowId,$plan,$final);
    return isset($plan['compiled'])?$read():achbotAudienceConsistent($db,$final,$read);
}
/** Explain the displayed condition tree within the caller's consistent
 * observation. A frozen wrapper contributes its root, not a second label.
 * Reuse compiled reference plans for its children; references remain
 * individual displayed leaves, never an expanded dependency graph. */
function achbotAudienceConditionFacts(mysqli $db,int $rowId,array $definition,int $now,string $prefix=''): iterable {
    $definition=achbotAudienceResolveReferences($db,$definition,$now)['definition'];
    $walk=static function(array $node,string $path,?array $graph=null) use($db,$rowId,$now,&$walk):iterable {
        if ($node['kind']==='segment_frozen') {
            $plan=achbotAudienceExecutionPlan($node,$now);
            // Native resolution places negation on the original root.
            // An explicitly inverted internal wrapper is equivalent.
            $inverted=($node['negated']??false)===true;
            $graph=$inverted?$plan['children'][0]:$plan;
            $node=$node['root'];
            if ($inverted) {
                if (isset($node['negated'])) unset($node['negated']);
                else $node['negated']=true;
                $plan=['kind'=>'not','children'=>[$graph['root']]];
            } else $plan=$graph['root'];
        } else $plan=achbotAudienceExecutionPlan($node,$now,false,1,$graph!==null);
        $memo=$graph===null?null:['active'=>[],'values'=>[],'uses'=>$graph['uses']];
        yield ['node'=>$node,'prefix'=>$path,'matched'=>achbotAudiencePlanMatchFact(
            $db,$rowId,$plan,false,$graph['groups']??null,$memo)];
        foreach ($node['conditions']??[] as $i=>$child)
            yield from $walk($child,$path.($i+1).'. ',$graph);
    };
    yield from $walk($definition,$prefix);
}
function achbotAudienceMatches(mysqli $db,int $userid,array $definition,int $now,bool $final=false): bool {
    if ($userid<=0) return false;
    if (achbotAudienceHasReferences($definition))
        return achbotAudienceConsistent($db,$final,static fn()=>achbotAudienceMatches($db,$userid,
            achbotAudienceResolveReferences($db,$definition,$now,$final)['definition'],$now,$final));
    $plan=achbotAudienceExecutionPlan($definition,$now,$final);
    if (isset($plan['compiled'])) {
        [$sql,$params]=$plan['compiled'];
        $row=achbotProviderRow($db,'SELECT u.id FROM users u'.($final?' FORCE INDEX (idx_users_userid_v1)':'').
            ' WHERE u.userid=? AND ('.$sql.')'.($final?' FOR UPDATE':''),
            str_repeat('i',1+count($params)),array_merge([$userid],$params));
        return $row!==null;
    }
    // Match the same physical user row across every child, including
    // installations with duplicate numeric identities. An AND may not
    // accidentally combine positive facts belonging to different rows.
    return achbotAudienceConsistent($db,$final,static function() use($db,$userid,$plan,$final):bool {
        $q=achbotProviderStatement($db,'SELECT u.id FROM users u'.($final?' FORCE INDEX (idx_users_userid_v1)':'').
            ' WHERE u.userid=? ORDER BY u.id'.($final?' FOR UPDATE':''),'i',[$userid]);
        try {$rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);}
        finally {$q->close();}
        foreach ($rows as $row)
            if (achbotAudiencePlanMatchFact($db,(int)$row['id'],$plan,$final)===true) return true;
        return false;
    });
}
/** Shared set selection. Advertising moderation is deliberately additional
 * to segment membership and must also be checked at actual dispatch. */
function achbotAudienceRecipientPredicate(): string {
    return "(u.step IS NULL OR u.step NOT IN ('Bot_Blocked','banned'))";
}
/** Source-owned SQL selectors. The optional query descriptor contains
 * FROM (users u plus an internal join), WHERE, its bound parameters and
 * optional fixed projection. No configured definition or search string
 * is interpolated into SQL. Physical row identity is always retained. */
function achbotAudienceQueryParts(array $query): array {
    $params=$query['params']??[];
    return [$query['from']??'users u',$query['where']??'1',$params,
        $query['types']??str_repeat('i',count($params))];
}
function achbotAudienceCountWhere(mysqli $db,array $definition,int $now,array $query=[]): int {
    if (achbotAudienceHasReferences($definition))
        return achbotAudienceConsistent($db,false,static fn()=>achbotAudienceCountWhere($db,
            achbotAudienceResolveReferences($db,$definition,$now)['definition'],$now,$query));
    [$from,$where,$params,$types]=achbotAudienceQueryParts($query);
    $plan=achbotAudienceExecutionPlan($definition,$now,false,count($params));
    if (isset($plan['compiled'])) {
        [$sql,$values]=$plan['compiled'];
        $row=achbotProviderRow($db,'SELECT COUNT(*) AS n FROM '.$from.' WHERE ('.$where.') AND ('.$sql.')',
            $types.str_repeat('i',count($values)),array_merge($params,$values));
        $count=achbotCustomerHistoryInteger($row['n']??null);
        if ($count===null) throw new RuntimeException('audience_count_unknown');
        return $count;
    }
    $count=0;
    achbotAudienceVisit($db,$definition,$now,$query,static function(array $page) use(&$count):bool {
        foreach ($page as $row) if ($row['matched']===true) ++$count;
        return true;
    });
    return $count;
}
function achbotAudienceCount(mysqli $db,array $definition,int $now,int $after=0,bool $recipients=false): int {
    return achbotAudienceCountWhere($db,$definition,$now,['where'=>'u.id>?'.($recipients?' AND '.achbotAudienceRecipientPredicate():''),'params'=>[$after]]);
}

/** Row-aligned tri-state facts under a single caller-owned snapshot or
 * locking transaction. The cursor is physical ID, or numeric identity
 * plus physical ID for distinct-member inspection. A page bounds working
 * memory, not the definition or total number of recipients. */
function achbotAudienceFactPage(mysqli $db,array $compiled,?array $after,array $query,bool $locked): array {
    [$sql,$values]=$compiled;
    [$from,$where,$params,$types]=achbotAudienceQueryParts($query);
    $numeric=!empty($query['numeric']);
    if ($after!==null) {
        if ($numeric) {
            $where='('.$where.') AND (u.userid>? OR (u.userid=? AND u.id>?))';
            $types.='iii';array_push($params,$after['userid'],$after['userid'],$after['id']);
        } else {$where='('.$where.') AND u.id>?';$types.='i';$params[]=$after['id'];}
    }
    $extra=isset($query['fields'])?', '.$query['fields']:'';
    $q=achbotProviderStatement($db,'SELECT u.id,u.userid,('.$sql.') AS matched'.$extra.' FROM '.$from.
        ' WHERE ('.$where.') ORDER BY '.($numeric?'u.userid,u.id':'u.id').' LIMIT 4096'.($locked?' FOR UPDATE':''),
        str_repeat('i',count($values)).$types,array_merge($values,$params));
    try {
        $result=$q->get_result();
        if (!$result) throw achbotProviderStorageFailure($db,$q);
        $page=[];
        foreach ($result as $r) {
            if (!array_key_exists('matched',$r) || !in_array($r['matched'],[null,0,1,'0','1'],true))
                throw new RuntimeException('payment_policy_customer_fact');
            $r['id']=(int)$r['id'];$r['userid']=(int)$r['userid'];
            $r['matched']=$r['matched']===null?null:(bool)$r['matched'];
            if (isset($page[$r['id']])) throw new RuntimeException('audience_row_identity');
            $page[$r['id']]=$r;
        }
        return $page;
    } finally {$q->close();}
}
function achbotAudiencePlanPage(mysqli $db,array $plan,?array $after,array $query=[],bool $locked=false,?array $references=null,?array &$memo=null): array {
    if (($plan['kind']??null)==='frozen') {
        $cache=['active'=>[],'values'=>[],'uses'=>$plan['uses']];
        return achbotAudiencePlanPage($db,$plan['root'],$after,$query,$locked,$plan['groups'],$cache);
    }
    if (($plan['kind']??null)==='reference')
        return achbotAudienceReferenceResult($plan['id'],$references,$memo,
            static function($child) use($db,$after,$query,$locked,$references,&$memo):array {
                return achbotAudiencePlanPage($db,$child,$after,$query,$locked,$references,$memo);
            });
    if (isset($plan['compiled'])) return achbotAudienceFactPage($db,$plan['compiled'],$after,$query,$locked);
    if ($plan['kind']==='fact') {
        $page=achbotAudienceFactPage($db,['1',[]],$after,$query,$locked);
        $uids=array_values(array_unique(array_filter(array_column($page,'userid'),static fn($id)=>$id>0)));
        $facts=achbotAudienceRichFactRead($db,$plan['definition'],$plan['now'],$uids,$locked);
        foreach ($page as &$row) $row['matched']=$facts[$row['userid']]??null;
        unset($row);
        return $page;
    }
    $page=null;$kind=$plan['kind'];
    foreach ($plan['children'] as $child) {
        $next=achbotAudiencePlanPage($db,$child,$after,$query,$locked,$references,$memo);
        if ($page===null) {$page=$next;continue;}
        if (array_keys($page)!==array_keys($next)) throw new RuntimeException('audience_snapshot_changed');
        foreach ($next as $id=>$row) {
            if ($page[$id]['userid']!==$row['userid']) throw new RuntimeException('audience_snapshot_changed');
            $page[$id]['matched']=achbotAudienceCombineFact($kind,$page[$id]['matched'],$row['matched']);
        }
    }
    if ($kind==='not') foreach ($page as &$row) {
        if ($row['matched']!==null) $row['matched']=!$row['matched'];
    }
    unset($row);
    return $page??[];
}

/** Shared bounded executor for consumers that need the exact rows rather
 * than only a count. All branches read the same physical page. The
 * visitor may stop early. Writes must belong to the consumer's existing
 * transaction; reads reuse that transaction or own a consistent snapshot.
 * Include the actual join, filter and cursor overhead in every plan. */
function achbotAudienceVisit(mysqli $db,array $definition,int $now,array $query,callable $visit,bool $locked=false): void {
    if (achbotAudienceHasReferences($definition)) {
        if ($locked && (int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1)
            throw new LogicException('audience_transaction_required');
        achbotAudienceConsistent($db,$locked,static fn()=>achbotAudienceVisit($db,
            achbotAudienceResolveReferences($db,$definition,$now,$locked)['definition'],$now,$query,$visit,$locked));
        return;
    }
    $overhead=count($query['params']??[])+(!empty($query['numeric'])?3:1);
    $plan=achbotAudienceExecutionPlan($definition,$now,$locked,$overhead);
    $read=static function() use($db,$plan,$query,$visit,$locked):void {
        $cursor=null;
        while ($page=achbotAudiencePlanPage($db,$plan,$cursor,$query,$locked)) {
            if (!$visit($page)) return;
            $cursor=end($page);
            if (count($page)<4096) return;
        }
    };
    if ($locked) {
        if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1)
            throw new LogicException('audience_transaction_required');
        $read();
    } else achbotAudienceConsistent($db,false,$read);
}

/** Compare exact positive-member sets under the caller's one REPEATABLE
 * READ snapshot; unknown observations remain distinct from negatives. */
function achbotAudienceSetComparison(mysqli $db,?array $before,array $after,int $now): array {
    if (achbotAudienceHasReferences($after)||($before!==null&&achbotAudienceHasReferences($before)))
        return achbotAudienceConsistent($db,false,static fn()=>achbotAudienceSetComparison($db,
            $before===null?null:achbotAudienceResolveReferences($db,$before,$now)['definition'],
            achbotAudienceResolveReferences($db,$after,$now)['definition'],$now));
    $new=achbotAudienceExecutionPlan($after,$now);
    $same=$before===$after;
    $old=$before===null||$same?null:achbotAudienceExecutionPlan($before,$now);
    $out=['previous_count'=>0,'proposed_count'=>0,'added'=>0,'removed'=>0,'previous_unknown'=>0,'proposed_unknown'=>0];
    $cursor=['id'=>0];
    do {
        $proposed=achbotAudiencePlanPage($db,$new,$cursor);
        if (!$proposed) break;
        $previous=$same?$proposed:($old===null?null:achbotAudiencePlanPage($db,$old,$cursor));
        if ($previous!==null && array_keys($previous)!==array_keys($proposed))
            throw new RuntimeException('audience_snapshot_changed');
        foreach ($proposed as $id=>$row) {
            if ($previous!==null && $previous[$id]['userid']!==$row['userid']) throw new RuntimeException('audience_snapshot_changed');
            $newMatch=$row['matched'];$oldMatch=$previous===null?false:$previous[$id]['matched'];
            if ($oldMatch===true) ++$out['previous_count'];
            elseif ($oldMatch===null) ++$out['previous_unknown'];
            if ($newMatch===true) ++$out['proposed_count'];
            elseif ($newMatch===null) ++$out['proposed_unknown'];
            if ($newMatch===true && $oldMatch!==true) ++$out['added'];
            if ($oldMatch===true && $newMatch!==true) ++$out['removed'];
        }
        $cursor=end($proposed);
    } while (count($proposed)===4096);
    return $out;
}

/** Read-only eligible-customer projection. Membership and search must
 * match the same physical row; the displayed set uses distinct numeric
 * identity, including installed duplicate numeric identities. */
function achbotAudienceEligiblePage(mysqli $db,array $definition,int $now,int $after,string $query): array {
    if (achbotAudienceHasReferences($definition))
        return achbotAudienceConsistent($db,false,static fn()=>achbotAudienceEligiblePage($db,
            achbotAudienceResolveReferences($db,$definition,$now)['definition'],$now,$after,$query));
    $where='u.userid>0';$types='';$params=[];
    if ($query!=='') {
        $digits=\AchBot\Presentation\Text\copiedNumericRuns(\AchBot\Presentation\Text\decimalDigits(trim($query)));
        if (preg_match('/^[0-9]+$/D',$digits)) {
            $id=filter_var(ltrim($digits,'0'),FILTER_VALIDATE_INT,['options'=>['min_range'=>1]]);
            if ($id===false) {achbotAudienceExecutionPlan($definition,$now);return ['count'=>0,'ids'=>[],'more'=>false];}
            $where.=' AND u.userid=?';$types='i';$params[]=$id;
        } else {
            $where.=" AND CONCAT(COALESCE(u.name,''),' | ',COALESCE(u.username,''),' | ',u.userid) LIKE ? ESCAPE '!'";
            $types='s';$params[]='%'.strtr($query,['!'=>'!!','%'=>'!%','_'=>'!_']).'%';
        }
    }
    $plan=achbotAudienceExecutionPlan($definition,$now,false,count($params)+1);
    if (isset($plan['compiled'])) {
        [$sql,$values]=$plan['compiled'];
        $where='('.$sql.') AND '.$where;
        $types=str_repeat('i',count($values)).$types;$params=array_merge($values,$params);
        $row=achbotProviderRow($db,'SELECT COUNT(DISTINCT u.userid) AS n FROM users u WHERE '.$where,$types,$params);
        $count=achbotCustomerHistoryInteger($row['n']??null);
        if ($count===null) throw new RuntimeException('audience_count_unknown');
        $params[]=$after;
        $q=achbotProviderStatement($db,'SELECT DISTINCT u.userid AS id FROM users u WHERE '.$where.' AND u.userid>? ORDER BY u.userid LIMIT 21',$types.'i',$params);
        try {$ids=array_map(static fn($r)=>(int)$r['id'],$q->get_result()->fetch_all(MYSQLI_ASSOC));}
        finally {$q->close();}
    } else {
        $count=0;$ids=[];$last=null;
        achbotAudienceVisit($db,$definition,$now,['where'=>$where,'params'=>$params,'types'=>$types,'numeric'=>true],
            static function(array $page) use(&$count,&$ids,&$last,$after):bool {
                foreach ($page as $row) if ($row['matched']===true && $row['userid']!==$last) {
                    $last=$row['userid'];++$count;
                    if ($last>$after && count($ids)<21) $ids[]=$last;
                }
                return true;
            });
    }
    $more=count($ids)>20;if ($more) array_pop($ids);
    return ['count'=>$count,'ids'=>$ids,'more'=>$more];
}
