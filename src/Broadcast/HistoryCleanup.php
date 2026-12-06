<?php
declare(strict_types=1);
/** Explicit, local retention of terminal broadcasts. No Telegram effects. */
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Storage.php';
require_once __DIR__.'/Retention.php';
require_once __DIR__.'/../Admin/Access.php';

function achbotBroadcastCleanupScope(string $scope): ?array {
    if (preg_match('/^j([1-9][0-9]*)$/D',$scope,$m)) {
        $id=filter_var($m[1],FILTER_VALIDATE_INT,['options'=>['min_range'=>1,'max_range'=>2147483647]]);
        return $id===false?null:['id'=>$id];
    }
    if (preg_match('/^d([0-9]{8})$/D',$scope,$m)) {
        $date=DateTimeImmutable::createFromFormat('!Ymd',$m[1],new DateTimeZone('Asia/Tehran'));
        if ($date && $date->format('Ymd')===$m[1] && $date->getTimestamp()>0)
            return ['before'=>$date->getTimestamp()];
    }
    return null;
}

/** Keep unresolved recipient identity/evidence even in Deep mode. Automation episode checkpoints and original ad attribution evidence have
 * independent durable owners; neither table is deleted by history cleanup. */
function achbotBroadcastCleanupRecipientPredicate(): string {
    return "delivery_state NOT IN ('sending','unknown')";
}
function achbotBroadcastCleanupMessagePredicate(): string {
    return "pinned=0 AND pin_uncertain=0 AND NOT EXISTS (SELECT 1 FROM broadcast_recipients r WHERE r.broadcast_id=bc_messages.broadcast_id
        AND r.userid=bc_messages.userid AND r.delivery_state IN ('sending','unknown'))";
}

/** Caller serializes terminal job changes with the existing send_list row.
 * Read-only previews are estimates; confirmation recomputes under locks. */
function achbotBroadcastCleanupPlan(mysqli $db,int $actor,int $mode,string $scope,bool $locked=false): array {
    $filter=achbotBroadcastCleanupScope($scope);
    if ($actor<=0 || !in_array($mode,[1,2],true) || $filter===null)
        throw new InvalidArgumentException('broadcast_cleanup_scope');
    $where=isset($filter['id'])?'id=?':'created_at<FROM_UNIXTIME(?)';
    $q=achbotBroadcastQuery($db,"SELECT id,state,type,title,history_summary,updated_at,delivery_purpose,tracking_seconds,attribution_seconds,button_definition,automation_id FROM send_list WHERE state IN (3,4)
        AND NOT ".achbotBroadcastDiscardedDraftSql()." AND $where ORDER BY id".($locked?' FOR UPDATE':''),array_values($filter));
    $jobs=$q->fetch_all(MYSQLI_ASSOC);$q->free();
    $plan=[];$blocked=0;$empty=0;$recipients=0;$messages=0;$tracked=0;$automated=0;$pinned=0;$uncertain=0;
    foreach ($jobs as $job) {
        $id=(int)$job['id'];
        $lock=$locked?' FOR UPDATE':'';
        if (achbotProviderRow($db,"SELECT id FROM broadcast_history_cleanup WHERE broadcast_id=? AND state='queued' LIMIT 1".$lock,'i',[$id]) ||
            achbotProviderRow($db,'SELECT id FROM bc_jobs WHERE broadcast_id=? AND state IN (1,2) LIMIT 1'.$lock,'i',[$id]) ||
            achbotProviderRow($db,"SELECT user_row_id FROM broadcast_recipients WHERE broadcast_id=? AND
                (delivery_state='sending' OR (?=3 AND delivery_state IN ('pending','deferred'))) LIMIT 1".$lock,'ii',[$id,(int)$job['state']])) {
            $blocked++;continue;
        }
        $report=achbotBroadcastOutcomeCounts($db,$id);
        $m=achbotProviderRow($db,'SELECT COUNT(*) AS n,COALESCE(SUM(message_id>0),0) AS ack,
            COALESCE(SUM(pinned<>0),0) AS pinned,COALESCE(SUM(pinned=0 AND pin_uncertain<>0),0) AS uncertain FROM bc_messages WHERE broadcast_id=?','i',[$id]);
        // Preserve inconsistent original evidence, rather than freeze
        // contradictory counts. A prior summary already owns old ACKs.
        if ($job['history_summary']===null && $report['total']!==null &&
            $report['counts']['acknowledged']!==(int)$m['ack']) {$blocked++;continue;}
        $ad=achbotAdEntryCounts($db,$id);
        $expected=achbotAdDispatchWindows($job)!==null?$report['counts']['acknowledged']:0;
        if ($ad['n']!==$expected) {$blocked++;continue;}
        if ($expected>0) {
            $cohort=achbotAdRetentionCohort($db,$id,$report,$job['history_summary']!==null);
            if ($cohort===null || achbotAdRetentionIdentityConflict($db,$id,$cohort)) {$blocked++;continue;}
        }
        $entries=$ad['live'];
        $r=(int)achbotProviderRow($db,'SELECT COUNT(*) AS n FROM broadcast_recipients WHERE broadcast_id=? AND '.
            achbotBroadcastCleanupRecipientPredicate(),'i',[$id])['n'];
        $d=$mode===2?(int)achbotProviderRow($db,'SELECT COUNT(*) AS n FROM bc_messages WHERE broadcast_id=? AND '.
            achbotBroadcastCleanupMessagePredicate(),'i',[$id])['n']:0;
        if ($mode===2) {$pinned+=(int)$m['pinned'];$uncertain+=(int)$m['uncertain'];}
        if (!$r && !$d) {$empty++;continue;}
        $last=achbotProviderRow($db,'SELECT MAX(id) AS last_id FROM broadcast_history_cleanup WHERE broadcast_id=?','i',[$id]);
        $action=achbotProviderRow($db,'SELECT MAX(id) AS last_id FROM bc_jobs WHERE broadcast_id=?','i',[$id]);
        $plan[]=['id'=>$id,'title'=>$job['title'],'state'=>(int)$job['state'],'updated_at'=>$job['updated_at'],'last_action'=>$action['last_id'],
            'last_cleanup'=>$last['last_id'],'tracked_entries'=>$entries,'automation_id'=>$job['automation_id'],'recipients'=>$r,'messages'=>$d,'retained_pinned'=>(int)$m['pinned'],'retained_uncertain'=>(int)$m['uncertain'],'report'=>$report];
        $recipients+=$r;$messages+=$d;$tracked+=$entries;$automated+=(int)($job['automation_id']!==null);
    }
    $token=substr(hash('sha256',achbotBroadcastSnapshotJson(['eligibility_version'=>2,'actor'=>$actor,'mode'=>$mode,'scope'=>$scope,'jobs'=>$plan])),0,24);
    return ['token'=>$token,'jobs'=>$plan,'blocked'=>$blocked,'empty'=>$empty,'recipients'=>$recipients,'messages'=>$messages,'tracked_entries'=>$tracked,'automated'=>$automated,'retained_pinned'=>$pinned,'retained_uncertain'=>$uncertain];
}
function achbotBroadcastCleanupEstimate(mysqli $db,array $plan): ?int {
    $bytes=0;
    foreach (['broadcast_recipients'=>'recipients','bc_messages'=>'messages'] as $table=>$key) {
        if (!$plan[$key]) continue;
        $r=achbotProviderRow($db,'SELECT TABLE_ROWS AS n,DATA_LENGTH+INDEX_LENGTH AS bytes FROM information_schema.TABLES
            WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=?','s',[$table]);
        if (!$r || (int)$r['n']<=0 || (int)$r['bytes']<=0) return null;
        $bytes+=(int)round($plan[$key]*(float)$r['bytes']/(int)$r['n']);
    }
    return $bytes;
}
function achbotBroadcastCleanupPreview(mysqli $db,int $actor,int $primary,int $mode,string $scope): ?array {
    if (!achbotAdminCanFor($db,$actor,$primary,achbotAdminBroadcastCleanupCapability($scope))) return null;
    try {
        $p=achbotBroadcastCleanupPlan($db,$actor,$mode,$scope);
        $p['estimated_bytes']=achbotBroadcastCleanupEstimate($db,$p);
        return $p;
    } catch (Throwable $e) {
        error_log('achbot_cleanup_preview_failed actor='.$actor.' class='.get_class($e));return null;
    }
}

/** Shared journal admission, under the already locked broadcast parent.
 * A storage request is the existing coordinator's durable automatic owner. */
function achbotBroadcastCleanupQueueLocked(mysqli $db,int $actor,int $mode,array $item,?int $storageRequest=null): void {
    $id=$item['id'];
    achbotBroadcastQuery($db,'UPDATE send_list SET history_summary=? WHERE id=? AND history_summary IS NULL',
        [achbotBroadcastSnapshotJson($item['report']),$id]);
    if ($db->warning_count!==0) throw new RuntimeException('broadcast_cleanup_summary_warning');
    achbotBroadcastQuery($db,'INSERT INTO broadcast_history_cleanup(broadcast_id,mode,eligibility_version,actor,storage_request_id,planned_recipients,planned_messages,requested_at)
        VALUES (?,?,2,?,?,?,?,UTC_TIMESTAMP(6))',[$id,$mode,$actor,$storageRequest,$item['recipients'],$item['messages']]);
    if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_cleanup_queue');
}

/** Capture the exact approved summary and queue admission together. No
 * recipient or message is deleted in the webhook/approval transaction. */
function achbotBroadcastCleanupConfirm(mysqli $db,int $actor,int $primary,int $mode,string $scope,string $token): array {
    $begun=false;
    try {
        if (!preg_match('/^[a-f0-9]{24}$/D',$token) ||
            (int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
            !$db->begin_transaction()) return ['status'=>'denied'];
        $begun=true;
        if (!achbotAdminCanLocked($db,$actor,$primary,achbotAdminBroadcastCleanupCapability($scope))) throw new DomainException('broadcast_cleanup_denied');
        $p=achbotBroadcastCleanupPlan($db,$actor,$mode,$scope,true);
        if (!$p['jobs'] || !hash_equals($p['token'],$token)) {
            $db->rollback();return ['status'=>'stale'];
        }
        foreach ($p['jobs'] as $item) achbotBroadcastCleanupQueueLocked($db,$actor,$mode,$item);
        if (!$db->commit()) throw new RuntimeException('broadcast_cleanup_commit');
        return ['status'=>'queued','jobs'=>count($p['jobs'])];
    } catch (Throwable $e) {
        if ($begun) try {$db->rollback();} catch (Throwable $ignored) {}
        if (!($e instanceof DomainException)) error_log('achbot_cleanup_confirm_failed actor='.$actor.' class='.get_class($e));
        return ['status'=>'denied'];
    }
}

/** Same bounded deletion and journal checkpoint for manual and automatic.
 * Caller owns transaction, current authority, parent and request locks. */
function achbotBroadcastCleanupApplyLocked(mysqli $db,array $job,array $row,int $batch): array {
    $id=(int)$row['broadcast_id'];$request=(string)$row['id'];
    if (!in_array((int)$job['state'],[3,4],true) || $job['history_summary']===null ||
        ((int)$row['mode']===2 && (int)$row['eligibility_version']!==2))
        throw new RuntimeException('broadcast_cleanup_identity');
    $summary=achbotBroadcastReadHistorySummary($job['history_summary']);
    $expected=achbotAdDispatchWindows($job)!==null?$summary['counts']['acknowledged']:0;
    if (achbotAdEntryCounts($db,$id)['n']!==$expected)
        throw new RuntimeException('broadcast_cleanup_ad_evidence');
    if ($expected>0) {
        $cohort=achbotAdRetentionCohort($db,$id,$summary,true);
        if ($cohort===null || achbotAdRetentionIdentityConflict($db,$id,$cohort))
            throw new RuntimeException('broadcast_cleanup_ad_evidence');
    }

    if (achbotProviderRow($db,'SELECT id FROM bc_jobs WHERE broadcast_id=? AND state IN (1,2) LIMIT 1 FOR UPDATE','i',[$id]) ||
        achbotProviderRow($db,"SELECT user_row_id FROM broadcast_recipients WHERE broadcast_id=? AND delivery_state='sending' LIMIT 1 FOR UPDATE",'i',[$id]))
        throw new RuntimeException('broadcast_cleanup_active_dependency');
    $r=(int)$row['removed_recipients'];$m=(int)$row['removed_messages'];
    $remaining=(int)$row['planned_recipients']-$r;
    if ($remaining>0) {
        achbotBroadcastQuery($db,'DELETE FROM broadcast_recipients WHERE broadcast_id=? AND '.
            achbotBroadcastCleanupRecipientPredicate().' ORDER BY user_row_id LIMIT ?',[$id,min($batch,$remaining)]);
        $n=$db->affected_rows;
        if ($n<=0 || $db->warning_count!==0) throw new RuntimeException('broadcast_cleanup_recipient_drift');
        $r+=$n;
    } elseif ((int)$row['planned_messages']>$m) {
        achbotBroadcastQuery($db,'DELETE FROM bc_messages WHERE broadcast_id=? AND '.
            achbotBroadcastCleanupMessagePredicate().' ORDER BY userid LIMIT ?',[$id,min($batch,(int)$row['planned_messages']-$m)]);
        $n=$db->affected_rows;
        if ($n<=0 || $db->warning_count!==0) throw new RuntimeException('broadcast_cleanup_message_drift');
        $m+=$n;
    }
    $done=$r===(int)$row['planned_recipients'] && $m===(int)$row['planned_messages'];
    if ($m>0) achbotBroadcastQuery($db,'UPDATE send_list SET sample_userid=NULL,sample_message_id=NULL WHERE id=?',[$id]);
    achbotBroadcastQuery($db,"UPDATE broadcast_history_cleanup SET removed_recipients=?,removed_messages=?,state=?,
        finished_at=IF(?='done',UTC_TIMESTAMP(6),NULL) WHERE id=CAST(? AS UNSIGNED) AND state='queued'",
        [$r,$m,$done?'done':'queued',$done?'done':'queued',$request]);
    if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_cleanup_checkpoint');
    return ['done'=>$done,'removed'=>$r+$m-(int)$row['removed_recipients']-(int)$row['removed_messages']];
}

/** One bounded local transaction per existing Cron turn. The row and
 * removal counters commit atomically, so an interrupted process resumes
 * without loss of report or duplicated removal. No file rebuild/DDL. */
function achbotBroadcastCleanupSlice(mysqli $db,int $primary,int $batch=1000): bool {
    if ($primary<=0 || $batch<=0) throw new InvalidArgumentException('broadcast_cleanup_worker_input');
    $pick=achbotProviderRow($db,"SELECT id,broadcast_id,actor FROM broadcast_history_cleanup WHERE state='queued' AND storage_request_id IS NULL ORDER BY id LIMIT 1");
    if (!$pick) return false;
    $id=(int)$pick['broadcast_id'];$request=(string)$pick['id'];$begun=false;
    try {
        if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
            !$db->begin_transaction()) throw new RuntimeException('broadcast_cleanup_begin');
        $begun=true;
        $complete=false;$role=achbotAdminLevel((int)$pick['actor'],$db,$primary,true,false,$complete);
        if (!$complete) throw new RuntimeException('broadcast_cleanup_role_unconfirmed');
        $job=achbotProviderRow($db,'SELECT state,type,history_summary,delivery_purpose,tracking_seconds,attribution_seconds,button_definition FROM send_list WHERE id=? FOR UPDATE','i',[$id]);
        $row=achbotProviderRow($db,"SELECT * FROM broadcast_history_cleanup WHERE id=CAST(? AS UNSIGNED) AND state='queued' FOR UPDATE",'s',[$request]);
        if (!$row) {$db->rollback();return false;}
        if (!$job || !in_array((int)$job['state'],[3,4],true) || $job['history_summary']===null ||
            (int)$row['actor']!==(int)$pick['actor'] || (int)$row['broadcast_id']!==$id)
            throw new RuntimeException('broadcast_cleanup_identity');
        if (!achbotAdminLevelCan($role,'operations')) {
            achbotBroadcastQuery($db,"UPDATE broadcast_history_cleanup SET state='revoked',finished_at=UTC_TIMESTAMP(6)
                WHERE id=CAST(? AS UNSIGNED) AND state='queued'",[$request]);
            if ($db->affected_rows!==1 || !$db->commit()) throw new RuntimeException('broadcast_cleanup_revoke');
            return true;
        }
        // Never reinterpret a legacy Deep approval under the new eligibility
        // contract. Its committed prefix and counters remain authoritative.
        // Smart's recipient-only eligibility is unchanged.
        if ((int)$row['mode']===2 && (int)$row['eligibility_version']!==2) {
            achbotBroadcastQuery($db,"UPDATE broadcast_history_cleanup SET state='reconfirm',finished_at=UTC_TIMESTAMP(6)
                WHERE id=CAST(? AS UNSIGNED) AND state='queued'",[$request]);
            if ($db->affected_rows!==1 || !$db->commit()) throw new RuntimeException('broadcast_cleanup_reconfirm');
            return true;
        }
        achbotBroadcastCleanupApplyLocked($db,$job,$row,$batch);
        if (!$db->commit()) throw new RuntimeException('broadcast_cleanup_commit');
        return true;
    } catch (Throwable $e) {
        if ($begun) try {$db->rollback();} catch (Throwable $ignored) {}
        error_log('achbot_cleanup_slice_failed broadcast_id='.$id.' request_id='.$request.' class='.get_class($e));
        throw $e;
    }
}

function achbotBroadcastCleanupStatus(mysqli $db,int $id): ?array {
    return achbotProviderRow($db,'SELECT mode,eligibility_version,state,requested_at,finished_at,planned_recipients,planned_messages,
        removed_recipients,removed_messages FROM broadcast_history_cleanup WHERE broadcast_id=? ORDER BY id DESC LIMIT 1','i',[$id]);
}

/** Automatic policy measures proven terminal and last relevant action times,
 * not the manual date selector's creation time. Missing terminal timestamps
 * are not positive age evidence. Cleanup timestamps themselves do not reset
 * the retention horizon. Called with the broadcast parent locked. */
function achbotBroadcastHistoryOldLocked(mysqli $db,int $id,int $cutoff): bool {
    $job=achbotProviderRow($db,"SELECT id,history_observed_at FROM send_list WHERE id=? AND state IN (3,4)
        AND COALESCE(updated_at,history_observed_at)<=FROM_UNIXTIME(?)
        AND (history_observed_at IS NULL OR history_observed_at<=FROM_UNIXTIME(?))
        AND (state=3 OR history_observed_at IS NOT NULL)
        AND NOT ".achbotBroadcastDiscardedDraftSql()." FOR UPDATE",'iii',[$id,$cutoff,$cutoff]);
    if (!$job) return false;
    // Current locking reads, not an earlier repeatable-read snapshot.
    // Recipient evidence is UTC; action/message times use the DB clock.
    return !achbotProviderRow($db,"SELECT id FROM bc_jobs WHERE broadcast_id=? AND
        (state NOT IN (3,4) OR (updated_at IS NULL AND (? IS NULL OR created_at>?))
        OR updated_at>FROM_UNIXTIME(?) OR created_at>FROM_UNIXTIME(?)) LIMIT 1 FOR UPDATE",
        'issii',[$id,$job['history_observed_at'],$job['history_observed_at'],$cutoff,$cutoff])
        && !achbotProviderRow($db,"SELECT id FROM bc_messages WHERE broadcast_id=? AND
        (sent_at>FROM_UNIXTIME(?) OR pinned_at>FROM_UNIXTIME(?) OR deleted_at>FROM_UNIXTIME(?))
        LIMIT 1 FOR UPDATE",'iiii',[$id,$cutoff,$cutoff,$cutoff])
        && !achbotProviderRow($db,"SELECT user_row_id FROM broadcast_recipients WHERE broadcast_id=? AND
        (attempted_at>TIMESTAMPADD(SECOND,?,'1970-01-01 00:00:00')
        OR resolved_at>TIMESTAMPADD(SECOND,?,'1970-01-01 00:00:00'))
        LIMIT 1 FOR UPDATE",'iii',[$id,$cutoff,$cutoff]);
}

/** One storage-coordinator turn. Reuse the scoped manual plan, journal and
 * removal owner. Both child journal and parent progress share one commit.
 * The child's queued state serializes manual confirmation and message actions. */
function achbotBroadcastAutomaticHistoryLocked(mysqli $db,array $request,int $id,int $mode,int $batch): array {
    $parent=(int)$request['id'];$actor=(int)$request['actor'];
    $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? FOR UPDATE','i',[$id]);
    $row=achbotProviderRow($db,"SELECT * FROM broadcast_history_cleanup WHERE storage_request_id=? AND broadcast_id=? AND state='queued' FOR UPDATE",'ii',[$parent,$id]);
    $skip=static function(bool $blocked,?string $reason=null):array {
        return ['done'=>true,'removed'=>0,'excluded'=>1,'blocked'=>(int)$blocked,'reason'=>$reason];
    };
    if (!$job || !achbotBroadcastHistoryOldLocked($db,$id,(int)$request['cutoff'])) {
        if ($row) achbotStorageHistoryStopLocked($db,$parent);
        return $skip(false);
    }
    if (!$row) {
        $p=achbotBroadcastCleanupPlan($db,$actor,$mode,'j'.$id,true);
        if (!$p['jobs']) return $skip($p['blocked']>0,$p['blocked']?'history_evidence_or_active':null);
        achbotBroadcastCleanupQueueLocked($db,$actor,$mode,$p['jobs'][0],$parent);
        $row=achbotProviderRow($db,"SELECT * FROM broadcast_history_cleanup WHERE storage_request_id=? AND broadcast_id=? AND state='queued' FOR UPDATE",'ii',[$parent,$id]);
        $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? FOR UPDATE','i',[$id]);
    }
    if (!$row || (int)$row['actor']!==$actor || (int)$row['mode']!==$mode || (int)$row['eligibility_version']!==2)
        throw new RuntimeException('storage_history_identity');
    $r=achbotBroadcastCleanupApplyLocked($db,$job,$row,$batch);
    return $r+['excluded'=>0,'blocked'=>0,'reason'=>null];
}
