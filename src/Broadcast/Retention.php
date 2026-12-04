<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Storage.php';

/** The original ACK and touch windows are authoritative. A contradictory
 * historical window or any original conversion relation is not disposable.
 * Both windows (if a touch exists) must end before the caller's retention
 * cutoff. Aliases are owned by the two queries below, not operator input. */
function achbotAdRetentionEligibleSql(): string {
    return "e.track_until<=? AND (e.touch_until IS NULL OR e.touch_until<=?)
        AND e.track_until-e.ack_at=s.tracking_seconds
        AND (e.last_touch_at IS NULL OR e.touch_until-e.last_touch_at=s.attribution_seconds)
        AND NOT EXISTS (SELECT 1 FROM broadcast_ad_attributions a
            WHERE a.broadcast_id=e.broadcast_id AND a.user_row_id=e.user_row_id)";
}

/** Check the original dispatch, not the age of a job. ACK resolution
 * serializes on send_list before its recipient and tracking entry. Even a
 * cancelled dispatch can still have an outstanding send. Never freeze
 * counts while it could legitimately record a new ACK. */
function achbotAdRetentionJob(mysqli $db,int $id,bool $locked,bool $verify=true): array {
    $lock=$locked?' FOR UPDATE':'';
    $job=achbotProviderRow($db,'SELECT id,state,type,delivery_purpose,audience_frozen_at,
        tracking_seconds,attribution_seconds,button_definition,history_summary,ad_compacted_ack,ad_compacted_touched
        FROM send_list WHERE id=?'.$lock,'i',[$id]);
    if (!$job || !in_array((int)$job['state'],[3,4],true) || $job['audience_frozen_at']===null)
        return ['reason'=>'not_terminal_tracked'];
    try {$windows=achbotAdDispatchWindows($job);}
    catch (DomainException|JsonException $e) {return ['reason'=>'inconsistent_tracking_policy'];}
    if ($windows===null) return ['reason'=>'not_terminal_tracked'];
    $states=(int)$job['state']===3?['sending','pending','deferred']:['sending'];
    foreach ($states as $deliveryState)
        if (achbotProviderRow($db,"SELECT user_row_id FROM broadcast_recipients FORCE INDEX(idx_broadcast_delivery_state)
            WHERE delivery_state=? AND broadcast_id=? LIMIT 1".$lock,
            'si',[$deliveryState,$id])) return ['reason'=>'unresolved_dispatch'];

    // A page containing only protected rows need not re-count the entire
    // cohort. The first actual removal always validates the complete
    // original evidence before sealing it, even after a long retained prefix.
    if (!$verify && (int)$job['ad_compacted_ack']===0)
        return ['job'=>$job,'summary'=>null];

    // A previously compacted cohort is immutable. Read and validate its
    // sealed outcome once, rather than rescan the entire cohort each batch.
    if ($job['history_summary']===null) $summary=achbotBroadcastOutcomeCounts($db,$id);
    else {
        // This parser is pure: malformed retained evidence is a blocked
        // target, not permission to delete or a reason to starve other jobs.
        try {$summary=achbotBroadcastReadHistorySummary($job['history_summary']);}
        catch (RuntimeException|JsonException $e) {return ['reason'=>'inconsistent_outcome'];}
    }
    if ($summary['total']===null || $summary['counts']['sending']!==0 ||
        $summary['counts']['pending']!==0 || $summary['counts']['deferred']!==0 ||
        (int)$job['ad_compacted_ack']>$summary['counts']['acknowledged'])
        return ['reason'=>'inconsistent_outcome'];
    if ((int)$job['ad_compacted_ack']===0) {
        if (achbotAdEntryCounts($db,$id)['n']!==$summary['counts']['acknowledged'])
            return ['reason'=>'inconsistent_tracking'];
        if ($job['history_summary']===null) {
            $messages=achbotProviderRow($db,'SELECT COUNT(*) AS n FROM bc_messages WHERE broadcast_id=? AND message_id>0','i',[$id]);
            if ((int)$messages['n']!==$summary['counts']['acknowledged'])
                return ['reason'=>'inconsistent_ack'];
        }
    }
    return ['job'=>$job,'summary'=>$summary];
}

/** Read-only per-dispatch inventory. This is an estimate until a bounded
 * slice rechecks the current predicates under the domain locks. */
function achbotAdRetentionPreview(mysqli $db,int $id,int $cutoff): array {
    if ($id<=0 || $cutoff<=0) throw new InvalidArgumentException('ad_retention_preview_input');
    $state=achbotAdRetentionJob($db,$id,false);
    if (isset($state['reason'])) return ['reason'=>$state['reason'],'eligible'=>0,'touched'=>0];
    $row=achbotProviderRow($db,'SELECT COUNT(*) AS n,COALESCE(SUM(e.last_touch_at IS NOT NULL),0) AS touched
        FROM broadcast_ad_entries e JOIN send_list s ON s.id=e.broadcast_id WHERE e.broadcast_id=? AND '.
        achbotAdRetentionEligibleSql(),'iii',[$id,$cutoff,$cutoff]);
    return ['reason'=>null,'eligible'=>(int)$row['n'],'touched'=>(int)$row['touched']];
}

/** Bounded preview reads exactly the same entry eligibility as cleanup.
 * Preview is a read-only estimate over a pinned scope, not a reservation.
 * First page validates the original dispatch; later mutation always rechecks
 * the domain contract and every entry in its own transaction. */
function achbotAdRetentionPreviewPage(mysqli $db,int $id,int $cutoff,int $after,int $batch): array {
    if ($id<=0 || $cutoff<=0 || $after<0 || $batch<=0)
        throw new InvalidArgumentException('ad_retention_preview_input');
    $result=['reason'=>null,'cursor'=>$after,'scanned'=>0,'eligible'=>0,'done'=>true];
    $state=achbotAdRetentionJob($db,$id,false,$after===0);
    if (isset($state['reason'])) {
        $result['reason']=$state['reason'];return $result;
    }
    $q=achbotAdRetentionPage($db,$id,$cutoff,$after,$batch,false);
    try {
        foreach ($q as $entry) {
            ++$result['scanned'];$result['cursor']=(int)$entry['user_row_id'];
            $result['eligible']+=(int)$entry['eligible'];
        }
    } finally {$q->free();}
    $result['done']=$result['scanned']<$batch;
    return $result;
}

function achbotAdRetentionPage(mysqli $db,int $id,int $cutoff,int $after,int $batch,bool $locked): mysqli_result {
    return achbotBroadcastQuery($db,'SELECT e.user_row_id,e.last_touch_at IS NOT NULL AS touched,('.
        achbotAdRetentionEligibleSql().') AS eligible
        FROM broadcast_ad_entries e JOIN send_list s ON s.id=e.broadcast_id
        WHERE e.broadcast_id=? AND e.user_row_id>? ORDER BY e.user_row_id LIMIT ?'.($locked?' FOR UPDATE':''),
        [$cutoff,$cutoff,$id,$after,$batch]);
}

/** Domain-owned atomic compaction, invoked only by an authorized maintenance
 * request in its fresh transaction. The caller commits/rolls back the
 * durable request cursor and counters with these writes. No external I/O.
 *
 * Process at most one keyset page (including excluded rows), so a large
 * retained prefix cannot monopolize a maintenance turn. Rechecking the
 * terminal dispatch and locking candidate entry rows serializes against
 * ACK, touch and first admission; the original attribution FK is the
 * final safeguard against deleting a related entry. An interruption or
 * FK/write error must roll back both removal and summary.
 */
function achbotAdRetentionSliceLocked(mysqli $db,int $id,int $cutoff,int $after,int $batch): array {
    if ($id<=0 || $cutoff<=0 || $after<0 || $batch<=0 ||
        (int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1)
        throw new InvalidArgumentException('ad_retention_slice_input');
    $result=['reason'=>null,'cursor'=>$after,'scanned'=>0,'removed'=>0,'touched'=>0,'done'=>true];
    $state=achbotAdRetentionJob($db,$id,true,$after===0);
    if (isset($state['reason'])) {
        $result['reason']=$state['reason'];return $result;
    }
    $job=$state['job'];$summary=$state['summary'];
    $q=achbotAdRetentionPage($db,$id,$cutoff,$after,$batch,true);
    $ids=[];
    try {
        foreach ($q as $entry) {
            ++$result['scanned'];$result['cursor']=(int)$entry['user_row_id'];
            if ((int)$entry['eligible']===1) {
                $ids[]=$result['cursor'];$result['touched']+=(int)$entry['touched'];
            }
        }
    } finally {$q->free();}
    $result['done']=$result['scanned']<$batch;
    if (!$ids) return $result;
    if ($summary===null) {
        $state=achbotAdRetentionJob($db,$id,true);
        if (isset($state['reason'])) {
            $result['reason']=$state['reason'];$result['touched']=0;$result['done']=true;return $result;
        }
        $summary=$state['summary'];
    }
    $result['removed']=count($ids);
    if ($result['removed']>$summary['counts']['acknowledged']-(int)$job['ad_compacted_ack'])
        throw new RuntimeException('ad_retention_count_drift');
    achbotBroadcastQuery($db,'DELETE FROM broadcast_ad_entries WHERE broadcast_id=? AND user_row_id IN ('.
        implode(',',array_fill(0,count($ids),'?')).')',[$id,...$ids]);
    if ($db->affected_rows!==$result['removed'] || $db->warning_count!==0)
        throw new RuntimeException('ad_retention_delete_drift');
    achbotBroadcastQuery($db,'UPDATE send_list SET history_summary=COALESCE(history_summary,?),
        ad_compacted_ack=ad_compacted_ack+?,ad_compacted_touched=ad_compacted_touched+? WHERE id=?',
        [achbotBroadcastSnapshotJson($summary),$result['removed'],$result['touched'],$id]);
    if ($db->affected_rows!==1 || $db->warning_count!==0)
        throw new RuntimeException('ad_retention_checkpoint');
    return $result;
}
