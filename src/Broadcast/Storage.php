<?php
/** Shared current broadcast audience and acknowledged-message storage. */
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}

/** A failed SQL read is not an empty recipient set. No implicit retry of a write. */
function achbotBroadcastQuery(mysqli $db,string $sql,array $params=[]): mysqli_result|bool {
    $result=$db->execute_query($sql,$params);
    if ($result===false) throw new RuntimeException('broadcast_database_failed',$db->errno);
    return $result;
}

require_once __DIR__.'/../Customers/Segments.php';
require_once __DIR__.'/../Customers/MarketingPreference.php';
require_once __DIR__.'/../Telegram/Conversation.php';
require_once __DIR__.'/../Presentation/Text.php';
require_once __DIR__.'/Attribution.php';
require_once __DIR__.'/Buttons.php';
require_once __DIR__.'/Content.php';

/** Keep the installed broadcast group meanings; only the shared fact
 * compiler owns their stored-order and agent predicates. */
function achbotBroadcastAudienceDefinition(string $group): array {
    return achbotAudienceCategory(match($group) {
        'has'=>'has_active_order','none'=>'no_active_order','agents'=>'agents','all'=>'all',
        default=>throw new InvalidArgumentException('broadcast_audience_invalid')
    });
}
function achbotBroadcastAudienceSql(string $group): string {
    [$sql,$params]=achbotAudienceCompile(achbotBroadcastAudienceDefinition($group),time());
    if ($params) throw new LogicException('broadcast_static_audience_parameters');
    return achbotAudienceRecipientPredicate().' AND ('.$sql.')';
}

/** Resolve the selected group to one exact, previewable definition. */
function achbotBroadcastSnapshot(mysqli $db,string $group,int $now,bool $locked=false): ?array {
    if (preg_match('/^seg_([1-9][0-9]*)$/D',$group,$m)) {
        $id=filter_var($m[1],FILTER_VALIDATE_INT,['options'=>['min_range'=>1,'max_range'=>2147483647]]);
        if ($id===false) return null;
        $segment=achbotSegmentRead($db,$id,$now,$locked);
        return $segment===null?null:['kind'=>'segment']+$segment;
    }
    return ['kind'=>'builtin','group'=>$group,'definition'=>achbotBroadcastAudienceDefinition($group)];
}
function achbotBroadcastSnapshotJson(array $snapshot): string {
    return json_encode($snapshot,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES);
}
function achbotBroadcastDraftSnapshot(array $job): ?array {
    if ($job['audience_snapshot']===null) return null;
    $s=json_decode($job['audience_snapshot'],true,512,JSON_THROW_ON_ERROR);
    if (!is_array($s) || !is_array($s['definition']??null) ||
        !in_array($s['kind']??null,['builtin','segment'],true)) throw new RuntimeException('broadcast_snapshot_invalid');
    return $s;
}
/** Bind approval to the exact draft, reviewed content, actor and audience.
 * Membership may change before admission; the approved definition may not.
 * The digest is not authentication: each entry point must verify its actor
 * and the command rechecks current permission inside the transaction. */
function achbotBroadcastConfirmToken(array $job,array $snapshot,int $actor): string {
    $content=[];
    foreach (['type','title','text','text_html','file_id','chat_id','message_id','target_group','delivery_purpose','tracking_seconds','attribution_seconds','automation_draft_config','draft_revision','edit_automation_id'] as $key)
        $content[$key]=$job[$key]??null;
    // Keep existing approved default-template tokens valid. An explicit
    // layout is part of the exact approval, including no-button mode.
    foreach (['button_definition','copy_origin'] as $key)
        if (($job[$key]??null)!==null) $content[$key]=$job[$key];
    return substr(hash('sha256',achbotBroadcastSnapshotJson([
        'job'=>(int)$job['id'],'actor'=>$actor,'content'=>$content,'audience'=>$snapshot
    ])),0,24);
}
function achbotBroadcastSnapshotGroup(array $snapshot): string {
    return $snapshot['kind']==='segment'?'seg_'.(int)$snapshot['id']:(string)$snapshot['group'];
}

/** Source-owned member/episode selection is shared by occurrence checks
 * and freezing. The parameter order is JOIN then WHERE, not audience. */
function achbotBroadcastAudienceQuery(string $purpose,int $now,?int $rule=null,int $cooldown=0): array {
    $query=['where'=>achbotBroadcastRecipientPredicate($purpose)];
    if ($rule!==null) {
        $query['from']='users u JOIN broadcast_automation_members m ON m.automation_id=? AND m.user_row_id=u.id AND m.userid=u.userid';
        $query['where'].=' AND m.eligible=1 AND (m.sent_in_episode=0 OR ?>0) AND
            (m.last_admitted_at IS NULL OR ?=0 OR m.last_admitted_at<=?)';
        $query['params']=[$rule,$cooldown,$cooldown,$now-$cooldown];
    }
    return $query;
}
function achbotBroadcastAudienceHasRecipient(mysqli $db,array $snapshot,string $purpose,int $now,?int $rule=null,int $cooldown=0): bool {
    $query=achbotBroadcastAudienceQuery($purpose,$now,$rule,$cooldown);
    [$from,$where,$params,$types]=achbotAudienceQueryParts($query);
    $plan=achbotAudienceExecutionPlan($snapshot['definition'],$now,false,count($params));
    if (isset($plan['compiled'])) {
        [$sql,$values]=$plan['compiled'];
        return achbotProviderRow($db,'SELECT u.id FROM '.$from.' WHERE ('.$where.') AND ('.$sql.') LIMIT 1',
            $types.str_repeat('i',count($values)),array_merge($params,$values))!==null;
    }
    $found=false;
    achbotAudienceVisit($db,$snapshot['definition'],$now,$query,static function(array $page) use(&$found):bool {
        foreach ($page as $row) if ($row['matched']===true) {$found=true;return false;}
        return true;
    },true);
    return $found;
}
/** Keep the normal INSERT SELECT. For an oversized definition the shared
 * bounded evaluator locks exact physical users in the original admission
 * transaction and freezes only positive facts, in bounded SQL batches.
 * No external delivery or persistent intermediate cohort is introduced. */
function achbotBroadcastFreezeRecipientsLocked(mysqli $db,int $id,array $snapshot,string $purpose,int $now,
    ?int $rule=null,int $cooldown=0): int {
    $query=achbotBroadcastAudienceQuery($purpose,$now,$rule,$cooldown);
    [$from,$where,$params,$types]=achbotAudienceQueryParts($query);
    $plan=achbotAudienceExecutionPlan($snapshot['definition'],$now,false,count($params)+1);
    $insert='INSERT INTO broadcast_recipients(broadcast_id,user_row_id,userid) SELECT ?,u.id,u.userid FROM ';
    if (isset($plan['compiled'])) {
        [$sql,$values]=$plan['compiled'];
        $q=achbotProviderStatement($db,$insert.$from.' WHERE ('.$where.') AND ('.$sql.')',
            'i'.$types.str_repeat('i',count($values)),array_merge([$id],$params,$values));
        $n=$q->affected_rows;$q->close();
        if ($n<0 || $db->warning_count!==0) throw new RuntimeException('broadcast_snapshot_write_warning');
        return $n;
    }
    $n=0;
    achbotAudienceVisit($db,$snapshot['definition'],$now,$query,static function(array $page) use($db,$id,$insert,&$n):bool {
        $ids=[];
        foreach ($page as $row) if ($row['matched']===true) $ids[]=$row['id'];
        if ($ids) {
            [$where,$values]=achbotAudienceIn('u.id',$ids);
            $q=achbotProviderStatement($db,$insert.'users u WHERE '.$where,
                str_repeat('i',1+count($values)),array_merge([$id],$values));
            $changed=$q->affected_rows;$q->close();
            if ($changed!==count($ids) || $db->warning_count!==0) throw new RuntimeException('broadcast_snapshot_write_warning');
            $n+=$changed;
        }
        return true;
    },true);
    return $n;
}

/** Freeze exact recipients in the original job admission transaction. A stale named-group revision requires preview
 * again; it can never silently authorize a different audience. */
function achbotBroadcastConfirm(mysqli $db,int $actor,int $primary,int $id,?string $token,$update): string {
    $expectedAction='yesSend2All'.$id.($token===null?'':'_'.$token);
    if ($id<=0 || !\AchBot\Telegram\Conversation\source($update,$actor,true) ||
        ($update->callback_query->data??null)!==$expectedAction) return 'denied';
    return achbotBroadcastConfirmDraft($db,$actor,$primary,$id,$token);
}

/** Shared admission command for an authenticated application actor. The
 * caller must establish provenance. Every new admission requires a
 * reviewed purpose and an actor/content/definition-bound preview. */
function achbotBroadcastConfirmDraft(mysqli $db,int $actor,int $primary,int $id,?string $token): string {
    if ($id<=0 || $actor<=0 || $primary<=0) return 'denied';
    $begun=false;
    try {
        if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
            !$db->begin_transaction()) return 'denied';
        $begun=true;
        $result=achbotBroadcastConfirmDraftLocked($db,$actor,$primary,$id,$token,time());
        if ($result!=='confirmed') {$db->rollback();return $result;}
        if (!$db->commit()) throw new RuntimeException('broadcast_snapshot_commit_unconfirmed');
        return 'confirmed';
    } catch (Throwable $error) {
        if ($begun) try {$db->rollback();} catch (Throwable $ignored) {}
        if (!($error instanceof DomainException)) error_log('achbot_broadcast_confirm_unconfirmed broadcast_id='.$id.' class='.get_class($error));
        return 'denied';
    }
}

/** The same admission boundary is reusable inside a working-editor
 * transaction. The caller commits its draft receipt and conversation with
 * the admission, or rolls all of them back. */
function achbotBroadcastConfirmDraftLocked(mysqli $db,int $actor,int $primary,int $id,?string $token,int $now): string {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1)
        throw new LogicException('broadcast_admission_transaction');
    if (!achbotAdminCanLocked($db,$actor,$primary,'operations'))
        throw new DomainException('broadcast_confirm_unauthorized');
    $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? FOR UPDATE','i',[$id]);
    if (!$job || (int)$job['state']!==0 || $job['type']==='draft' ||
        ($job['type']!=='forwardall' && $job['text_html']===null)) {
        return 'state';
    }
    if ($job['automation_draft_config']!==null || $job['edit_automation_id']!==null) {return 'stale';}
    $snapshot=achbotBroadcastDraftSnapshot($job);
    $group=$snapshot===null?($job['target_group']??'all'):achbotBroadcastSnapshotGroup($snapshot);
    $current=achbotBroadcastSnapshot($db,$group,$now,true);
    if ($current===null) {return 'unavailable';}
    $purpose=$job['delivery_purpose'];
    if (!in_array($purpose,['marketing','service'],true) || $snapshot===null || $token===null ||
        !hash_equals(achbotBroadcastConfirmToken($job,$snapshot,$actor),$token) ||
        !hash_equals(achbotBroadcastConfirmToken($job,$current,$actor),$token)) {
        return 'stale';
    }
    achbotBroadcastFreezeRecipientsLocked($db,$id,$current,$purpose,$now);
    $q=achbotProviderStatement($db,"UPDATE send_list SET state=1,audience_snapshot=?,audience_frozen_at=UTC_TIMESTAMP(6),
        confirmed_by=? WHERE id=? AND state=0",'sii',[achbotBroadcastSnapshotJson($current),$actor,$id]);
    $n=$q->affected_rows;$q->close();
    if ($n!==1) throw new RuntimeException('broadcast_snapshot_write_unconfirmed');
    return 'confirmed';
}

/** Shared read/preview command; no Telegram update, callback or message
 * required. Captures the exact business definition under current role. */
function achbotBroadcastPreviewDraft(mysqli $db,int $actor,int $primary,int $id,?string $purpose=null,?string $revision=null): ?array {
    if ($id<=0 || $actor<=0 || $primary<=0 || ($purpose!==null && !in_array($purpose,['marketing','service'],true))) return null;
    $begun=false;
    try {
        if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
            !$db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') ||
            !$db->begin_transaction()) return null;
        $begun=true;
        if (!achbotAdminCanLocked($db,$actor,$primary,'operations')) throw new DomainException('broadcast_preview_unauthorized');
        $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? AND state=0 FOR UPDATE','i',[$id]);
        if (!$job || ($revision!==null && !hash_equals(achbotBroadcastDraftRevision($job),$revision)) || $job['type']==='draft' ||
            ($job['type']!=='forwardall' && $job['text_html']===null))
            throw new DomainException('broadcast_preview_unavailable');
        $snapshot=achbotBroadcastDraftSnapshot($job);
        $group=$snapshot===null?($job['target_group']??'all'):achbotBroadcastSnapshotGroup($snapshot);
        $now=time();
        $snapshot=achbotBroadcastSnapshot($db,$group,$now,true);
        if ($snapshot===null) throw new DomainException('broadcast_group_unavailable');
        $purpose=$purpose??$job['delivery_purpose']??'marketing';
        if ($job['draft_revision']===null || $job['delivery_purpose']!==$purpose ||
            $job['audience_snapshot']!==achbotBroadcastSnapshotJson($snapshot))
            $job['draft_revision']=bin2hex(random_bytes(16));
        $job['audience_snapshot']=achbotBroadcastSnapshotJson($snapshot);
        $job['delivery_purpose']=$purpose;
        if ($purpose==='service') {$job['tracking_seconds']=null;$job['attribution_seconds']=null;}
        $count=achbotAudienceCountWhere($db,$snapshot['definition'],$now,achbotBroadcastAudienceQuery($purpose,$now));
        $q=achbotProviderStatement($db,'UPDATE send_list SET audience_snapshot=?,delivery_purpose=?,tracking_seconds=?,attribution_seconds=?,automation_draft_config=?,draft_revision=? WHERE id=? AND state=0',
            'ssiissi',[$job['audience_snapshot'],$purpose,$job['tracking_seconds'],$job['attribution_seconds'],$job['automation_draft_config'],$job['draft_revision'],$id]);$q->close();
        if (!$db->commit()) throw new RuntimeException('broadcast_preview_commit_unconfirmed');
        return ['count'=>$count,'snapshot'=>$snapshot,'purpose'=>$purpose,'token'=>achbotBroadcastConfirmToken($job,$snapshot,$actor),
            'tracking_seconds'=>$job['tracking_seconds']===null?null:(int)$job['tracking_seconds'],
            'attribution_seconds'=>$job['attribution_seconds']===null?null:(int)$job['attribution_seconds'],
            'job'=>$job,'scheduled'=>$job['automation_draft_config']!==null,
            'trackable'=>$job['type']!=='forwardall' && $purpose==='marketing'];
    } catch (Throwable $error) {
        if ($begun) try {$db->rollback();} catch (Throwable $ignored) {}
        if (!($error instanceof DomainException)) error_log('achbot_broadcast_preview_unconfirmed broadcast_id='.$id.' class='.get_class($error));
        return null;
    }
}

/** Frozen jobs select the original rows. Previously admitted installed
 * jobs have no historical recipient set: journal new claims only, retaining
 * the original cursor and remaining live-audience semantics. A definite
 * 429 is the only state eligible for a second external attempt. */
function achbotBroadcastJobRecipients(mysqli $db,array $job,int $after,int $limit): mysqli_result {
    $id=(int)$job['id'];
    if ($job['audience_frozen_at']!==null)
        return achbotBroadcastQuery($db,"SELECT r.user_row_id AS id,r.userid FROM broadcast_recipients r
            WHERE r.broadcast_id=? AND ((r.user_row_id>? AND r.delivery_state='pending')
                OR r.delivery_state='deferred') ORDER BY r.user_row_id LIMIT ?",[$id,$after,$limit]);
    $audience=achbotBroadcastAudienceSql($job['target_group']??'all');
    return achbotBroadcastQuery($db,"SELECT id,userid FROM (
        (SELECT r.user_row_id AS id,r.userid FROM broadcast_recipients r
            WHERE r.broadcast_id=? AND r.delivery_state='deferred' ORDER BY r.user_row_id LIMIT ?)
        UNION ALL
        (SELECT u.id,u.userid FROM users u WHERE u.id>? AND $audience
            AND NOT EXISTS (SELECT 1 FROM bc_messages m WHERE m.broadcast_id=? AND m.userid=u.userid AND m.message_id>0)
            ORDER BY u.id LIMIT ?)
        ) AS candidates ORDER BY id LIMIT ?",[$id,$limit,$after,$id,$limit,$limit]);
}

/** Only the exclusive canonical Cron lease may recover interrupted
 * attempts. A committed claim without final evidence is UNKNOWN, not a
 * retryable rejection; also covers a job cancelled during a dead worker. */
function achbotBroadcastRecoverInterrupted(mysqli $db): void {
    achbotBroadcastQuery($db,"UPDATE broadcast_recipients SET delivery_state='unknown',resolved_at=UTC_TIMESTAMP(6)
        WHERE delivery_state='sending'");
}

/** One transaction owns both the monotonically increasing original
 * cursor and the precise recipient claim. A due definite rejection may
 * be reclaimed at the existing cursor, never rewind it. No I/O in tx. */
function achbotBroadcastClaimRecipient(mysqli $db,array $job,int $offset,int $row,int $uid): bool {
    $id=(int)$job['id'];$begun=false;
    try {
        if (!$db->begin_transaction()) throw new RuntimeException('broadcast_claim_begin');
        $begun=true;
        $current=achbotProviderRow($db,'SELECT state,`offset`,audience_frozen_at FROM send_list WHERE id=? FOR UPDATE','i',[$id]);
        if (!$current || (int)$current['state']!==2 || (int)$current['offset']!==$offset) {
            $db->rollback();return false;
        }
        $frozen=$current['audience_frozen_at']!==null;
        if ($frozen!==($job['audience_frozen_at']!==null) || $row<=0 || $uid<=0)
            throw new RuntimeException('broadcast_claim_identity');
        if (!$frozen && $row>$offset) {
            achbotBroadcastQuery($db,'INSERT INTO broadcast_recipients(broadcast_id,user_row_id,userid) VALUES (?,?,?)',[$id,$row,$uid]);
            if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_claim_insert');
        }
        $state=$row>$offset?'pending':'deferred';
        if ($state==='deferred' && $row!==$offset) throw new RuntimeException('broadcast_retry_cursor');
        achbotBroadcastQuery($db,"UPDATE broadcast_recipients SET delivery_state='sending',
            attempted_at=UTC_TIMESTAMP(6),resolved_at=NULL,error_code=NULL
            WHERE broadcast_id=? AND user_row_id=? AND userid=? AND delivery_state=?",[$id,$row,$uid,$state]);
        if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_recipient_claim_unconfirmed');
        if ($row>$offset) {
            achbotBroadcastQuery($db,'UPDATE send_list SET `offset`=?,updated_at=NOW() WHERE id=? AND state=2 AND `offset`=?',[$row,$id,$offset]);
            if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_cursor_claim_unconfirmed');
        }
        if (!$db->commit()) throw new RuntimeException('broadcast_claim_commit');
        return true;
    } catch (Throwable $error) {
        if ($begun) try {$db->rollback();} catch (Throwable $ignored) {}
        throw $error;
    }
}

/** This token does not depend on the availability of a named audience.
 * It binds discard to the current stored draft and the authenticated actor,
 * including incomplete drafts. No admitted dispatch can be discarded. */
function achbotBroadcastDiscardToken(array $job,int $actor): string {
    return substr(hash('sha256','discard:'.achbotBroadcastConfirmToken($job,achbotBroadcastDraftSnapshot($job)??[],$actor)),0,24);
}
function achbotBroadcastDiscardLocked(mysqli $db,int $actor,int $primary,int $id,string $token): bool {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1 ||
        !achbotAdminCanLocked($db,$actor,$primary,'operations'))
        throw new DomainException('broadcast_discard_denied');
    $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? AND state=0 FOR UPDATE','i',[$id]);
    if (!$job || !hash_equals(achbotBroadcastDiscardToken($job,$actor),$token)) return false;
    // Retain only the existing non-content creation identity/revision
    // needed to reject replay and distinguish this from a cancelled send.
    // Never erase content from an admitted dispatch or a rule template.
    if ($job['audience_frozen_at']!==null || $job['confirmed_by']!==null ||
        $job['automation_id']!==null || $job['occurrence_at']!==null ||
        $job['automation_actor_row_id']!==null || (int)$job['offset']!==0 ||
        $job['updated_at']!==null || $job['history_summary']!==null ||
        $job['sample_userid']!==null || $job['sample_message_id']!==null ||
        (int)$job['ad_compacted_ack']!==0 || (int)$job['ad_compacted_touched']!==0)
        throw new DomainException('broadcast_discard_evidence');
    foreach (['broadcast_automations'=>'template_job_id','broadcast_recipients'=>'broadcast_id',
        'bc_messages'=>'broadcast_id','bc_jobs'=>'broadcast_id','broadcast_history_cleanup'=>'broadcast_id',
        'broadcast_ad_entries'=>'broadcast_id','broadcast_ad_attributions'=>'broadcast_id'] as $table=>$column)
        if (achbotProviderRow($db,"SELECT $column FROM $table WHERE $column=? LIMIT 1 FOR UPDATE",'i',[$id]))
            throw new DomainException('broadcast_discard_evidence');
    achbotBroadcastQuery($db,"UPDATE send_list SET state=4,type='draft',title=NULL,text=NULL,text_html=NULL,
        chat_id=NULL,message_id=NULL,file_id=NULL,target_group=NULL,audience_snapshot=NULL,delivery_purpose=NULL,
        automation_draft_config=NULL,tracking_seconds=NULL,attribution_seconds=NULL,button_definition=NULL,copy_origin=NULL,
        edit_automation_id=NULL,discarded_not_after=UTC_TIMESTAMP(6),draft_revision=COALESCE(draft_revision,?) WHERE id=? AND state=0",
        [bin2hex(random_bytes(16)),$id]);
    if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_discard_write');
    return true;
}

/** Cancel one concrete dispatch without modifying its automation rule or
 * discarding any admitted recipient/ACK evidence. Same actor-checked
 * transaction is callable from either operator adapter. */
function achbotBroadcastCancelLocked(mysqli $db,int $actor,int $primary,int $id): bool {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1 ||
        !achbotAdminCanLocked($db,$actor,$primary,'operations'))
        throw new DomainException('broadcast_cancel_denied');
    $job=achbotProviderRow($db,'SELECT state FROM send_list WHERE id=? FOR UPDATE','i',[$id]);
    if (!$job) throw new DomainException('broadcast_cancel_missing');
    if (!in_array((int)$job['state'],[1,2],true)) return false;
    achbotBroadcastQuery($db,'UPDATE send_list SET state=4,history_observed_at=NOW(6) WHERE id=? AND state IN (1,2)',[$id]);
    if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_cancel_write');
    return true;
}

/** Atomically record terminal evidence and a manageable ACK identity,
 * or the definite 429 and its next eligible time. Even a cancellation
 * during the request cannot erase the resulting evidence or revive a job. */
function achbotBroadcastResolveRecipient(mysqli $db,int $id,int $row,int $uid,string $state,
    ?int $code=null,?int $message=null,int $delay=0,?string $adToken=null,?int $ackAt=null,?\AchBot\Telegram\Response\PreSendFailure $notSent=null,?string $fidelity=null,?string $markup=null): void {
    if (!in_array($state,['acknowledged','unknown','skipped','rejected','deferred'],true) ||
        ($state==='acknowledged')!==($message!==null) ||
        ($state==='deferred' && !($code===429 && $notSent===null) && !($code===null && $notSent!==null)) ||
        ($notSent!==null && ($state!=='deferred' || $code!==null || !in_array($notSent->errno,[5,6,7,35,60,77],true))) ||
        ($fidelity!==null && ($state!=='acknowledged' || !in_array($fidelity,['emoji','plain'],true))) || $delay<0 || ($adToken!==null && $message===null))
        throw new InvalidArgumentException('broadcast_resolution_invalid');
    $begun=false;
    try {
        if (!$db->begin_transaction()) throw new RuntimeException('broadcast_resolution_begin');
        $begun=true;
        $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? FOR UPDATE','i',[$id]);
        if (!$job || !in_array((int)$job['state'],[2,4],true)) throw new RuntimeException('broadcast_resolution_job_changed');
        if ($message!==null) {
            achbotBroadcastRecordAck($db,$id,$uid,$message,$markup);
            achbotAdRecordAckLocked($db,$job,$row,$uid,$adToken,$ackAt??time());
        }
        achbotBroadcastQuery($db,"UPDATE broadcast_recipients SET delivery_state=?,resolved_at=UTC_TIMESTAMP(6),error_code=?,content_fidelity=?
            WHERE broadcast_id=? AND user_row_id=? AND userid=? AND delivery_state='sending'",[$state,$code,$fidelity,$id,$row,$uid]);
        if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_resolution_unconfirmed');
        if ($state==='deferred' && (int)$job['state']===2) {
            achbotBroadcastQuery($db,"UPDATE send_list SET state=1,updated_at=DATE_ADD(NOW(),INTERVAL ? SECOND)
                WHERE id=? AND state=2",[$delay,$id]);
            if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_retry_checkpoint');
        }
        if (!$db->commit()) throw new RuntimeException('broadcast_resolution_commit');
    } catch (Throwable $error) {
        if ($begun) try {$db->rollback();} catch (Throwable $ignored) {}
        throw $error;
    }
}

/** A current revision-bearing terminal draft without admission is known
 * never sent. Older installed cancelled jobs lack that revision evidence;
 * do not infer their history from a missing frozen denominator alone.
 * Prefix is a source-owned SQL table alias (including the dot). */
function achbotBroadcastDiscardedDraftSql(string $prefix=''): string {
    return "({$prefix}state=4 AND {$prefix}draft_revision IS NOT NULL AND {$prefix}audience_frozen_at IS NULL)";
}

/** Structured report, not derived from an offset or present audience.
 * Legacy jobs have no historical denominator; do not invent it.
 * Cancelled unattempted/retryable rows are projected, not mass rewritten. */
function achbotBroadcastOutcomeCounts(mysqli $db,int $id): array {
    $counts=array_fill_keys(['pending','sending','deferred','acknowledged','rejected','unknown','skipped','cancelled'],0);
    $columns=[];
    foreach (array_keys($counts) as $state)
        $columns[]="COALESCE(SUM(r.delivery_state='$state'),0) AS `$state`";
    // One statement reads state, frozen denominator and outcome counts at
    // the same snapshot, including immutable historical message evidence.
    $job=achbotProviderRow($db,"SELECT s.state,s.audience_frozen_at,s.history_summary,COUNT(r.user_row_id) AS total,
        IF(s.history_summary IS NULL,(SELECT COUNT(*) FROM bc_messages m WHERE m.broadcast_id=s.id AND m.message_id>0),0) AS historic_ack,
        COALESCE(SUM(r.content_fidelity IS NOT NULL),0) AS downgraded,
        ".implode(',',$columns)." FROM send_list s LEFT JOIN broadcast_recipients r ON r.broadcast_id=s.id AND s.history_summary IS NULL
        WHERE s.id=? AND NOT ".achbotBroadcastDiscardedDraftSql('s.')." GROUP BY s.id,s.state,s.audience_frozen_at,s.history_summary",'i',[$id]);
    if (!$job) throw new DomainException('broadcast_report_missing');
    if ($job['history_summary']!==null) return achbotBroadcastReadHistorySummary($job['history_summary']);
    foreach ($counts as $state=>$_) $counts[$state]=(int)$job[$state];
    if (array_sum($counts)!==(int)$job['total']) throw new RuntimeException('broadcast_outcome_invalid');
    $total=$job['audience_frozen_at']!==null?(int)$job['total']:null;
    if ((int)$job['state']===4) {
        $counts['cancelled']=$counts['pending']+$counts['deferred'];
        $counts['pending']=$counts['deferred']=0;
    }
    if ($total===null) {
        // Some old ACKs were recorded without a recipient journal. They
        // are valid historical accepted-message evidence, but not a cohort.
        $counts['acknowledged']=(int)$job['historic_ack'];
    }
    $report=['total'=>$total,'counts'=>$counts];
    if ((int)$job['downgraded']>0) $report['downgraded']=(int)$job['downgraded'];
    return $report;
}
/** Archived aggregate is authoritative only after terminal cleanup admission.
 * Reject malformed or incomplete snapshots rather than manufacture counts. */
function achbotBroadcastReadHistorySummary(string $json): array {
    $report=json_decode($json,true,32,JSON_THROW_ON_ERROR);
    $keys=['pending','sending','deferred','acknowledged','rejected','unknown','skipped','cancelled'];
    if (!is_array($report) || !array_key_exists('total',$report) ||
        !is_array($report['counts']??null) || array_keys($report['counts'])!==$keys ||
        ($report['total']!==null && (!is_int($report['total']) || $report['total']<0)))
        throw new RuntimeException('broadcast_history_summary_invalid');
    foreach ($report['counts'] as $n)
        if (!is_int($n) || $n<0) throw new RuntimeException('broadcast_history_summary_invalid');
    if (array_key_exists('downgraded',$report) && (!is_int($report['downgraded']) || $report['downgraded']<0 || $report['downgraded']>$report['counts']['acknowledged']))
        throw new RuntimeException('broadcast_history_fidelity_invalid');
    if ($report['total']!==null && array_sum($report['counts'])!==$report['total'])
        throw new RuntimeException('broadcast_history_total_invalid');
    return $report;
}

/** Queued maintenance serializes every management action. A completed
 * or interrupted Deep prefix relinquishes full management, but retained,
 * positively recorded pinned identities still own their exact Unpin. */
function achbotBroadcastHistoryManagementState(mysqli $db,int $id): string {
    $r=achbotProviderRow($db,"SELECT COALESCE(MAX(state='queued'),0) AS queued,
        COALESCE(MAX(mode=2 AND removed_messages>0),0) AS partial FROM broadcast_history_cleanup WHERE broadcast_id=?",'i',[$id]);
    return (int)$r['queued']===1?'queued':((int)$r['partial']===1?'partial':'available');
}
function achbotBroadcastHistoryManagementBlocked(mysqli $db,int $id,?string $action=null): bool {
    $state=achbotBroadcastHistoryManagementState($db,$id);
    if ($state==='available') return false;
    if ($state==='queued' || $action!=='unpin') return true;
    return !achbotProviderRow($db,'SELECT id FROM bc_messages WHERE broadcast_id=? AND pinned=1 AND deleted=0 AND message_id>0 LIMIT 1','i',[$id]);
}

/** Telegram report renders structured facts. Legacy totals are unknown,
 * not the current user count. Known categories do not imply completeness. */
function achbotBroadcastOutcomeText(array $report): string {
    $c=$report['counts'];
    $total=$report['total']===null?achbotMessage('broadcast.routes.outcome_total_unknown'):number_format($report['total']);
    $text=achbotMessage('broadcast.routes.outcome_summary',[
        'total'=>$total,'acknowledged'=>number_format($c['acknowledged']),
        'pending'=>number_format($c['pending']),'sending'=>number_format($c['sending']),
        'deferred'=>number_format($c['deferred']),'rejected'=>number_format($c['rejected']),
        'unknown'=>number_format($c['unknown']),'skipped'=>number_format($c['skipped']),
        'cancelled'=>number_format($c['cancelled'])]);
    if ($report['total']===null) $text.="\n".achbotMessage('broadcast.routes.outcome_legacy_note');
    if (!empty($report['downgraded'])) $text.="\n".achbotMessage('broadcast.routes.outcome_downgraded',['count'=>number_format($report['downgraded'])]);
    return $text;
}
/** Native staff report from the same authoritative outcome snapshot.
 * Keep the original text projection for durable reports and other consumers. */
function achbotBroadcastOutcomeBlocks(array $report): array {
    require_once __DIR__.'/../Presentation/AdminRich.php';
    $label=static fn(string $key)=>\AchBot\Presentation\AdminRich\label($key);
    $c=$report['counts'];
    $facts=[[$label('total_recipients'),$report['total']===null?achbotMessage('broadcast.routes.outcome_total_unknown'):number_format($report['total'])]];
    foreach (['telegram_ack'=>'acknowledged','pending'=>'pending','sending'=>'sending','deferred'=>'deferred',
        'rejected'=>'rejected','delivery_unknown'=>'unknown','skipped'=>'skipped','cancelled'=>'cancelled'] as $name=>$key)
        $facts[]=[$label($name),number_format($c[$key])];
    $blocks=[\AchBot\Presentation\AdminRich\heading($label('delivery')),
        \AchBot\Presentation\AdminRich\facts($facts,'right'),
        \AchBot\Presentation\AdminRich\paragraph($label('delivery_note'))];
    if ($report['total']===null) $blocks[]=\AchBot\Presentation\AdminRich\paragraph(achbotMessage('broadcast.routes.outcome_legacy_note'));
    if (!empty($report['downgraded'])) $blocks[]=\AchBot\Presentation\AdminRich\paragraph(
        achbotMessage('broadcast.routes.outcome_downgraded',['count'=>number_format($report['downgraded'])]));
    return $blocks;
}
function achbotBroadcastJobLabel(array $job): string {
    $s=achbotBroadcastDraftSnapshot($job);
    return ($s['kind']??null)==='segment'?(string)$s['title']:groupFa($job['target_group']??'all');
}
/** Marketing preference is a delivery condition only, never a financial predicate.
 * NULL purpose is retained for already-admitted installed legacy jobs. */
function achbotBroadcastRecipientPredicate(?string $purpose): string {
    if ($purpose!==null && !in_array($purpose,['marketing','service'],true))
        throw new DomainException('broadcast_purpose_invalid');
    return achbotAudienceRecipientPredicate().($purpose==='marketing'?' AND '.achbotMarketingEnabledSql():'');
}
function achbotBroadcastRecipientCurrent(mysqli $db,int $row,int $uid,?string $purpose=null): bool {
    return achbotProviderRow($db,'SELECT u.id FROM users u WHERE u.id=? AND u.userid=? AND '.achbotBroadcastRecipientPredicate($purpose),
        'ii',[$row,$uid])!==null;
}
function achbotBroadcastDispatchAuthorized(mysqli $db,array $job,int $primary): ?bool {
    if ($job['audience_frozen_at']===null) return true;
    if ($primary<=0) return null;
    $complete=false;
    $role=achbotAdminLevel((int)$job['confirmed_by'],$db,$primary,false,false,$complete);
    if (!$complete) return null;
    if (!achbotAdminLevelCan($role,'operations')) return false;
    if (($job['automation_actor_row_id']??null)!==null) {
        $r=achbotProviderRow($db,'SELECT id FROM users WHERE id=? AND userid=? AND (step IS NULL OR step<>\'banned\')',
            'ii',[(int)$job['automation_actor_row_id'],(int)$job['confirmed_by']]);
        return $r!==null;
    }
    return true;
}

/** The unique (broadcast_id,userid) ledger records successful message IDs. */
function achbotBroadcastAckCount(mysqli $db,int $id): int {
    $result=achbotBroadcastQuery($db,"SELECT COUNT(*) AS c FROM bc_messages
        WHERE broadcast_id=? AND message_id>0",[$id]);
    $row=$result->fetch_assoc();
    $result->free();
    if (!$row) throw new RuntimeException('broadcast_ack_count_missing');
    return (int)$row['c'];
}
function achbotBroadcastStateText(mysqli $db,int $id): string {
    $r=achbotBroadcastQuery($db,'SELECT state,'.achbotBroadcastDiscardedDraftSql().' AS discarded_draft FROM send_list WHERE id=?',[$id]);
    $row=$r->fetch_assoc();$r->free();
    if (!$row) return achbotMessage('broadcast.routes.state_missing');
    if ((int)$row['discarded_draft']===1) return achbotMessage('broadcast.routes.state_discarded');
    $state=(int)$row['state'];
    $text=match($state) {
        0=>achbotMessage('broadcast.routes.state_draft'),
        1=>achbotMessage('broadcast.routes.broadcast_start.message.b56da4fdde'),
        2=>achbotMessage('broadcast.routes.state_sending'),
        3=>achbotMessage('broadcast.routes.state_finished'),
        4=>achbotMessage('broadcast.routes.broadcast_start.message.372ee64c90'),
        default=>achbotMessage('broadcast.routes.state_missing')
    };
    if (in_array($state,[1,2,3,4],true))
        $text.="\n\n".achbotBroadcastOutcomeText(achbotBroadcastOutcomeCounts($db,$id));
    return $text;
}

/** Context belongs only to the actor's ephemeral conversation. No
 * financial or broadcast authorization may be inferred from it. */
function achbotBroadcastNavigation(array $row): ?array {
    $step=(string)($row['step']??'');
    if (!\AchBot\Telegram\Conversation\isBroadcastNavigationStep($step) && !in_array($step,['broadcastCompose','promoEdit'],true)) return null;
    $token=json_decode((string)($row['temp']??''),true);
    if ($step==='promoEdit' && ($token['draft']['mode']??null)!=='broadcast') return null;
    $origin=$token['broadcast_origin']??null;
    if (!is_array($origin)) return null;
    if (in_array($origin['kind']??null,['marketing','admin'],true)) {
        $nav=['kind'=>$origin['kind']];
        if (isset($origin['list']) && is_array($origin['list']) &&
            in_array($origin['list']['kind']??null,['current','history','rule','archived','preference_stats','preference_restore'],true) &&
            is_string($origin['list']['query']??null)) $nav['list']=$origin['list'];
        if (isset($origin['dispatch']) && is_array($origin['dispatch']) &&
            is_int($origin['dispatch']['id']??null) && $origin['dispatch']['id']>0 &&
            is_string($origin['dispatch']['back']??null) &&
            preg_match('/^(?:broadcast(?:History|Current)_[0-9]+|broadcastAutoRule_[1-9][0-9]*(?:_[0-9]+)?)$/D',$origin['dispatch']['back']))
            $nav['dispatch']=$origin['dispatch'];
        if (is_array($origin['draft_return']??null)) $nav['draft_return']=$origin['draft_return'];
        return $nav;
    }
    if (($origin['kind']??null)!=='dependency' ||
        !is_int($origin['group']??null) || $origin['group']<1 ||
        !is_int($origin['page']??null) || $origin['page']<0 ||
        !in_array($origin['subject']??null,['automation'],true) ||
        !is_int($origin['id']??null) || $origin['id']<1 ||
        !is_string($origin['token']??null) || !preg_match('/^[a-f0-9]{16}$/D',$origin['token']) ||
        !array_key_exists('parent',$origin) || ($origin['parent']!==null && !is_array($origin['parent']))) return null;
    return $origin;
}
/** Return only from the result which consumed this exact saved draft. */
function achbotBroadcastDraftReturn(array $origin,string $kind,int $id): ?string {
    $r=$origin['draft_return']??null;
    if (!is_array($r) || ($r['kind']??null)!==$kind || ($r['id']??null)!==$id ||
        !is_string($r['token']??null) || !preg_match('/^[a-f0-9]{16}$/D',$r['token']) ||
        empty($r['browser']['draft_browse']) || ($r['browser']['draft']['mode']??null)!=='broadcast') return null;
    return 'broadcastDraftReturn_'.$r['token'];
}
function achbotBroadcastNavigationFor(mysqli $db,int $actor): ?array {
    $q=achbotBroadcastQuery($db,'SELECT step,temp FROM users WHERE userid=? LIMIT 2',[$actor]);
    $rows=$q->fetch_all(MYSQLI_ASSOC);$q->free();
    return count($rows)===1?achbotBroadcastNavigation($rows[0]):null;
}
function achbotBroadcastNavigationTemp(?array $origin,int $event,int $opened,?int $prompt=null): string {
    if ($origin===null) return $event.':'.$opened.($prompt===null?'':':'.$prompt);
    $state=['update'=>$event,'opened_at'=>$opened,'broadcast_origin'=>$origin];
    if ($prompt!==null) $state['prompt']=$prompt;
    return json_encode($state,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
}
function achbotBroadcastNavigationDestination(?array $origin,$update): array {
    return $origin===null?['none',null]:
        ['broadcastBrowse',achbotBroadcastNavigationTemp($origin,(int)$update->update_id,time())];
}
function achbotBroadcastRootAction(mysqli $db,int $actor): string {
    $origin=achbotBroadcastNavigationFor($db,$actor);
    return match($origin['kind']??null) {
        'marketing'=>'broadcastRootMarketing',
        'dependency'=>'promoDepReturn_'.$origin['token'],
        default=>'message2All'
    };
}
function achbotBroadcastDependencyBack(mysqli $db,int $actor,string $subject,int $id,string $fallback): string {
    $origin=achbotBroadcastNavigationFor($db,$actor);
    if (($origin['kind']??null)==='dependency' && $origin['subject']===$subject && $origin['id']===$id)
        return 'promoDepReturn_'.$origin['token'];
    return $fallback==='message2All' && ($origin['kind']??null)==='marketing'?'broadcastRootMarketing':$fallback;
}

/** An advertising audience snapshot is a reference, not a unique title. */
function achbotBroadcastAudienceLabel(array $snapshot): string {
    return $snapshot['kind']==='segment'?\AchBot\Presentation\Text\namedReference((int)$snapshot['id'],(string)$snapshot['title']):groupFa($snapshot['group']);
}

/** Fresh, private staff editor with the existing update-generation proof. */
function achbotBroadcastOpenEditor(mysqli $db,int $actor,int $primary,array $cached,string $step,$update,?int $prompt=null): bool {
    require_once __DIR__.'/../Admin/Access.php';
    require_once __DIR__.'/../Telegram/Conversation.php';
    $event=$update->update_id??null;
    if (!is_int($event) || $event<=0 || !\AchBot\Telegram\Conversation\source($update,$actor,true)) return false;
    if ($prompt!==null && (!\AchBot\Telegram\Conversation\isBroadcastInlineEditor($step) ||
        !\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$prompt))) return false;
    $origin=\AchBot\Telegram\Conversation\isBroadcastNavigationStep($step)?achbotBroadcastNavigation($cached):null;
    return \AchBot\Telegram\Conversation\transitionEditor($db,$actor,$cached,$step,achbotBroadcastNavigationTemp($origin,$event,time(),$prompt),
        static function(mysqli $db) use($actor,$primary,$step): void {
            if (!achbotAdminCanLocked($db,$actor,$primary,achbotAdminRequestCapability($step)??'operations'))
                throw new DomainException('broadcast_editor_unauthorized');
        },$update)!==null;
}

function achbotBroadcastRequireOperationsLocked(mysqli $db,int $actor,int $primary): void {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1 ||
        !achbotAdminCanLocked($db,$actor,$primary,'operations'))
        throw new DomainException('broadcast_command_denied');
}
function achbotBroadcastReadDraft(mysqli $db,int $id,bool $locked=false): ?array {
    return achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? AND state=0'.($locked?' FOR UPDATE':''),'i',[$id]);
}
function achbotBroadcastDraftRevision(array $job): string {
    return substr(hash('sha256',achbotBroadcastConfirmToken($job,achbotBroadcastDraftSnapshot($job)??[],0)),0,16);
}
function achbotBroadcastExpectedDraftLocked(mysqli $db,int $actor,int $primary,int $id,string $revision): array {
    achbotBroadcastRequireOperationsLocked($db,$actor,$primary);
    $job=achbotBroadcastReadDraft($db,$id,true);
    if (!$job || !hash_equals(achbotBroadcastDraftRevision($job),$revision))
        throw new DomainException('broadcast_draft_stale');
    return $job;
}
function achbotBroadcastTitle(string $title): string {
    $title=trim(preg_replace('/\s+/u',' ',$title)??'');
    if (mb_strlen($title,'UTF-8')>255) throw new DomainException('broadcast_title_too_long');
    // Persian half-space, combining marks and joined emoji are ordinary
    // title text. Reject control-only or non-text input, not valid script.
    if (!preg_match('/^[\p{L}\p{N}\p{P}\p{S}\p{M}\x{200C}\x{200D} ]+$/u',$title) ||
        !preg_match('/[\p{L}\p{N}\p{P}\p{S}]/u',$title))
        throw new DomainException('broadcast_title_invalid');
    return $title;
}
/** Original source-qualified creation identity is supplied by a trusted
 * adapter. Replays cannot create a second draft, even after it is edited. */
function achbotBroadcastCreateDraftLocked(mysqli $db,int $actor,int $primary,string $group,string $title,string $requestKey): int {
    achbotBroadcastRequireOperationsLocked($db,$actor,$primary);
    if ($requestKey==='') throw new DomainException('broadcast_creation_identity');
    $q=achbotProviderStatement($db,'SELECT id FROM users WHERE userid=? LIMIT 2 FOR UPDATE','i',[$actor]);
    $owners=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    if (count($owners)!==1) throw new DomainException('broadcast_creation_actor');
    $key=hash('sha256',achbotBroadcastSnapshotJson([$actor,$requestKey]));
    $existing=achbotProviderRow($db,'SELECT id FROM send_list WHERE draft_create_key=? FOR UPDATE','s',[$key]);
    if ($existing) return (int)$existing['id'];
    $title=achbotBroadcastTitle($title);
    $snapshot=achbotBroadcastSnapshot($db,$group,time(),true);
    if ($snapshot===null) throw new DomainException('broadcast_group_unavailable');
    achbotBroadcastQuery($db,"INSERT INTO send_list (type,title,text,target_group,state,audience_snapshot,delivery_purpose,draft_revision,draft_create_key)
        VALUES ('draft',?,'',?,0,?,'marketing',?,?)",[$title,$snapshot['kind']==='segment'?'segment':$group,
        achbotBroadcastSnapshotJson($snapshot),bin2hex(random_bytes(16)),$key]);
    $id=(int)$db->insert_id;
    if ($id<=0 || $db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_draft_insert_unconfirmed');
    return $id;
}
/** A saved draft owns title and the selected audience definition. Invalid
 * or archived named groups are never silently replaced with all users. */
function achbotBroadcastEditDraftLocked(mysqli $db,int $actor,int $primary,int $id,string $revision,?string $title=null,?string $group=null): void {
    $job=achbotBroadcastExpectedDraftLocked($db,$actor,$primary,$id,$revision);
    if ($title!==null) $job['title']=achbotBroadcastTitle($title);
    if ($group!==null) {
        $snapshot=achbotBroadcastSnapshot($db,$group,time(),true);
        if ($snapshot===null) throw new DomainException('broadcast_group_unavailable');
        $job['target_group']=$snapshot['kind']==='segment'?'segment':$group;
        $job['audience_snapshot']=achbotBroadcastSnapshotJson($snapshot);
    }
    achbotBroadcastQuery($db,'UPDATE send_list SET title=?,target_group=?,audience_snapshot=?,draft_revision=? WHERE id=? AND state=0',
        [$job['title'],$job['target_group'],$job['audience_snapshot'],bin2hex(random_bytes(16)),$id]);
    if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_draft_write');
}
/** Accept the exact supported original payload, not a Telegram update.
 * A forwarded message cannot carry our tracking button. */
function achbotBroadcastWriteContentLocked(mysqli $db,int $actor,int $primary,int $id,string $revision,array $payload): void {
    $job=achbotBroadcastExpectedDraftLocked($db,$actor,$primary,$id,$revision);
    $fields=achbotBroadcastContentFields($payload);
    $type=$fields['type'];
    achbotBroadcastQuery($db,"UPDATE send_list SET type=?,text=?,text_html=?,file_id=?,chat_id=?,message_id=?,
        tracking_seconds=?,attribution_seconds=?,draft_revision=?,copy_origin=? WHERE id=? AND state=0",[
        $type,$fields['text'],$fields['text_html'],$fields['file_id'],$fields['chat_id'],$fields['message_id'],
        $type==='forwardall'?null:$job['tracking_seconds'],$type==='forwardall'?null:$job['attribution_seconds'],bin2hex(random_bytes(16)),
        $fields['copy_origin'],$id]);
    if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_content_write_unconfirmed');
}

/** Title registration and the resulting message editor are one commit. */
function achbotBroadcastCreateDraft(mysqli $db,int $actor,int $primary,array $cached,string $group,string $title,$update): int {
    require_once __DIR__.'/../Admin/Access.php';
    require_once __DIR__.'/../Telegram/Conversation.php';
    $event=$update->update_id??null;
    if ((!in_array($group,['all','has','none','agents'],true) && !preg_match('/^seg_[1-9][0-9]*$/D',$group)) || ($cached['step']??null)!=='s2a_title_'.$group ||
        !is_int($event) || $event<=0 || !\AchBot\Telegram\Conversation\source($update,$actor,false)) return 0;
    $begun=false;
    try {
        $tx=achbotBroadcastQuery($db,'SELECT @@in_transaction AS active');
        $active=(int)$tx->fetch_assoc()['active'];$tx->free();
        if ($active!==0) return 0;
        if (!$db->begin_transaction()) throw new RuntimeException('broadcast_draft_begin');
        $begun=true;
        $row=\AchBot\Telegram\Conversation\lockEditor($db,$actor,$cached);
        if (\AchBot\Telegram\Conversation\editorOpeningGeneration($row)===null ||
            !\AchBot\Telegram\Conversation\editorAcceptsUpdate($row,$actor,$update) ||
            !achbotAdminCanLocked($db,$actor,$primary,'operations')) throw new DomainException('broadcast_draft_stale');
        $id=achbotBroadcastCreateDraftLocked($db,$actor,$primary,$group,$title,'telegram:message:'.$update->message->message_id.':update:'.$event);
        $draft=achbotBroadcastReadDraft($db,$id,true);
        if (!$draft) throw new DomainException('broadcast_draft_stale');
        $prompt=\AchBot\Telegram\Conversation\broadcastEditorPrompt($row);
        \AchBot\Telegram\Conversation\writeEditorLocked($db,$row,'s2a_msg_'.$id.'_'.achbotBroadcastDraftRevision($draft),
            achbotBroadcastNavigationTemp(achbotBroadcastNavigation($row),$event,time(),$prompt),$update);
        if (!$db->commit()) throw new RuntimeException('broadcast_draft_commit_unconfirmed');
        $begun=false;
        return $id;
    } catch (Throwable $error) {
        if ($begun) try {$db->rollback();} catch (Throwable $ignored) {}
        if (!($error instanceof DomainException)) error_log('achbot_broadcast_draft_unconfirmed actor='.$actor.' class='.get_class($error));
        return 0;
    }
}

/** Save content only against the exact draft editor revision. Consume the
 * editor and write the content in the same local transaction. */
function achbotBroadcastSubmitDraft(mysqli $db,int $actor,int $primary,array $cached,int $id,array $payload,$update): bool {
    require_once __DIR__.'/../Admin/Access.php';
    require_once __DIR__.'/../Telegram/Conversation.php';
    $step=(string)($cached['step']??'');
    if ($id<=0 || !preg_match('/^s2a_msg_'.$id.'_([a-f0-9]{16})$/D',$step,$m) ||
        !\AchBot\Telegram\Conversation\source($update,$actor,false)) return false;
    [$next,$temp]=achbotBroadcastNavigationDestination(achbotBroadcastNavigation($cached),$update);
    return \AchBot\Telegram\Conversation\transitionEditor($db,$actor,$cached,$next,$temp,
        static function(mysqli $db,array $row) use($actor,$primary,$id,$payload,$m): void {
            if (\AchBot\Telegram\Conversation\editorOpeningGeneration($row)===null)
                throw new DomainException('broadcast_submit_stale');
            achbotBroadcastRequireOperationsLocked($db,$actor,$primary);
            $job=achbotBroadcastReadDraft($db,$id,true);
            if (!$job) throw new DomainException('broadcast_submit_stale');
            achbotBroadcastWriteContentLocked($db,$actor,$primary,$id,$m[1],$payload);
        },$update)!==null;
}

function achbotBroadcastQueueActionLocked(mysqli $db,int $actor,int $primary,int $id,string $action,?string $input=null,?string $html=null,?string $replacement=null): array {
    $edit=$action==='edit';
    if ($id<=0 || !in_array($action,['pin','unpin','delete','edit'],true) ||
        ($edit && ($input===null || trim($input)==='' || $html===null))) throw new DomainException('broadcast_action_invalid');
    if ($replacement!==null && (!$edit || achbotBroadcastKnownMarkup($replacement)===null))
        throw new DomainException('broadcast_action_invalid');
    achbotBroadcastRequireOperationsLocked($db,$actor,$primary);
    $q=achbotBroadcastQuery($db,'SELECT type,state FROM send_list WHERE id=? FOR UPDATE',[$id]);
    $row=$q->fetch_assoc();$q->free();
    $status='created';$job=0;
    if (!$row || (int)$row['state']!==3) $status='missing';
    elseif (achbotBroadcastHistoryManagementBlocked($db,$id,$action)) $status='history_compacted';
    elseif ($edit && in_array($row['type'],['forwardall','copyall'],true)) $status='forwarded';
    elseif ($edit && mb_strlen($input,'UTF-8')>($row['type']==='text'?4096:1024)) $status='too_long';
    else {
        if ($action==='pin' || $action==='unpin') {
            $q=achbotBroadcastQuery($db,'SELECT COUNT(*) AS total, SUM(deleted=1) AS removed FROM bc_messages WHERE broadcast_id=?',[$id]);
            $counts=$q->fetch_assoc();$q->free();
            if ((int)$counts['total']>0 && (int)$counts['removed']>=(int)$counts['total']) $status='deleted';
        }
        if ($status==='created') {
            $q=achbotBroadcastQuery($db,'SELECT id FROM bc_jobs WHERE broadcast_id=? AND action=? AND state IN (1,2) LIMIT 1 FOR UPDATE',[$id,$action]);
            $existing=$q->fetch_assoc();$q->free();
            if ($existing) $status='active';
        }
        if ($status==='created') {
            achbotBroadcastQuery($db,'INSERT INTO bc_jobs (broadcast_id,action,new_text,new_html,replacement_markup,`offset`,state,created_at,updated_at)
                VALUES (?,?,?,?,?,0,1,NOW(),NOW())',[$id,$action,$edit?$input:null,$edit?$html:null,$replacement]);
            $job=(int)$db->insert_id;
            if ($job<=0 || $db->affected_rows!==1) throw new RuntimeException('broadcast_action_insert_unconfirmed');
            if ($edit)
                achbotBroadcastQuery($db,'UPDATE send_list SET text=?,text_html=? WHERE id=?',[$input,$html,$id]);
        }
    }
    return ['status'=>$status,'job'=>$job];
}

/**
 * Admit a single management job against the completed broadcast. Every
 * action uses the parent row as the admission lock. For edits, consume the
 * current editor and update the intended display text in that same commit.
 * Nothing is dispatched before commit, and a failed claim leaves no job.
 */
function achbotBroadcastQueueAction(mysqli $db,int $actor,int $primary,int $id,string $action,
    ?array $cached=null,$update=null,?string $input=null,?string $html=null): ?array {
    require_once __DIR__.'/../Admin/Access.php';
    require_once __DIR__.'/../Telegram/Conversation.php';
    $edit=$action==='edit';
    if ($id<=0 || !in_array($action,['pin','unpin','delete','edit'],true) ||
        !\AchBot\Telegram\Conversation\source($update,$actor,!$edit) ||
        ($edit && (!in_array($cached['step']??null,['bc_edit_'.$id,'bc_edit_'.$id.'_buy','bc_edit_'.$id.'_none'],true) || $input===null || trim($input)==='' || $html===null))) return null;
    $begun=false;
    try {
        $tx=achbotBroadcastQuery($db,'SELECT @@in_transaction AS active');
        $active=(int)$tx->fetch_assoc()['active'];$tx->free();
        if ($active!==0) return null;
        if (!$db->begin_transaction()) throw new RuntimeException('broadcast_action_begin');
        $begun=true;
        $editor=$edit?\AchBot\Telegram\Conversation\lockEditor($db,$actor,$cached):null;
        if ($editor!==null && (\AchBot\Telegram\Conversation\editorOpeningGeneration($editor)===null ||
            !\AchBot\Telegram\Conversation\editorAcceptsUpdate($editor,$actor,$update)))
            throw new DomainException('broadcast_editor_update_stale');
        // Replacement is explicitly selected before the input editor opens.
        // Freeze its exact markup for unknown historical messages only.
        $replacement=$edit?match($editor['step']) {
            'bc_edit_'.$id.'_buy'=>achbotBroadcastButtonMarkup(['type'=>'text'],(string)($GLOBALS['botUsername']??'')),
            'bc_edit_'.$id.'_none'=>'{"inline_keyboard":[]}',
            default=>null
        }:null;
        $result=achbotBroadcastQueueActionLocked($db,$actor,$primary,$id,$action,$input,$html,$replacement);
        $status=$result['status'];$job=$result['job'];
        if ($editor!==null && $status!=='too_long') {
            [$next,$temp]=achbotBroadcastNavigationDestination(achbotBroadcastNavigation($editor),$update);
            \AchBot\Telegram\Conversation\writeEditorLocked($db,$editor,$next,$temp,$update);
        }
        if (!$db->commit()) throw new RuntimeException('broadcast_action_commit_unconfirmed');
        $begun=false;
        return ['status'=>$status,'job'=>$job];
    } catch (Throwable $error) {
        if ($begun) try {$db->rollback();} catch (Throwable $ignored) {}
        if (!($error instanceof DomainException))
            error_log('achbot_broadcast_action_unconfirmed broadcast_id='.$id.' class='.get_class($error));
        return null;
    }
}

function achbotBroadcastRecordAck(mysqli $db,int $id,int $uid,int $messageId,?string $markup=null): void {
    if ($id<=0 || $uid<=0 || $messageId<=0)
        throw new InvalidArgumentException('broadcast_ack_identity_invalid');
    achbotBroadcastQuery($db,"INSERT INTO bc_messages(broadcast_id,userid,message_id,reply_markup)
        VALUES (?,?,?,?)",[$id,$uid,$messageId,$markup]);
    if ($db->affected_rows!==1 || $db->warning_count!==0)
        throw new RuntimeException('broadcast_ack_write_unconfirmed');
}


/** Only explicit blocked-user evidence may mark the ordinary user step.
 * Preserve protected in-progress admin workflows and intentional bans. */
function achbotBroadcastMarkBlocked(mysqli $db,int $uid): void {
    achbotBroadcastQuery($db,"UPDATE users SET step='Bot_Blocked'
        WHERE userid=? AND (step IS NULL OR
            (step NOT IN ('banned','Bot_Blocked')
            AND step NOT LIKE 'achbotDirectGift%' AND step NOT LIKE 'achbotExempt:%'))",[$uid]);
}
