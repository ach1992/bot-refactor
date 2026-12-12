<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/ActivityFacts.php';

/** Additional facts reuse the domain journals and the same page evaluator.
 * An observed result is not a new reservation, send, or entitlement. */
function achbotAudienceRichFactKind(string $kind): bool {
    return in_array($kind,['activity','subscription_count','promotion_use','broadcast_delivery'],true);
}
function achbotAudienceRichFactDefinition(array $node,int $now): array {
    $kind=$node['kind'];
    if ($kind==='activity') return achbotAudienceActivityDefinition($node,$now);
    $base=['kind','operator','value'];$optional=['upper'];
    if ($kind==='subscription_count') {
        achbotAudienceFields($node,[...$base,'status'],[...$optional,'days','scope']);
        if (!is_string($node['status'])) throw new InvalidArgumentException('audience_subscription_status');
        $days=achbotAudienceDays($node['days']??0);
        if (($node['status']==='expiring'&&$days===0)||($node['status']!=='expiring'&&array_key_exists('days',$node)))
            throw new InvalidArgumentException('audience_subscription_window');
        achbotAudienceOrderStatus($node['status'],$now,$days);
        if (array_key_exists('scope',$node)) {
            if (!is_array($node['scope'])) throw new InvalidArgumentException('audience_subscription_scope');
            achbotAudienceFields($node['scope'],[],['servers','plans','categories']);
            foreach ($node['scope'] as $ids) achbotAudienceIds($ids);
        }
    } elseif ($kind==='promotion_use') {
        achbotAudienceFields($node,[...$base,'rules','status'],[...$optional,'period']);
        achbotAudienceIds($node['rules']);
        if (!in_array($node['status'],['consumed','ever_consumed','restored'],true))
            throw new InvalidArgumentException('audience_promotion_status');
    } elseif ($kind==='broadcast_delivery') {
        achbotAudienceFields($node,[...$base,'broadcasts'],[...$optional,'period']);
        achbotAudienceIds($node['broadcasts']);
    } else throw new InvalidArgumentException('audience_kind');
    achbotAudienceMeasureFields($node);
    return $node;
}
function achbotAudienceRichFactRead(mysqli $db,array $node,int $now,array $uids,bool $locked): array {
    if (!$uids) return [];
    return match($node['kind']) {
        'activity'=>achbotAudienceActivityFacts($db,$node,$now,$uids,$locked),
        'subscription_count'=>achbotAudienceSubscriptionCounts($db,$node,$now,$uids,$locked),
        'promotion_use'=>achbotAudiencePromotionUses($db,$node,$now,$uids,$locked),
        'broadcast_delivery'=>achbotAudienceBroadcastDelivery($db,$node,$now,$uids,$locked)
    };
}
function achbotAudienceEvidenceCounts(array $uids): array {
    return array_fill_keys($uids,['count'=>0,'unknown'=>false]);
}
function achbotAudienceEvidenceObserve(array &$counts,int $uid,?bool $fact): void {
    if (!isset($counts[$uid])) throw new RuntimeException('audience_history_identity');
    if ($fact===null) $counts[$uid]['unknown']=true;
    elseif ($fact) $counts[$uid]['count']=achbotAudienceActivityAdd($counts[$uid]['count'],1);
}
function achbotAudienceEvidenceResults(array $counts,array $node): array {
    return array_map(static fn($a)=>achbotAudienceLowerBoundFact($a['count'],$a['unknown'],$node),$counts);
}
function achbotAudienceSubscriptionCounts(mysqli $db,array $node,int $now,array $uids,bool $locked): array {
    $counts=achbotAudienceEvidenceCounts($uids);
    $scope=[];foreach ($node['scope']??[] as $field=>$ids) $scope[$field]=array_fill_keys($ids,true);
    [$owner,$params]=achbotAudienceIn('o.userid',$uids);
    [$where,$timeParams]=achbotAudienceOrderStatus($node['status'],$now,$node['days']??0);
    array_push($params,...$timeParams);
    $category=isset($scope['categories'])?'(SELECT sp.catid FROM server_plans sp WHERE sp.id=o.fileid'.($locked?' FOR UPDATE':'').')':'NULL';
    $q=achbotProviderStatement($db,'SELECT o.userid,o.server_id,o.fileid,'.$category.' AS category FROM orders_list o'.
        ($locked?' FORCE INDEX (idx_orders_userid_v1)':'').' WHERE '.$owner.' AND ('.$where.')'.($locked?' FOR UPDATE':''),
        str_repeat('i',count($params)),$params);
    try {
        $q->bind_result($uid,$server,$plan,$cat);
        while (($ok=$q->fetch())===true)
            achbotAudienceEvidenceObserve($counts,(int)$uid,achbotAudienceScopeFact($scope,$server,$plan,$cat));
        if ($ok===false||$q->errno) throw new RuntimeException('audience_subscription_read');
    } finally {$q->close();}
    return achbotAudienceEvidenceResults($counts,$node);
}
/** The existing discount owner defines the legacy usage array. A legacy
 * positive is usable all-time, but has no fabricated consumption time. */
function achbotAudiencePromotionUses(mysqli $db,array $node,int $now,array $uids,bool $locked): array {
    require_once __DIR__.'/../Finance/DiscountUsage.php';
    $counts=achbotAudienceEvidenceCounts($uids);
    $ids=achbotAudienceIds($node['rules']);sort($ids,SORT_NUMERIC);
    $period=$node['period']??null;$lock=$locked?' FOR UPDATE':'';
    $unknownAll=static function() use(&$counts):void {
        foreach ($counts as &$a) $a['unknown']=true;unset($a);
    };
    foreach (array_chunk($ids,4096) as $chunk) {
        [$where,$params]=achbotAudienceIn('id',$chunk);
        $q=achbotProviderStatement($db,'SELECT id,used_by FROM discounts WHERE '.$where.' ORDER BY id'.$lock,
            str_repeat('i',count($params)),$params);
        $seen=[];
        try {
            foreach ($q->get_result() as $row) {
                $seen[(int)$row['id']]=true;
                if ($node['status']==='restored') continue;
                try {$uses=achbotDiscountLegacyUses($row);}
                catch (RuntimeException $e) {$unknownAll();continue;}
                foreach ($uses as $uid) {
                    $id=achbotAudienceActivityInteger($uid);
                    if ($id!==null&&isset($counts[$id]))
                        achbotAudienceEvidenceObserve($counts,$id,achbotAudiencePeriodFact($period,null,$now));
                }
            }
        } finally {$q->close();}
        if (count($seen)!==count($chunk)) $unknownAll();
        [$rules,$params]=achbotAudienceIn('discount_id',$chunk);
        [$owners,$ownerParams]=achbotAudienceIn('userid',$uids);array_push($params,...$ownerParams);
        [$state,$date]=match($node['status']) {
            'consumed'=>["state='consumed'",'consumed_at'],
            'ever_consumed'=>["state IN ('consumed','restored')",'consumed_at'],
            'restored'=>["state='restored'",'restored_at']
        };
        $q=achbotProviderStatement($db,'SELECT userid,FLOOR(UNIX_TIMESTAMP('.$date.')) AS ts FROM discount_redemptions
            WHERE '.$rules.' AND '.$owners.' AND '.$state.$lock,str_repeat('i',count($params)),$params);
        try {
            $q->bind_result($uid,$ts);
            while (($ok=$q->fetch())===true)
                achbotAudienceEvidenceObserve($counts,(int)$uid,achbotAudiencePeriodFact($period,achbotAudienceActivityInteger($ts),$now));
            if ($ok===false||$q->errno) throw new RuntimeException('audience_discount_read');
        } finally {$q->close();}
    }
    return achbotAudienceEvidenceResults($counts,$node);
}
/** ACK is not reading. A retained per-user ACK remains positive, while
 * a compacted original may have an aggregate without its identities. */
function achbotAudienceBroadcastDelivery(mysqli $db,array $node,int $now,array $uids,bool $locked): array {
    require_once __DIR__.'/../Broadcast/Storage.php';
    $counts=achbotAudienceEvidenceCounts($uids);
    $ids=achbotAudienceIds($node['broadcasts']);sort($ids,SORT_NUMERIC);
    $lock=$locked?' FOR UPDATE':'';$period=$node['period']??null;
    foreach ($ids as $id) {
        $job=achbotProviderRow($db,'SELECT id,state,audience_frozen_at,history_summary FROM send_list
            WHERE id=? AND state IN (1,2,3,4) AND NOT '.achbotBroadcastDiscardedDraftSql().$lock,'i',[$id]);
        if (!$job) {
            foreach ($counts as &$a) $a['unknown']=true;unset($a);
            continue;
        }
        $complete=$job['audience_frozen_at']!==null;
        if ($job['history_summary']!==null) {
            $summary=achbotBroadcastReadHistorySummary($job['history_summary']);
            $live=achbotProviderRow($db,"SELECT COUNT(*) AS n,COALESCE(SUM(delivery_state IN ('acknowledged','unknown','sending')),0) AS possible
                FROM broadcast_recipients WHERE broadcast_id=?".$lock,'i',[$id]);
            $c=$summary['counts'];
            $complete=$summary['total']!==null&&(int)$live['n']<=$summary['total']&&
                (int)$live['possible']===$c['acknowledged']+$c['unknown']+$c['sending'];
        }
        [$owner,$values]=achbotAudienceIn('userid',$uids);
        $params=[$id,...$values];$types=str_repeat('i',count($params));$facts=[];
        $q=achbotProviderStatement($db,'SELECT userid,delivery_state,FLOOR(UNIX_TIMESTAMP(resolved_at)) AS ts
            FROM broadcast_recipients WHERE broadcast_id=? AND '.$owner.$lock,$types,$params);
        try {
            foreach ($q->get_result() as $r)
                $facts[(int)$r['userid']]=['state'=>$r['delivery_state'],'ts'=>achbotAudienceActivityInteger($r['ts'])];
        } finally {$q->close();}
        foreach ([
            'broadcast_ad_entries'=>['ack_at','1'],
            'bc_messages'=>['FLOOR(UNIX_TIMESTAMP(sent_at))','message_id>0']
        ] as $table=>[$date,$positive]) {
            $q=achbotProviderStatement($db,'SELECT userid,'.$date.' AS ts FROM '.$table.' WHERE broadcast_id=? AND '.$owner.' AND '.$positive.$lock,$types,$params);
            try {
                foreach ($q->get_result() as $r) {
                    $uid=(int)$r['userid'];$ts=achbotAudienceActivityInteger($r['ts']);
                    if (!isset($facts[$uid])) $facts[$uid]=['state'=>'acknowledged','ts'=>$ts];
                    elseif ($facts[$uid]['state']!=='acknowledged') $facts[$uid]=['state'=>'unknown','ts'=>null];
                    elseif ($facts[$uid]['ts']===null) $facts[$uid]['ts']=$ts;
                }
            } finally {$q->close();}
        }
        foreach ($uids as $uid) {
            $r=$facts[$uid]??null;
            $fact=$r===null?($complete?false:null):match($r['state']) {
                'acknowledged'=>achbotAudiencePeriodFact($period,$r['ts'],$now),
                'unknown','sending'=>null,
                default=>false
            };
            achbotAudienceEvidenceObserve($counts,$uid,$fact);
        }
    }
    return achbotAudienceEvidenceResults($counts,$node);
}
