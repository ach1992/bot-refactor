<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Policy.php';
require_once __DIR__.'/DomainLease.php';
require_once __DIR__.'/../Broadcast/Retention.php';
require_once __DIR__.'/../Broadcast/HistoryCleanup.php';
require_once __DIR__.'/../Broadcast/ActionRetention.php';
require_once __DIR__.'/../Broadcast/AutomationRetention.php';
require_once __DIR__.'/../Broadcast/DraftRetention.php';
require_once __DIR__.'/../Finance/DraftRetention.php';
require_once __DIR__.'/../Finance/FollowupRetention.php';
require_once __DIR__.'/../Finance/OperationalRetention.php';
require_once __DIR__.'/../Finance/DeliveryRetention.php';
require_once __DIR__.'/../Services/PlanRetention.php';
require_once __DIR__.'/../Subscription/ImportRetention.php';

/** All SQL fragments here are internal, registered domain identifiers.
 * Public requests carry only category, token and exact control revision. */
function achbotStorageWrite(mysqli $db,string $sql,string $types,array $values): void {
    $q=achbotProviderStatement($db,$sql,$types,$values);
    $n=$q->affected_rows;$q->close();
    if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('storage_checkpoint_write');
}
function achbotStorageRequest(mysqli $db,string $token,bool $locked=false): ?array {
    if (!preg_match('/^[a-f0-9]{32}$/D',$token)) return null;
    return achbotProviderRow($db,'SELECT * FROM storage_maintenance WHERE token=?'.($locked?' FOR UPDATE':''),'s',[$token]);
}
/** Freeze the source roster and each independent primary-key horizon at
 * admission. A future handler must not enter an older approved request.
 * Same-table sources share a single MAX(id) observation. */
function achbotStoragePlan(mysqli $db,string $category,?array $policy=null): array {
    $sources=achbotStorageCategories()[$category]??null;
    if ($category==='broadcast_history') {
        $mode=match($policy['history']['mode']??null){'smart'=>1,'deep'=>2,default=>0};
        $sources=array_filter($sources,static fn($source)=>$source['mode']===$mode);
    }
    if (!$sources) throw new InvalidArgumentException('storage_category');
    $ceilings=[];$plan=[];
    foreach ($sources as $key=>$definition) {
        $table=$definition['table'];
        $ceilings[$table]??=(int)achbotProviderRow($db,"SELECT COALESCE(MAX(id),0) AS n FROM ".$table)['n'];
        $plan[]=['source'=>$key,'ceiling'=>$ceilings[$table]];
    }
    return $plan;
}
/** Only known, versioned handlers may run. Do not rebuild the plan from
 * today's registry or guess a missing/unknown source after an upgrade.
 * Additions to a category leave existing pinned subsets valid. */
function achbotStorageReadPlan(array $row): array {
    $known=achbotStorageCategories()[$row['category']]??[];
    try {$plan=json_decode((string)$row['source_plan'],true,32,JSON_THROW_ON_ERROR);}
    catch (JsonException $e) {throw new RuntimeException('storage_source_plan_invalid',0,$e);}
    if (!is_array($plan) || !$plan || !array_is_list($plan))
        throw new RuntimeException('storage_source_plan_invalid');
    $seen=[];$ceilings=[];
    foreach ($plan as $part) {
        if (!is_array($part) || array_keys($part)!==['source','ceiling'] ||
            !is_string($part['source']) || !isset($known[$part['source']]) ||
            isset($seen[$part['source']]) || !is_int($part['ceiling']) || $part['ceiling']<0)
            throw new RuntimeException('storage_source_plan_invalid');
        $table=$known[$part['source']]['table'];
        if (isset($ceilings[$table]) && $ceilings[$table]!==$part['ceiling'])
            throw new RuntimeException('storage_source_plan_invalid');
        $ceilings[$table]=$part['ceiling'];
        $seen[$part['source']]=true;
    }
    if ($row['category']==='broadcast_history' && (count($plan)!==1 || $row['policy_revision']===null))
        throw new RuntimeException('storage_source_plan_invalid');
    $index=(int)$row['source_index'];
    if (!isset($plan[$index]) || $plan[$index]['ceiling']!==(int)$row['ceiling_id'])
        throw new RuntimeException('storage_source_plan_cursor');
    return $plan;
}
function achbotStorageSource(array $row): array {
    $key=achbotStorageReadPlan($row)[(int)$row['source_index']]['source'];
    return achbotStorageCategories()[$row['category']][$key];
}
function achbotStorageCreateLocked(mysqli $db,int $actor,string $category,array $policy,bool $automatic): array {
    $plan=achbotStoragePlan($db,$category,$policy);
    $days=$category==='broadcast_history'?$policy['history']['days']:$policy['days'][$category];$cutoff=achbotStorageCutoff($days,time());
    $token=bin2hex(random_bytes(16));
    achbotStorageWrite($db,'INSERT INTO storage_maintenance(token,actor,category,policy_revision,state,retention_days,cutoff,source_plan,ceiling_id,requested_at,last_served_at)
        VALUES (?,?,?,?,?,?,?,?,?,UTC_TIMESTAMP(6),UTC_TIMESTAMP(6))','sisssiisi',[$token,$actor,$category,$automatic?$policy['revision']:null,
        $automatic?'queued':'previewing',$days,$cutoff,json_encode($plan,JSON_THROW_ON_ERROR),$plan[0]['ceiling']]);
    return ['status'=>$automatic?'queued':'previewing','request'=>achbotStorageRequest($db,$token)];
}

/** Start a read-only, resumable preview under current authority. A single
 * category, original cutoff and per-source ID ceilings are pinned. Counts are estimates,
 * not a reservation of rows; all source predicates are rechecked at cleanup.
 * No business deadlines, payment/provider actions or DDL are involved. */
function achbotStorageBeginPreview(mysqli $db,int $actor,int $primary,string $category): array {
    return achbotStorageLease($db,static function() use($db,$actor,$primary,$category): array {
        return achbotStorageAtomic($db,static function() use($db,$actor,$primary,$category): array {
            if ($category==='broadcast_history' || !achbotStorageCategoryAllowed(achbotStorageRole($db,$actor,$primary,true),$category))
                return ['status'=>'denied'];
            return achbotStorageCreateLocked($db,$actor,$category,achbotStoragePolicyRead($db),false);
        });
    },['status'=>'busy']);
}

/** Bound control callbacks to the actor, request identity and revision.
 * A current settings administrator can stop another actor's request, but not approve/resume it as that
 * actor. A new Owner request can replace revoked work without replaying it.
 */
/** Release only this automatic request's outstanding journal. A paused
 * request retains its committed counts and can re-plan the current target
 * on resume; it must not monopolize otherwise available message actions. */
function achbotStorageHistoryStopLocked(mysqli $db,int $request): void {
    $q=achbotProviderStatement($db,"UPDATE broadcast_history_cleanup SET state='revoked',finished_at=UTC_TIMESTAMP(6)
        WHERE storage_request_id=? AND state='queued'",'i',[$request]);
    $q->close();
    if ($db->warning_count!==0) throw new RuntimeException('storage_history_stop_warning');
}

function achbotStorageControl(mysqli $db,int $actor,int $primary,string $token,int $version,string $action): array {
    return achbotStorageLease($db,static function() use($db,$actor,$primary,$token,$version,$action): array {
        return achbotStorageAtomic($db,static function() use($db,$actor,$primary,$token,$version,$action): array {
            $row=achbotStorageRequest($db,$token,true);
            $role=achbotStorageRole($db,$actor,$primary,true);
            if (!$row || !achbotStorageCategoryAllowed($role,$row['category']) ||
                ($actor!==(int)$row['actor'] && !(achbotStorageAllowed($role) && in_array($action,['pause','cancel'],true))))
                return ['status'=>'denied'];
            if ((int)$row['control_version']!==$version) return ['status'=>'stale','request'=>$row];
            $state=$row['state'];$next=match($action) {
                'confirm'=>$state==='ready'?'queued':null,
                'pause'=>match($state) {'previewing'=>'paused_preview','queued'=>'paused_cleanup',default=>null},
                'resume'=>match($state) {'paused_preview'=>'previewing','paused_cleanup'=>'queued',default=>null},
                'cancel'=>in_array($state,['previewing','ready','queued','paused_preview','paused_cleanup'],true)?'cancelled':null,
                default=>null
            };
            if ($next===null) return ['status'=>'stale','request'=>$row];
            if ($action==='resume' && $row['policy_revision']!==null && !achbotStorageAutoAuthorized($db,$primary,$row))
                $next='revoked';
            achbotStorageWrite($db,"UPDATE storage_maintenance SET state=?,control_version=control_version+1,
                next_due=0,last_reason=NULL,last_served_at=UTC_TIMESTAMP(6),
                finished_at=IF(? IN ('cancelled','revoked'),UTC_TIMESTAMP(6),NULL)
                WHERE id=?",'ssi',[$next,$next,(int)$row['id']]);
            if ($row['category']==='broadcast_history' && in_array($next,['paused_cleanup','cancelled','revoked'],true))
                achbotStorageHistoryStopLocked($db,(int)$row['id']);
            return ['status'=>$next,'request'=>achbotStorageRequest($db,$token)];
        });
    },['status'=>'busy']);
}

/** History is bounded by keyset pagination, not a total-history cap. No
 * raw invoice payload, recipient identity or credential is returned. */
function achbotStorageHistory(mysqli $db,int $actor,int $primary,?int $before,int $batch): ?array {
    if ($batch<=0 || ($before!==null && $before<=0)) throw new InvalidArgumentException('storage_history_page');
    $role=achbotStorageRole($db,$actor,$primary,false);
    if (!achbotStorageAllowed($role)) return null;
    $sql='SELECT * FROM storage_maintenance WHERE 1=1';$types='';$values=[];
    if ($before!==null) {$sql.=' AND id<?';$types.='i';$values[]=$before;}
    $q=achbotProviderStatement($db,$sql.' ORDER BY id DESC LIMIT ?',$types.'i',[...$values,$batch]);
    $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    return $rows;
}

/** Inventory is local metadata only. DATA_FREE can represent shared space
 * and must not be summed or presented as OS disk reclaimed. */
function achbotStorageInventory(mysqli $db,int $actor,int $primary): ?array {
    if (!achbotStorageAllowed(achbotStorageRole($db,$actor,$primary,false))) return null;
    $q=achbotProviderStatement($db,"SELECT TABLE_NAME AS name,ENGINE AS engine,TABLE_ROWS AS estimated_rows,
        DATA_LENGTH AS data_bytes,INDEX_LENGTH AS index_bytes,DATA_FREE AS reusable_estimate
        FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_TYPE='BASE TABLE'
        ORDER BY TABLE_NAME");
    $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    return ['tables'=>$rows,'estimate'=>true,'physical_bytes'=>null];
}

function achbotStorageTarget(mysqli $db,array $row): ?array {
    if ((int)$row['cutoff']===0) return null;
    $id=(int)$row['cursor_id'];$ceiling=(int)$row['ceiling_id'];
    $source=achbotStorageSource($row);
    if ($source['handler']==='broadcast_history') {
        if ((int)$row['target_id']>0) return ['id'=>(int)$row['target_id']];
        return achbotProviderRow($db,'SELECT s.id FROM send_list s WHERE s.id>? AND s.id<=? AND s.state IN (3,4)
            AND COALESCE(s.updated_at,s.history_observed_at)<=FROM_UNIXTIME(?)
            AND (s.history_observed_at IS NULL OR s.history_observed_at<=FROM_UNIXTIME(?))
            AND (s.state=3 OR s.history_observed_at IS NOT NULL)
            AND NOT '.achbotBroadcastDiscardedDraftSql('s.').' ORDER BY s.id LIMIT 1',
            'iiii',[$id,$ceiling,(int)$row['cutoff'],(int)$row['cutoff']]);
    }
    if ($source['handler']==='advertising') {
        if ((int)$row['target_id']>0) return ['id'=>(int)$row['target_id']];
        return achbotProviderRow($db,'SELECT s.id FROM send_list s
            WHERE s.id>? AND s.id<=? AND s.state IN (3,4) AND s.tracking_seconds IS NOT NULL
            AND EXISTS (SELECT 1 FROM broadcast_ad_entries e WHERE e.broadcast_id=s.id)
            ORDER BY s.id LIMIT 1','ii',[$id,$ceiling]);
    }
    if ($source['handler']==='automation_members') {
        if ((int)$row['target_id']>0) return ['id'=>(int)$row['target_id']];
        return achbotAutomationRetentionNext($db,(int)$row['cutoff'],$ceiling,$id,$source['schedule']??false);
    }
    if ($source['handler']==='draft')
        return achbotDraftRetentionNextTarget($db,(int)$row['cutoff'],$ceiling,$row['cursor_time'],$id);
    if ($source['handler']==='followup')
        return ($source['operational']??false)?achbotOperationalRetentionNext($db,(int)$row['cutoff'],$ceiling,$id):
            achbotFollowupRetentionNext($db,(int)$row['cutoff'],$ceiling,$id,$source['paid_credit'],$source['extras']??false);
    if ($source['handler']==='service_delivery')
        return achbotDeliveryRetentionNext($db,(int)$row['cutoff'],$ceiling,$id,$source['nonpaid']??false);
    if ($source['handler']==='plan_preparation')
        return achbotPlanRetentionNext($db,(int)$row['cutoff'],$ceiling,$id);
    if ($source['handler']==='import_preview')
        return achbotImportRetentionNext($db,(int)$row['cutoff'],$ceiling,$id);
    if ($source['handler']==='broadcast_draft')
        return achbotBroadcastDraftRetentionNext($db,(int)$row['cutoff'],$ceiling,$id);
    if ($source['handler']==='action_history')
        return achbotActionRetentionNext($db,(int)$row['cutoff'],$ceiling,$id);
    throw new RuntimeException('storage_handler_missing');
}
/** Advertising compaction can remove the last retained per-recipient ACK.
 * Observe only the ready request's pinned scope and reuse native eligibility.
 * This is an advisory, not a retention hold or a confirmation condition. */
function achbotStorageAdvertisingCleanupDependencies(mysqli $db,array $row): array {
    if ($row['category']!=='advertising' || $row['state']!=='ready' ||
        $row['policy_revision']!==null || (int)$row['cutoff']===0) return [];
    $plan=achbotStorageReadPlan($row);
    if (count($plan)!==1 || $plan[0]['source']!=='advertising-v1') return [];
    require_once __DIR__.'/../Broadcast/CampaignStages.php';
    $cutoff=(int)$row['cutoff'];
    $q=achbotProviderStatement($db,"SELECT s.id FROM send_list s
        JOIN broadcast_automations a ON a.id=s.automation_id
        WHERE a.campaign_id IS NOT NULL AND s.id<=? AND s.state IN (3,4)
        AND s.tracking_seconds IS NOT NULL AND EXISTS (
            SELECT 1 FROM broadcast_ad_entries e WHERE e.broadcast_id=s.id AND ".
            achbotAdRetentionEligibleSql().') ORDER BY s.id','iii',[$plan[0]['ceiling'],$cutoff,$cutoff]);
    try {$ids=array_column($q->get_result()->fetch_all(MYSQLI_ASSOC),'id');}
    finally {$q->close();}
    $eligible=[];$affected=[];
    foreach (achbotCampaignStageCleanupDependencies($db,$ids) as $stage) {
        $jobs=[];
        foreach ($stage['occurrences'] as $id) {
            $eligible[$id]??=achbotAdRetentionPreview($db,$id,$cutoff)['eligible']>0;
            if ($eligible[$id]) $jobs[]=$id;
        }
        if ($jobs) {$stage['occurrences']=$jobs;$affected[]=$stage;}
    }
    return $affected;
}
function achbotStorageAutoEnabled(array $p,string $category): bool {
    return $category==='broadcast_history'?$p['history']['mode']!=='off':($p['automatic'][$category]??false);
}
function achbotStorageAutoAuthorized(mysqli $db,int $primary,array $row): bool {
    $p=achbotStoragePolicyRead($db);
    $role=achbotStorageRole($db,(int)$row['actor'],$primary,true);
    return $p['revision']!==null && $p['revision']===$row['policy_revision'] &&
        $p['actor']===(int)$row['actor'] && achbotStorageAutoEnabled($p,$row['category']) &&
        ($row['category']!=='broadcast_history' || (achbotStorageSource($row)['mode']===($p['history']['mode']==='deep'?2:1) &&
            (int)$row['retention_days']===$p['history']['days'])) &&
        achbotStorageAllowed($role) && achbotStorageCategoryAllowed($role,$row['category']);
}

/** Reuse the Cron cadence; schedule at most one due category each turn.
 * No automatic work on a missing settings document. An explicit policy
 * revision owns queued automatic work, and disabling or changing it stops
 * the old authorization before the next mutation. */
function achbotStorageScheduleAutomatic(mysqli $db,int $primary): array {
    return achbotStorageLease($db,static function() use($db,$primary): array {
        return achbotStorageAtomic($db,static function() use($db,$primary): array {
            $p=achbotStoragePolicyRead($db);
            if (!$p['actor'] || (!in_array(true,$p['automatic'],true) && $p['history']['mode']==='off')) return ['status'=>'off'];
            $role=achbotStorageRole($db,$p['actor'],$primary,true);
            if (!achbotStorageAllowed($role)) return ['status'=>'revoked'];
            $now=time();
            // Fair choice: enabled category with the oldest last run.
            $due=[];
            foreach (achbotStorageCategories() as $category=>$_) {
                if (!achbotStorageAutoEnabled($p,$category) || !achbotStorageCategoryAllowed($role,$category)) continue;
                $active=achbotProviderRow($db,"SELECT id FROM storage_maintenance WHERE category=? AND policy_revision=?
                    AND state IN ('queued','paused_cleanup') LIMIT 1",'ss',[$category,$p['revision']]);
                if ($active) continue;
                $last=achbotProviderRow($db,"SELECT COALESCE(TIMESTAMPDIFF(SECOND,'1970-01-01 00:00:00',MAX(requested_at)),0) AS t FROM storage_maintenance
                    WHERE category=? AND policy_revision=?",'ss',[$category,$p['revision']]);
                $t=(int)$last['t'];
                if ($t===0 || $now-$t>=$p['interval_seconds']) $due[$category]=$t;
            }
            if (!$due) return ['status'=>'not_due'];
            asort($due,SORT_NUMERIC);
            return achbotStorageCreateLocked($db,$p['actor'],array_key_first($due),$p,true);
        });
    },['status'=>'busy']);
}

/** Shared request checkpoint. All counters and domain mutations commit
 * together. Preview counters remain immutable after the ready transition. */
function achbotStorageFinish(mysqli $db,array $row,string $next,?string $reason=null): void {
    $index=$next==='ready'?0:(int)$row['source_index'];
    $ceiling=$next==='ready'?achbotStorageReadPlan($row)[0]['ceiling']:(int)$row['ceiling_id'];
    achbotStorageWrite($db,"UPDATE storage_maintenance SET state=?,control_version=control_version+1,
        source_index=?,ceiling_id=?,cursor_id=IF(?='ready',0,cursor_id),cursor_time=IF(?='ready',NULL,cursor_time),
        target_id=0,entry_cursor=0,next_due=0,last_served_at=UTC_TIMESTAMP(6),last_reason=COALESCE(?,last_reason),
        finished_at=IF(? IN ('done','revoked','cancelled'),UTC_TIMESTAMP(6),NULL) WHERE id=?",
        'siissssi',[$next,$index,$ceiling,$next,$next,$reason,$next,(int)$row['id']]);
}

/** Advance only the pinned plan. Preview and cleanup walk the same
 * ordered sources with independent cursors. The ready transition resets
 * the complete plan to its first source, preserving estimate counters. */
function achbotStorageAdvance(mysqli $db,array $row,bool $preview): array {
    $plan=achbotStorageReadPlan($row);
    $next=(int)$row['source_index']+1;
    if (isset($plan[$next])) {
        achbotStorageWrite($db,"UPDATE storage_maintenance SET source_index=?,ceiling_id=?,cursor_id=0,cursor_time=NULL,
            target_id=0,entry_cursor=0,next_due=0,last_served_at=UTC_TIMESTAMP(6) WHERE id=?",
            'iii',[$next,$plan[$next]['ceiling'],(int)$row['id']]);
        return ['status'=>'progress','eligible'=>0,'excluded'=>0,'blocked'=>0,'payload_bytes'=>0];
    }
    achbotStorageFinish($db,$row,$preview?'ready':'done');
    return ['status'=>$preview?'ready':'done'];
}

/** One bounded domain turn. For payments the original session lease is
 * acquired before the SQL transaction. Role recheck, original source locks
 * and durable checkpoint share that transaction. */
function achbotStorageApply(mysqli $db,int $primary,array $pick,?array $target,int $batch,string $domainLease): array {
    return achbotStorageAtomic($db,static function() use($db,$primary,$pick,$target,$batch,$domainLease): array {
        $row=achbotStorageRequest($db,$pick['token'],true);
        if (!$row || !in_array($row['state'],['previewing','queued'],true))
            return ['status'=>'idle'];
        $role=achbotStorageRole($db,(int)$row['actor'],$primary,true);
        if (!achbotStorageCategoryAllowed($role,$row['category']) ||
            ($row['policy_revision']!==null && !achbotStorageAutoAuthorized($db,$primary,$row))) {
            if ($row['category']==='broadcast_history') achbotStorageHistoryStopLocked($db,(int)$row['id']);
            achbotStorageFinish($db,$row,'revoked','authority_changed');
            return ['status'=>'revoked'];
        }
        $preview=$row['state']==='previewing';
        $source=achbotStorageSource($row);
        if ($row['source_plan']!==$pick['source_plan'] || $row['source_index']!==$pick['source_index'] ||
            $row['ceiling_id']!==$pick['ceiling_id'])
            throw new RuntimeException('storage_source_plan_changed');
        $draftPage=$preview && $source['handler']==='draft';
        if (!$target && !$draftPage) return achbotStorageAdvance($db,$row,$preview);
        $id=(int)($target['id']??0);$cursor=(int)$row['cursor_id'];$time=$row['cursor_time'];
        $entry=0;$current=0;$eligible=0;$excluded=0;$blocked=0;$bytes=0;$reason=null;
        if ($source['handler']==='broadcast_history') {
            if ($preview) throw new LogicException('storage_history_automatic_only');
            $r=achbotBroadcastAutomaticHistoryLocked($db,$row,$id,$source['mode'],$batch);
            $eligible=$r['removed'];$excluded=$r['excluded'];$blocked=$r['blocked'];$reason=$r['reason'];
            if ($r['done']) $cursor=$id;else $current=$id;
        } elseif ($source['handler']==='draft') {
            if (!$preview && !in_array($domainLease,['owned','borrowed'],true)) {
                achbotStorageWrite($db,"UPDATE storage_maintenance SET next_due=?,last_served_at=UTC_TIMESTAMP(6),
                    last_reason=? WHERE id=?",'isi',[time()+1,$domainLease==='busy'?'payment_busy':'payment_lease_unavailable',(int)$row['id']]);
                return ['status'=>'deferred'];
            }
            if ($preview) {
                $r=achbotDraftRetentionPreviewPage($db,(int)$row['cutoff'],(int)$row['ceiling_id'],$time,$cursor,$batch);
                if (!$r['scanned']) return achbotStorageAdvance($db,$row,true);
                $eligible=$r['eligible'];$bytes=$r['payload_bytes'];$excluded=$r['scanned']-$eligible;
                $blocked=$r['blocked'];$reason=$blocked?'draft_evidence_unconfirmed':null;
                $cursor=$r['cursor_id'];$time=$r['cursor_time'];
            } else {
                $r=achbotDraftRetentionCompactLocked($db,$id,(int)$row['cutoff']);
                $eligible=(int)$r['compacted'];$bytes=$r['payload_bytes'];
                $excluded=1-$eligible;$cursor=$id;$time=$target['updated_at'];
                $reason=$r['reason']??null;$blocked=(int)($reason!==null);
            }
        } elseif ($source['handler']==='followup') {
            if ($domainLease!=='followup_owned') {
                achbotStorageWrite($db,"UPDATE storage_maintenance SET next_due=?,last_served_at=UTC_TIMESTAMP(6),
                    last_reason=? WHERE id=?",'isi',[time()+1,'followup_busy',(int)$row['id']]);
                return ['status'=>'deferred'];
            }
            $r=($source['operational']??false)?achbotOperationalRetentionFactLocked($db,$target,(int)$row['cutoff'],$preview):
                achbotFollowupRetentionFactLocked($db,$target,(int)$row['cutoff'],$preview);
            $eligible=(int)$r['eligible'];$excluded=1-$eligible;$bytes=$r['payload_bytes'];
            $reason=$r['reason'];$blocked=(int)($reason!==null);$cursor=$id;
        } elseif ($source['handler']==='service_delivery') {
            if ($domainLease!=='delivery_owned') {
                achbotStorageWrite($db,"UPDATE storage_maintenance SET next_due=?,last_served_at=UTC_TIMESTAMP(6),
                    last_reason=? WHERE id=?",'isi',[time()+1,'delivery_busy',(int)$row['id']]);
                return ['status'=>'deferred'];
            }
            $r=achbotDeliveryRetentionFactLocked($db,$target,(int)$row['cutoff'],$preview);
            $eligible=(int)$r['eligible'];$excluded=1-$eligible;$bytes=$r['payload_bytes'];
            $reason=$r['reason'];$blocked=(int)($reason!==null);$cursor=$id;
        } elseif ($source['handler']==='plan_preparation') {
            if ($domainLease==='plan_busy') {
                achbotStorageWrite($db,"UPDATE storage_maintenance SET next_due=?,last_served_at=UTC_TIMESTAMP(6),
                    last_reason=? WHERE id=?",'isi',[time()+1,'plan_busy',(int)$row['id']]);
                return ['status'=>'deferred'];
            }
            $r=achbotPlanRetentionFactLocked($db,$target,(int)$row['cutoff'],$preview);
            $eligible=(int)$r['eligible'];$excluded=1-$eligible;$bytes=$r['payload_bytes'];
            $reason=$r['reason'];$blocked=(int)($reason!==null);$cursor=$id;
        } elseif (in_array($source['handler'],['action_history','broadcast_draft','import_preview'],true)) {
            $r=match($source['handler']) {
                'broadcast_draft'=>achbotBroadcastDraftRetentionFactLocked($db,$id,(int)$row['cutoff'],$preview),
                'import_preview'=>achbotImportRetentionFactLocked($db,$target,(int)$row['cutoff'],$preview),
                'action_history'=>achbotActionRetentionFactLocked($db,$target,(int)$row['cutoff'],$preview)
            };
            $eligible=(int)$r['eligible'];$excluded=1-$eligible;$bytes=$r['payload_bytes'];
            $reason=$r['reason'];$blocked=(int)($reason!==null);$cursor=$id;
        } elseif (in_array($source['handler'],['advertising','automation_members'],true)) {
            $after=(int)$row['entry_cursor'];
            $r=$source['handler']==='automation_members'?
                achbotAutomationRetentionPageLocked($db,$id,(int)$row['cutoff'],$after,$batch,$preview,$source['schedule']??false):
                ($preview?achbotAdRetentionPreviewPage($db,$id,(int)$row['cutoff'],$after,$batch):
                achbotAdRetentionSliceLocked($db,$id,(int)$row['cutoff'],$after,$batch));
            $eligible=(int)$r[$preview?'eligible':'removed'];$excluded=$r['scanned']-$eligible;
            $reason=$r['reason'];$blocked=$r['blocked'];
            if ($r['done']) $cursor=$id;
            else {
                if ($r['cursor']<=$after) throw new RuntimeException('storage_cursor_stalled');
                $current=$id;$entry=$r['cursor'];
            }
        } else throw new RuntimeException('storage_handler_missing');
        if ($blocked<0 || $blocked>$excluded) throw new LogicException('storage_disposition_counts');
        $stats=$preview?'preview_eligible=preview_eligible+?,preview_excluded=preview_excluded+?,
            preview_blocked=preview_blocked+?,preview_payload_bytes=preview_payload_bytes+?':
            'processed_count=processed_count+?,excluded_count=excluded_count+?,
            blocked_targets=blocked_targets+?,payload_bytes=payload_bytes+?';
        achbotStorageWrite($db,"UPDATE storage_maintenance SET $stats,cursor_id=?,cursor_time=?,
            target_id=?,entry_cursor=?,next_due=0,last_served_at=UTC_TIMESTAMP(6),last_reason=COALESCE(?,last_reason) WHERE id=?",
            'iiiiisiisi',[$eligible,$excluded,$blocked,$bytes,$cursor,$time,$current,$entry,$reason,(int)$row['id']]);
        return ['status'=>'progress','eligible'=>$eligible,'excluded'=>$excluded,'blocked'=>$blocked,'payload_bytes'=>$bytes];
    });
}

function achbotStorageRecordFailure(mysqli $db,array $pick,Throwable $error): array {
    $errno=$error instanceof AchbotProviderStorageException?$error->sqlErrno:
        ($error instanceof mysqli_sql_exception || $error->getMessage()==='broadcast_database_failed'?
            (int)$error->getCode():0);
    $transient=in_array($errno,[1205,1213,3572],true) ||
        $error->getMessage()==='storage_role_unconfirmed';
    $reason=$transient?'transaction_retry':(in_array($error->getMessage(),
        ['storage_source_plan_invalid','storage_source_plan_cursor','storage_source_plan_changed'],true)?
        'source_plan_invalid':'worker_failed');
    error_log('achbot_storage_slice_failed request_id='.(int)$pick['id'].' class='.get_class($error).' code='.$errno.' reason='.$reason);
    return achbotStorageAtomic($db,static function() use($db,$pick,$transient,$reason): array {
        $row=achbotStorageRequest($db,$pick['token'],true);
        if (!$row || !in_array($row['state'],['previewing','queued'],true)) return ['status'=>'idle'];
        $state=$transient?$row['state']:($row['state']==='previewing'?'paused_preview':'paused_cleanup');
        achbotStorageWrite($db,"UPDATE storage_maintenance SET state=?,control_version=control_version+?,
            error_count=error_count+1,last_reason=?,next_due=?,last_served_at=UTC_TIMESTAMP(6) WHERE id=?",
            'sisii',[$state,(int)!$transient,$reason,
            $transient?time()+1:0,(int)$row['id']]);
        if (!$transient && $row['category']==='broadcast_history') achbotStorageHistoryStopLocked($db,(int)$row['id']);
        return ['status'=>$transient?'deferred':$state];
    });
}

/** One coordinator slice. Different requests rotate by last served time;
 * a held payment lease does not spin or block other queued categories.
 * Process death releases both leases and rolls back the uncommitted chunk. */
function achbotStorageSlice(mysqli $db,int $primary,int $batch=1000): array {
    if ($primary<=0 || $batch<=0) throw new InvalidArgumentException('storage_slice_input');
    return achbotStorageLease($db,static function() use($db,$primary,$batch): array {
        $pick=achbotProviderRow($db,"SELECT * FROM storage_maintenance WHERE state IN ('previewing','queued')
            AND next_due<=? ORDER BY last_served_at,id LIMIT 1",'i',[time()]);
        if (!$pick) return ['status'=>'idle'];
        $target=null;$lease='none';$followupLock=null;$domainLocks=[];
        try {
            $source=achbotStorageSource($pick);
            if ($source['handler']!=='draft' || $pick['state']!=='previewing')
                $target=achbotStorageTarget($db,$pick);
            if ($target && $source['handler']==='draft' && $pick['state']==='queued')
                $lease=achbotOriginalDispatchLeaseBegin($db,(int)$target['id']);
            if ($target && $source['handler']==='followup') {
                $name=achbotFollowupLeaseName($db,$target);
                $held=achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS acquired','s',[$name]);
                if ($held['acquired']===null) throw new RuntimeException('followup_retention_lease_unknown');
                if ((int)$held['acquired']===1) {$followupLock=$name;$lease='followup_owned';}
            }
            if ($target && $source['handler']==='service_delivery') {
                $domainLocks=achbotRetentionAcquireLeases($db,achbotDeliveryRetentionLeaseNames($db,$target));
                if ($domainLocks) $lease='delivery_owned';
            }
            if ($target && $source['handler']==='plan_preparation') {
                $name=achbotPlanRetentionLeaseName($db,$target);
                if ($name!==null) {
                    $domainLocks=achbotRetentionAcquireLeases($db,[$name]);
                    if (!$domainLocks) $lease='plan_busy';
                }
            }
            return achbotStorageApply($db,$primary,$pick,$target,$batch,$lease);
        } catch (Throwable $error) {
            return achbotStorageRecordFailure($db,$pick,$error);
        } finally {
            if ($domainLocks) achbotRetentionReleaseLeases($db,$domainLocks);
            if ($target && $lease==='owned') achbotOriginalDispatchLeaseEnd($db,(int)$target['id'],$lease);
            if ($followupLock!==null) {
                $r=achbotProviderRow($db,'SELECT RELEASE_LOCK(?) AS released','s',[$followupLock]);
                if ((int)($r['released']??0)!==1) throw new RuntimeException('followup_retention_lease_release');
            }
        }
    },['status'=>'busy']);
}
