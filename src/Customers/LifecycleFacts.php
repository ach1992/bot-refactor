<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Finance/ServiceConversionFacts.php';
require_once __DIR__.'/../Services/ResolutionFacts.php';
require_once __DIR__.'/../Finance/PaymentLifecycleFacts.php';

/** Current state and retained events deliberately have different vocabularies.
 * The latter cannot be inferred from mutable updated_at or from request age. */
function achbotAudienceLifecycleStatuses(string $kind,string $basis): array {
    if ($kind==='service_lifecycle') return match($basis) {
        'current'=>['awaiting_funds','funded','prepared','dispatching','applied','completed','cancelled',
            'unresolved','resolved','closed','refunded','partial_retained','failure_recorded'],
        'event'=>['admitted','funded','completed','cancelled','resolved','closed','refunded','partial_retained'],
        default=>[]
    };
    if ($kind==='payment_lifecycle') return match($basis) {
        'current'=>['awaiting_payment','awaiting_receipt','receipt_review','receipt_uncertain','receipt_invalid',
            'hosted_waiting','hosted_confirming','needs_review','draft_closed','service_superseded','expired','declined',
            'provider_failed_observed','provider_partial_observed','provider_refund_observed','verified','credited'],
        'event'=>['issued','receipt_started','verified','credited','expired','declined'],
        default=>[]
    };
    return [];
}
function achbotAudienceLifecycleKind(string $kind): bool {
    return in_array($kind,['service_lifecycle','payment_lifecycle'],true);
}
/** Existing service history route registry, without implying success. */
function achbotAudienceLifecycleRoutes(string $kind): array {
    if ($kind==='payment_lifecycle') return array_map(static fn($type)=>$type[0],achbotServiceHistoryTypes())+
        ['topup'=>"p.type='INCREASE_WALLET'"];
    if ($kind==='service_lifecycle') return ['buy'=>'success_buy','renew'=>'success_manual_renew','auto_renew'=>'success_auto_renew',
        'volume'=>'success_volume','time'=>'success_time'];
    return [];
}
function achbotAudienceLifecycleDefinition(array $node,int $now): array {
    achbotAudienceFields($node,['kind','basis','status','operator','value'],['upper','period','scope','routes',...($node['kind']==='payment_lifecycle'?['payment']:[])]);
    if (!is_string($node['basis']) || !is_string($node['status']) ||
        !in_array($node['status'],achbotAudienceLifecycleStatuses($node['kind'],$node['basis']),true) ||
        ($node['basis']==='current'&&array_key_exists('period',$node)))
        throw new InvalidArgumentException('audience_lifecycle_status');
    if (array_key_exists('routes',$node)) {
        $routes=$node['routes'];
        if (!is_array($routes)||!array_is_list($routes)||!$routes||
            count(array_filter($routes,'is_string'))!==count($routes)||
            count(array_unique($routes))!==count($routes)||
            array_diff($routes,array_keys(achbotAudienceLifecycleRoutes($node['kind']))))
            throw new InvalidArgumentException('audience_lifecycle_routes');
    }
    if (array_key_exists('scope',$node)) {
        if (!is_array($node['scope'])) throw new InvalidArgumentException('audience_lifecycle_scope');
        achbotAudienceFields($node['scope'],[],['servers','plans','categories']);
        foreach ($node['scope'] as $ids) achbotAudienceIds($ids);
    }
    if (array_key_exists('payment',$node)) {
        if (!is_array($node['payment'])) throw new InvalidArgumentException('audience_lifecycle_payment');
        achbotPaymentScopeValidate($node['payment'],true);
    }
    achbotAudienceMeasureFields($node);
    return $node;
}

/** Each original can contribute once. Resolution is distinct from full
 * completion even when a retained partial BUY has stage completed. */
function achbotAudienceServiceLifecycleFact(array $row,array $node,int $now,?array $original): ?bool {
    if ($original===null) return null;
    $q=$original['quote']['request'];$money=$original['money'];
    $stage=$row['stage'];$resolution=$row['resolution_kind'];
    if (!in_array($stage,['awaiting_funds','funded','prepared','dispatching','applied','completed','cancelled'],true)) return null;
    $cancelled=(int)$row['cancelled_count'];
    $resolved=$resolution!==null;
    if ($resolved) {
        try {$shape=achbotServiceResolutionShape($row,$q);}
        catch (RuntimeException|InvalidArgumentException $e) {return null;}
        if ($money['refunded']!==$shape['amount']||
            ($shape['amount']>0&&(int)$row['refund_actor']!==(int)$row['resolved_by'])) return null;
    } elseif ($cancelled!==0||$row['resolved_at']!==null||$row['resolved_by']!==null||$money['refunded']!==0) return null;
    $status=$node['status'];$event=$node['basis']==='event';
    $full=$stage==='completed'&&!$resolved;
    $active=in_array($stage,['funded','prepared','dispatching','applied'],true)&&!$resolved;
    $matches=match($status) {
        'admitted'=>true,
        'funded'=>$event?$money['funded']===1:$stage==='funded',
        'completed'=>$full,
        'resolved'=>$resolved,
        'closed','refunded'=>$resolution===$status,
        'partial_retained'=>$stage==='completed'&&$resolution==='refunded'&&$row['kind']==='BUY'&&$cancelled<$q['quantity'],
        'unresolved'=>$active,
        'failure_recorded'=>$row['failure_code']!==null&&!$resolved&&!$full,
        default=>$stage===$status
    };
    if (!$matches) return false;
    $clock=$full?achbotServiceSuccessfulInstant($row):null;
    if ($full&&$clock===null) return null;
    if (!$event) return true;
    $ts=match($status) {
        'admitted'=>achbotAudienceActivityInteger($row['admitted_ts']),
        'funded'=>achbotAudienceActivityInteger($row['funded_ts']),
        'completed'=>$clock['instant']===null?null:intdiv($clock['instant'],1000000),
        'resolved','closed','refunded','partial_retained','cancelled'=>achbotAudienceActivityInteger($row['resolved_ts']),
        default=>null
    };
    // For example, a zero-price original can prove funding without a
    // dedicated historical timestamp; an uncharged cancellation may prove
    // current cancellation but not when it occurred. No updated_at fallback.
    return achbotAudiencePeriodFact($node['period']??null,$ts,$now);
}

function achbotAudienceServiceLifecycleCounts(mysqli $db,array $node,int $now,array $uids,bool $locked): array {
    $counts=achbotAudienceEvidenceCounts($uids);
    $scope=[];foreach ($node['scope']??[] as $field=>$ids) $scope[$field]=array_fill_keys($ids,true);
    $routes=achbotAudienceLifecycleRoutes($node['kind']);
    $selected=array_intersect_key($routes,array_fill_keys($node['routes']??array_keys($routes),true));
    $metrics=achbotServiceSuccessMetrics();$predicates=[];$legacy=[];
    foreach ($selected as $metric) {
        [$old,$kind,$command]=$metrics[$metric];
        $predicates[]="(o.kind='$kind' AND o.command_kind='$command')";
        $legacy[$old]=achbotServiceHistoryTypes()[$old][0];
    }
    [$owner,$params]=achbotAudienceIn('o.userid',$uids);
    $columns=achbotServiceOriginalProjection()+['resolved_by'=>'o.resolved_by','resolved_at'=>'o.resolved_at',
        'failure_code'=>'o.failure_code','refund_actor'=>'f.actor_userid','admitted_ts'=>"FLOOR(UNIX_TIMESTAMP(o.created_at))",
        'funded_ts'=>"TIMESTAMPDIFF(SECOND,'1970-01-01 00:00:00',d.created_at)",
        'resolved_ts'=>"FLOOR(UNIX_TIMESTAMP(o.resolved_at))"];
    $plan="CAST(JSON_VALUE(o.quote_payload,'$.request.plan_id') AS UNSIGNED)";
    $columns['lifecycle_plan']=$plan;
    $columns['lifecycle_category']=isset($scope['categories'])?
        '(SELECT sp.catid FROM server_plans sp WHERE sp.id='.$plan.($locked?' FOR UPDATE':'').')':'NULL';
    $q=achbotProviderStatement($db,'SELECT o.userid,'.achbotServiceOriginalEvidenceJson($columns).' FROM service_operations o'.
        ($locked?' FORCE INDEX (idx_service_owner)':'').achbotServiceConversionJoins().
        ' LEFT JOIN users u ON u.userid=o.userid WHERE '.$owner.' AND ('.implode(' OR ',$predicates).')'.
        ' ORDER BY o.userid,o.id'.($locked?' FOR UPDATE':''),str_repeat('i',count($params)),$params);
    try {
        $q->bind_result($uid,$raw);
        while (($ok=$q->fetch())===true) {
            try {$row=json_decode((string)$raw,true,64,JSON_THROW_ON_ERROR);}
            catch (JsonException $e) {$row=null;}
            $original=is_array($row)?achbotServiceOriginalFacts($row):null;
            $fact=$original===null?null:achbotAudienceServiceLifecycleFact($row,$node,$now,$original);
            // Corrupt quote/ownership cannot prove even a negative scope.
            $scopeFact=$original===null?null:
                achbotAudienceScopeFact($scope,$row['target_server_id'],$row['lifecycle_plan'],$row['lifecycle_category']);
            achbotAudienceEvidenceObserve($counts,(int)$uid,achbotAudienceCombineFact('all',$fact,$scopeFact));
        }
        if ($ok===false||$q->errno) throw new RuntimeException('audience_service_lifecycle_read');
    } finally {$q->close();}
    if ($legacy) {
        // Unlinked paid-looking legacy service invoices may represent an
        // original outcome, but never prove a specific lifecycle transition.
        [$owner,$params]=achbotAudienceIn('p.user_id',$uids);
        $cat=isset($scope['categories'])?'(SELECT sp.catid FROM server_plans sp WHERE sp.id=p.plan_id'.($locked?' FOR UPDATE':'').')':'NULL';
        $q=achbotProviderStatement($db,'SELECT p.user_id,p.server_id,p.plan_id,'.$cat.' AS category FROM pays p'.
            ($locked?' FORCE INDEX (idx_pays_user_v1)':'').' WHERE '.$owner." AND p.checkout_operation_id IS NULL
            AND p.state IN ('paid','approved','auto_cart_approved','paid_with_wallet') AND (".implode(' OR ',$legacy).')'.
            ($locked?' FOR UPDATE':''),str_repeat('i',count($params)),$params);
        try {
            $q->bind_result($uid,$server,$plan,$category);
            while (($ok=$q->fetch())===true) achbotAudienceEvidenceObserve($counts,(int)$uid,
                achbotAudienceCombineFact('all',null,achbotAudienceScopeFact($scope,$server,$plan,$category)));
            if ($ok===false||$q->errno) throw new RuntimeException('audience_service_lifecycle_legacy_read');
        } finally {$q->close();}
    }
    return achbotAudienceEvidenceResults($counts,$node);
}

/** Set-based read of external invoice/receipt originals. An internal
 * Wallet-only checkout or automatic renewal has no external receipt;
 * the service lifecycle and original debit facts own those operations. */
function achbotAudiencePaymentLifecycleCounts(mysqli $db,array $node,int $now,array $uids,bool $locked): array {
    $counts=achbotAudienceEvidenceCounts($uids);
    $scope=[];foreach ($node['scope']??[] as $field=>$ids) $scope[$field]=array_fill_keys($ids,true);
    $routes=achbotAudienceLifecycleRoutes('payment_lifecycle');
    $selected=array_intersect_key($routes,array_fill_keys($node['routes']??array_keys($routes),true));
    [$owner,$params]=achbotAudienceIn('p.user_id',$uids);
    $cat=isset($scope['categories'])?'(SELECT sp.catid FROM server_plans sp WHERE sp.id=p.plan_id'.($locked?' FOR UPDATE':'').')':'NULL';
    $q=achbotProviderStatement($db,'SELECT p.user_id,'.achbotReceiptLifecycleProjection($locked).','.$cat.
        ' FROM pays p'.($locked?' FORCE INDEX (idx_pays_user_v1)':'').
        ' LEFT JOIN users u ON u.userid=p.user_id'.achbotReceiptLifecycleJoins($locked).
        ' WHERE '.$owner.' AND ('.implode(' OR ',$selected).")
        AND (p.state<>'paid_with_wallet' OR a.id IS NOT NULL)
        ORDER BY p.user_id,p.id".($locked?' FOR UPDATE':''),str_repeat('i',count($params)),$params);
    try {
        $q->bind_result($uid,$raw,$category);
        while (($ok=$q->fetch())===true) {
            try {$proof=json_decode((string)$raw,true,64,JSON_THROW_ON_ERROR);}
            catch (JsonException $e) {$proof=null;}
            $fact=null;
            if (is_array($proof)) {
                $proof['receipt']['pay']=array_replace($proof['receipt']['pay'],$proof['pay_extra']);
                $proof['receipt']['attempt']=array_replace($proof['receipt']['attempt'],$proof['attempt_extra']);
                $p=$proof['receipt']['pay'];
                $scopeFact=$p['type']==='INCREASE_WALLET'&&$scope?false:
                    achbotAudienceScopeFact($scope,$p['server_id'],$p['plan_id'],$category);
                $at=null;
                $fact=achbotAudienceCombineFact('all',$scopeFact,
                    achbotReceiptLifecycleFact($proof,$node['basis'],$node['status'],$now,$at));
                if ($fact!==false&&isset($node['payment']))
                    $fact=achbotAudienceCombineFact('all',$fact,achbotPaymentScopeFact($node['payment'],achbotReceiptLifecycleMethod($proof)));
                if ($fact===true&&$node['basis']==='event'&&isset($node['period'])) {
                    $fact=achbotAudiencePeriodFact($node['period'],$at,$now);
                }
            }
            achbotAudienceEvidenceObserve($counts,(int)$uid,$fact);
        }
        if ($ok===false||$q->errno) throw new RuntimeException('audience_payment_lifecycle_read');
    } finally {$q->close();}
    return achbotAudienceEvidenceResults($counts,$node);
}
