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

    // The retained summary is an immutable cohort total, not proof of
    // identity. Reconcile live counts on every turn, including resumes.
    try {
        $summary=$job['history_summary']===null?achbotBroadcastOutcomeCounts($db,$id):
            achbotBroadcastReadHistorySummary($job['history_summary']);
        $counts=achbotAdEntryCounts($db,$id);
    } catch (RuntimeException|JsonException $e) {
        if ($e instanceof JsonException || in_array($e->getMessage(),['broadcast_history_summary_invalid',
            'broadcast_history_fidelity_invalid','broadcast_history_total_invalid','broadcast_outcome_invalid',
            'ad_entry_counts_invalid'],true)) return ['reason'=>'inconsistent_outcome'];
        throw $e;
    }
    if ($summary['total']===null || $summary['counts']['sending']!==0 ||
        $summary['counts']['pending']!==0 || $summary['counts']['deferred']!==0 ||
        $counts['n']!==$summary['counts']['acknowledged'] ||
        (int)$job['ad_compacted_touched']>(int)$job['ad_compacted_ack'])
        return ['reason'=>'inconsistent_tracking'];
    $cohort=achbotAdRetentionCohort($db,$id,$summary,$job['history_summary']!==null);
    if ($cohort===null) return ['reason'=>'inconsistent_ack'];
    // Validate the entire available original before the first page. If an
    // earlier cleanup removed ACKs, reconcile the finite missing-identity
    // allowance on resumes too; one removed row cannot explain many absences.
    if (($verify || $cohort['removed_ack']>0 || $cohort['removed_messages']>0) &&
        achbotAdRetentionIdentityConflict($db,$id,$cohort)) return ['reason'=>'inconsistent_ack'];
    return ['job'=>$job,'summary'=>$summary,'cohort'=>$cohort];
}

/** A previous authorized Smart/Deep transition can remove exact ACK
 * rows. Its durable committed deletion counters explain absence, never
 * override a surviving contradictory recipient or message. */
function achbotAdRetentionCohort(mysqli $db,int $id,array $summary,bool $sealed): ?array {
    $removed=achbotProviderRow($db,'SELECT COALESCE(SUM(removed_recipients),0) AS r,
        COALESCE(SUM(removed_messages),0) AS m FROM broadcast_history_cleanup WHERE broadcast_id=?','i',[$id]);
    $live=achbotProviderRow($db,'SELECT COUNT(*) AS n,COALESCE(SUM(delivery_state=\'acknowledged\'),0) AS ack
        FROM broadcast_recipients WHERE broadcast_id=?','i',[$id]);
    $messages=achbotProviderRow($db,'SELECT COUNT(*) AS n,COALESCE(SUM(message_id>0),0) AS ack
        FROM bc_messages WHERE broadcast_id=?','i',[$id]);
    $r=(int)$removed['r'];$m=(int)$removed['m'];$ack=$summary['counts']['acknowledged'];
    if ((!$sealed && ($r || $m)) || (int)$live['n']+$r!==$summary['total'] ||
        (int)$live['ack']>$ack || (int)$live['ack']+$r<$ack ||
        (int)$messages['n']!==(int)$messages['ack'] || (int)$messages['ack']+$m!==$ack)
        return null;
    return ['removed_ack'=>$ack-(int)$live['ack'],'removed_messages'=>$m];
}
function achbotAdRetentionIdentitySql(array $cohort): string {
    // Both original unique recipient identities must agree when present.
    // The exact message identity is the original acknowledged Telegram user.
    return "(r.user_row_id IS NULL OR (r.userid=e.userid AND r.delivery_state='acknowledged'))
        AND (u.user_row_id IS NULL OR (u.user_row_id=e.user_row_id AND u.delivery_state='acknowledged'))
        AND (r.user_row_id IS NOT NULL OR ".($cohort['removed_ack']>0?'TRUE':'FALSE').")
        AND (COALESCE(m.message_id>0,FALSE) OR (m.id IS NULL AND ".($cohort['removed_messages']>0?'TRUE':'FALSE')."))";
}
function achbotAdRetentionIdentityJoins(): string {
    return " LEFT JOIN broadcast_recipients r ON r.broadcast_id=e.broadcast_id AND r.user_row_id=e.user_row_id
        LEFT JOIN broadcast_recipients u ON u.broadcast_id=e.broadcast_id AND u.userid=e.userid
        LEFT JOIN bc_messages m ON m.broadcast_id=e.broadcast_id AND m.userid=e.userid ";
}
function achbotAdRetentionIdentityConflict(mysqli $db,int $id,array $cohort): bool {
    $proof=achbotProviderRow($db,'SELECT
        COALESCE(SUM(NOT ('.achbotAdRetentionIdentitySql($cohort).')),0) AS conflicts,
        COALESCE(SUM(r.user_row_id IS NULL),0) AS missing_recipients,
        COALESCE(SUM(m.id IS NULL),0) AS missing_messages,
        COUNT(*) AS entries,COUNT(DISTINCT e.userid) AS users
        FROM broadcast_ad_entries e'.achbotAdRetentionIdentityJoins().'
        WHERE e.broadcast_id=?','i',[$id]);
    // Committed removal counters explain only that many absent originals,
    // and each surviving tracking row must correspond to a distinct ACK.
    return (int)$proof['conflicts']!==0 ||
        (int)$proof['missing_recipients']>$cohort['removed_ack'] ||
        (int)$proof['missing_messages']>$cohort['removed_messages'] ||
        (int)$proof['entries']!==(int)$proof['users'];
}
function achbotAdRetentionBlockedPage(mysqli $db,int $id,int $after,array $result,string $reason): array {
    $n=(int)achbotProviderRow($db,'SELECT COUNT(*) AS n FROM broadcast_ad_entries
        WHERE broadcast_id=? AND user_row_id>?','ii',[$id,$after])['n'];
    return array_replace($result,['reason'=>$reason,'scanned'=>$n,'blocked'=>$n,'done'=>true]);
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
    $result=['reason'=>null,'cursor'=>$after,'scanned'=>0,'blocked'=>0,'eligible'=>0,'done'=>true];
    $state=achbotAdRetentionJob($db,$id,false,$after===0);
    if (isset($state['reason'])) {
        return achbotAdRetentionBlockedPage($db,$id,$after,$result,$state['reason']);
    }
    $q=achbotAdRetentionPage($db,$id,$cutoff,$after,$batch,false,$state['cohort']);
    try {
        foreach ($q as $entry) {
            ++$result['scanned'];$result['cursor']=(int)$entry['user_row_id'];
            if (!(int)$entry['identity_ok']) {$result['blocked']++;$result['reason']='inconsistent_ack';}
            else $result['eligible']+=(int)$entry['eligible'];
        }
    } finally {$q->free();}
    $result['done']=$result['scanned']<$batch;
    return $result;
}

function achbotAdRetentionPage(mysqli $db,int $id,int $cutoff,int $after,int $batch,bool $locked,array $cohort): mysqli_result {
    return achbotBroadcastQuery($db,'SELECT e.user_row_id,e.last_touch_at IS NOT NULL AS touched,('.
        achbotAdRetentionEligibleSql().') AS eligible,('.achbotAdRetentionIdentitySql($cohort).') AS identity_ok
        FROM broadcast_ad_entries e JOIN send_list s ON s.id=e.broadcast_id '.achbotAdRetentionIdentityJoins().' WHERE e.broadcast_id=? AND e.user_row_id>? ORDER BY e.user_row_id LIMIT ?'.($locked?' FOR UPDATE':''),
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
    $result=['reason'=>null,'cursor'=>$after,'scanned'=>0,'blocked'=>0,'removed'=>0,'touched'=>0,'done'=>true];
    $state=achbotAdRetentionJob($db,$id,true,$after===0);
    if (isset($state['reason'])) {
        return achbotAdRetentionBlockedPage($db,$id,$after,$result,$state['reason']);
    }
    $job=$state['job'];$summary=$state['summary'];
    $q=achbotAdRetentionPage($db,$id,$cutoff,$after,$batch,true,$state['cohort']);
    $ids=[];
    try {
        foreach ($q as $entry) {
            ++$result['scanned'];$result['cursor']=(int)$entry['user_row_id'];
            if (!(int)$entry['identity_ok']) {$result['blocked']++;$result['reason']='inconsistent_ack';continue;}
            if ((int)$entry['eligible']===1) {
                $ids[]=$result['cursor'];$result['touched']+=(int)$entry['touched'];
            }
        }
    } finally {$q->free();}
    $result['done']=$result['scanned']<$batch;
    if (!$ids) return $result;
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
