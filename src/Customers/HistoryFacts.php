<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/ActivityFacts.php';
require_once __DIR__.'/LifecycleFacts.php';

/** Additional facts reuse the domain journals and the same page evaluator.
 * An observed result is not a new reservation, send, or entitlement. */
function achbotAudienceRichFactKind(string $kind): bool {
    return achbotAudienceLifecycleKind($kind)||in_array($kind,['activity','subscription_count','promotion_use','broadcast_delivery'],true);
}
function achbotAudienceRichFactDefinition(array $node,int $now): array {
    $kind=$node['kind'];
    if ($kind==='activity') return achbotAudienceActivityDefinition($node,$now);
    if (achbotAudienceLifecycleKind($kind)) return achbotAudienceLifecycleDefinition($node,$now);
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
    if (achbotAudienceCampaignFactKind($node['kind'])) return achbotAudienceCampaignFactRead($db,$node,$now,$uids,$locked);
    return match($node['kind']) {
        'activity'=>achbotAudienceActivityFacts($db,$node,$now,$uids,$locked),
        'service_lifecycle'=>achbotAudienceServiceLifecycleCounts($db,$node,$now,$uids,$locked),
        'payment_lifecycle'=>achbotAudiencePaymentLifecycleCounts($db,$node,$now,$uids,$locked),
        'subscription_count'=>achbotAudienceSubscriptionCounts($db,$node,$now,$uids,$locked),
        'promotion_use'=>achbotAudiencePromotionUses($db,$node,$now,$uids,$locked),
        'broadcast_delivery'=>achbotAudienceBroadcastDelivery($db,$node,$now,$uids,$locked)
    };
}
function achbotAudienceEvidenceCounts(array $uids): array {
    return array_fill_keys($uids,['count'=>0,'unknown'=>false]);
}
function achbotAudienceEvidenceObserve(array &$counts,int $uid,?bool $fact,int $number=1): void {
    if (!isset($counts[$uid])) throw new RuntimeException('audience_history_identity');
    if ($fact===null) $counts[$uid]['unknown']=true;
    elseif ($fact) $counts[$uid]['count']=achbotAudienceActivityAdd($counts[$uid]['count'],$number);
}
/** Read exact grouped counts when every selected original is positive.
 * Apply the same lower-bound accumulator, not a second policy evaluator. */
function achbotAudienceEvidenceCountRows(mysqli $db,string $sql,array $params,array &$counts): void {
    $q=achbotProviderStatement($db,$sql,str_repeat('i',count($params)),$params);
    try {
        if (!$q->bind_result($uid,$number)) throw new RuntimeException('audience_history_read');
        while (($ok=$q->fetch())===true) {
            $n=achbotCustomerHistoryInteger($number);
            if ($n===null) throw new RuntimeException('audience_activity_numeric_capacity');
            achbotAudienceEvidenceObserve($counts,(int)$uid,true,$n);
        }
        if ($ok===false||$q->errno) throw new RuntimeException('audience_history_read');
    } finally {$q->close();}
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
    $from=' FROM orders_list o'.($locked?' FORCE INDEX (idx_orders_userid_v1)':'').' WHERE '.$owner.' AND ('.$where.')';
    if (!$locked&&!$scope) {
        achbotAudienceEvidenceCountRows($db,'SELECT o.userid,COUNT(*)'.$from.' GROUP BY o.userid',$params,$counts);
        return achbotAudienceEvidenceResults($counts,$node);
    }
    $category=isset($scope['categories'])?'(SELECT sp.catid FROM server_plans sp WHERE sp.id=o.fileid'.($locked?' FOR UPDATE':'').')':'NULL';
    $q=achbotProviderStatement($db,'SELECT o.userid,o.server_id,o.fileid,'.$category.' AS category'.$from.($locked?' FOR UPDATE':''),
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
        $fields=$node['status']==='restored'&&!$locked?'id':'id,used_by';
        $q=achbotProviderStatement($db,'SELECT '.$fields.' FROM discounts WHERE '.$where.' ORDER BY id'.$lock,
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
        $from=' FROM discount_redemptions WHERE '.$rules.' AND '.$owners.' AND '.$state;
        if (!$locked&&$period===null) {
            achbotAudienceEvidenceCountRows($db,'SELECT userid,COUNT(*)'.$from.' GROUP BY userid',$params,$counts);
            continue;
        }
        $q=achbotProviderStatement($db,'SELECT userid,FLOOR(UNIX_TIMESTAMP('.$date.')) AS ts'.$from.$lock,
            str_repeat('i',count($params)),$params);
        try {
            $q->bind_result($uid,$ts);
            while (($ok=$q->fetch())===true)
                achbotAudienceEvidenceObserve($counts,(int)$uid,achbotAudiencePeriodFact($period,achbotAudienceActivityInteger($ts),$now));
            if ($ok===false||$q->errno) throw new RuntimeException('audience_discount_read');
        } finally {$q->close();}
    }
    return achbotAudienceEvidenceResults($counts,$node);
}
/** Merge source evidence in original recipient, advertising, message
 * order. Conflicting journal states remain unknown, not positive ACKs. */
function achbotAudienceBroadcastEvidenceRow(array &$facts,int $uid,int $source,string $state,mixed $rawTime): void {
    $ts=achbotAudienceActivityInteger($rawTime);
    if ($source===0||!isset($facts[$uid])) $facts[$uid]=['state'=>$state,'ts'=>$ts];
    elseif ($facts[$uid]['state']!=='acknowledged') $facts[$uid]=['state'=>'unknown','ts'=>null];
    elseif ($facts[$uid]['ts']===null) $facts[$uid]['ts']=$ts;
}
function achbotAudienceBroadcastObserveJob(array &$counts,array $facts,bool $complete,?array $period,int $now): void {
    foreach ($facts as $uid=>$r) {
        $fact=match($r['state']) {
            'acknowledged'=>achbotAudiencePeriodFact($period,$r['ts'],$now),
            'unknown','sending'=>null,
            default=>false
        };
        achbotAudienceEvidenceObserve($counts,$uid,$fact);
    }
    // A complete job's missing owners are definite negatives; no work is
    // needed for them. Incomplete history cannot establish absence.
    if (!$complete) foreach ($counts as $uid=>&$a)
        if (!isset($facts[$uid])) $a['unknown']=true;
    unset($a);
}
function achbotAudienceBroadcastComplete(array $job,?array $live): bool {
    if ($job['history_summary']===null) return $job['audience_frozen_at']!==null;
    $summary=achbotBroadcastReadHistorySummary($job['history_summary']);
    $c=$summary['counts'];
    return $summary['total']!==null&&(int)($live['n']??0)<=$summary['total']&&
        (int)($live['possible']??0)===$c['acknowledged']+$c['unknown']+$c['sending'];
}
/** One evidence reader for both paths. Definitive admission keeps the
 * original per-job lock order. Observation batches sources and retains
 * only one job's owner facts at a time. */
function achbotAudienceBroadcastEvidence(mysqli $db,array $ids,array $uids,bool $locked): iterable {
    [$job,$jobParams]=achbotAudienceIn('broadcast_id',$ids);
    [$owner,$ownerParams]=achbotAudienceIn('userid',$uids);
    $params=[...$jobParams,...$ownerParams];$types=str_repeat('i',count($params));
    $parts=[];
    foreach ([
        // Native recipient journal writes UTC_TIMESTAMP into DATETIME; do not
        // reinterpret it in the connection's local time zone.
        ['broadcast_recipients','delivery_state',"TIMESTAMPDIFF(SECOND,'1970-01-01 00:00:00',resolved_at)",'1','user_row_id'],
        ['broadcast_ad_entries',"'acknowledged'",'ack_at','1','user_row_id'],
        ['bc_messages',"'acknowledged'",'FLOOR(UNIX_TIMESTAMP(sent_at))','message_id>0','id']
    ] as $source=>[$table,$state,$date,$positive,$entry]) {
        $parts[]='SELECT broadcast_id,userid,'.$source.' AS source,'.$state.' AS state,'.$date.' AS ts,'.$entry.' AS entry_id FROM '.
            $table.' WHERE '.$job.' AND '.$owner.' AND '.$positive.($locked?' ORDER BY entry_id FOR UPDATE':'');
    }
    // Native owner pages and the small internal job batch keep this UNION
    // below the statement parameter budget. It never limits selected jobs.
    if (!$locked) {
        $parts=[implode(' UNION ALL ',$parts).' ORDER BY broadcast_id,source,entry_id'];
        $params=[...$params,...$params,...$params];$types=str_repeat('i',count($params));
    }
    foreach ($parts as $sql) {
        $q=achbotProviderStatement($db,$sql,$types,$params);
        try {
            if (!$q->bind_result($bid,$uid,$source,$state,$ts,$entry))
                throw new RuntimeException('audience_broadcast_read');
            while (($ok=$q->fetch())===true) yield [(int)$bid,(int)$uid,(int)$source,$state,$ts];
            if ($ok===false||$q->errno) throw new RuntimeException('audience_broadcast_read');
        } finally {$q->close();}
    }
}
/** ACK is not reading. A retained per-user ACK remains positive, while
 * a compacted original may have an aggregate without its identities. */
function achbotAudienceBroadcastJobFacts(mysqli $db,array $ids,array $uids,bool $locked): iterable {
    require_once __DIR__.'/../Broadcast/Storage.php';
    $ids=achbotAudienceIds($ids);sort($ids,SORT_NUMERIC);
    $lock=$locked?' FOR UPDATE':'';
    foreach (array_chunk($ids,$locked?1:32) as $chunk) {
        [$where,$params]=achbotAudienceIn('id',$chunk);
        $q=achbotProviderStatement($db,'SELECT id,state,audience_frozen_at,history_summary FROM send_list
            WHERE '.$where.' AND state IN (1,2,3,4) AND NOT '.achbotBroadcastDiscardedDraftSql().' ORDER BY id'.$lock,
            str_repeat('i',count($params)),$params);
        $jobs=[];$summarized=[];
        try {
            foreach ($q->get_result() as $job) {
                $id=(int)$job['id'];$jobs[$id]=$job;
                if ($job['history_summary']!==null) $summarized[]=$id;
            }
        } finally {$q->close();}
        foreach ($chunk as $id) if (!isset($jobs[$id])) yield $id=>['facts'=>[],'complete'=>false];
        if (!$jobs) continue;
        $live=[];
        if ($summarized) {
            // Preserve the original definitive aggregate/locking read.
            $aggregate="COUNT(*) AS n,COALESCE(SUM(delivery_state IN ('acknowledged','unknown','sending')),0) AS possible";
            if ($locked) {
                $live[$summarized[0]]=achbotProviderRow($db,'SELECT '.$aggregate.
                    ' FROM broadcast_recipients WHERE broadcast_id=? FOR UPDATE','i',$summarized);
            } else {
                [$where,$params]=achbotAudienceIn('broadcast_id',$summarized);
                $q=achbotProviderStatement($db,'SELECT broadcast_id,'.$aggregate.' FROM broadcast_recipients WHERE '.$where.
                    ' GROUP BY broadcast_id',str_repeat('i',count($params)),$params);
                try {foreach ($q->get_result() as $r) $live[(int)$r['broadcast_id']]=$r;}
                finally {$q->close();}
            }
        }
        $complete=[];
        foreach ($jobs as $id=>$job) $complete[$id]=achbotAudienceBroadcastComplete($job,$live[$id]??null);
        $current=null;$facts=[];
        foreach (achbotAudienceBroadcastEvidence($db,array_keys($jobs),$uids,$locked) as [$bid,$uid,$source,$state,$ts]) {
            if ($current!==$bid) {
                if ($current!==null) {
                    yield $current=>['facts'=>$facts,'complete'=>$complete[$current]];
                    unset($complete[$current]);
                }
                $current=$bid;$facts=[];
            }
            achbotAudienceBroadcastEvidenceRow($facts,$uid,$source,$state,$ts);
        }
        if ($current!==null) {
            yield $current=>['facts'=>$facts,'complete'=>$complete[$current]];
            unset($complete[$current]);
        }
        foreach ($complete as $id=>$known) yield $id=>['facts'=>[],'complete'=>$known];
    }
}
function achbotAudienceBroadcastDelivery(mysqli $db,array $node,int $now,array $uids,bool $locked): array {
    $counts=achbotAudienceEvidenceCounts($uids);
    foreach (achbotAudienceBroadcastJobFacts($db,$node['broadcasts'],$uids,$locked) as $job)
        achbotAudienceBroadcastObserveJob($counts,$job['facts'],$job['complete'],$node['period']??null,$now);
    return achbotAudienceEvidenceResults($counts,$node);
}

/** Internal, resolved campaign leaves use the same page executor. They are
 * not arbitrary standalone customer-group authoring primitives. */
function achbotAudienceCampaignFactKind(string $kind): bool {
    return in_array($kind,['campaign_no_success_after_ack','campaign_customer_capacity'],true);
}
function achbotAudienceCampaignFactDefinition(array $node,int $now): array {
    if ($node['kind']==='campaign_customer_capacity') {
        achbotAudienceFields($node,['kind','campaign']);achbotAudienceInt($node['campaign'],1);
    } else {
        achbotAudienceFields($node,['kind','broadcast','metrics']);
        achbotAudienceInt($node['broadcast'],1);
        achbotServiceCompletionMetrics($node['metrics']);
    }
    return $node;
}
function achbotAudienceCampaignFactRead(mysqli $db,array $node,int $now,array $uids,bool $locked): array {
    if (!$uids) return [];
    if ($node['kind']==='campaign_customer_capacity') {
        require_once __DIR__.'/../Finance/PromotionRules.php';
        $rule=achbotProviderRow($db,"SELECT * FROM discounts WHERE id=? AND rule_mode='campaign'".($locked?' FOR UPDATE':''),'i',[$node['campaign']]);
        $terms=$rule?achbotPromotionTerms($rule,$now):null;
        if ($terms===null) return array_fill_keys($uids,null);
        if (!achbotPromotionRuleActive($rule,$terms,$now)) return array_fill_keys($uids,false);
        try {
            $held=(int)$rule['expire_count']===-1?0:achbotDiscountHeldLocked($db,(int)$rule['id'],$locked);
            return array_map(static fn($reason)=>$reason===null,achbotDiscountCapacityPage($db,$rule,$uids,$held,$locked));
        } catch (RuntimeException $e) {
            if ($e->getMessage()!=='discount_history_invalid') throw $e;
            return array_fill_keys($uids,null);
        }
    }
    $anchors=[];
    foreach (achbotAudienceBroadcastJobFacts($db,[$node['broadcast']],$uids,$locked) as $job)
        foreach ($job['facts'] as $uid=>$fact)
            if ($fact['state']==='acknowledged' && $fact['ts']!==null && $fact['ts']>0 && $fact['ts']<=$now)
                $anchors[$uid]=$fact['ts'];
    return achbotServiceNoCompletionAfter($db,$node['metrics'],$uids,$anchors,$now,$locked);
}
