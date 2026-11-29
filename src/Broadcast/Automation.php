<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Storage.php';
require_once __DIR__.'/../Admin/Access.php';

/** All inputs are typed domain values. Intervals are elapsed seconds, not
 * a second Cron engine; wall-clock authoring converts Tehran to UTC once. */
function achbotAutomationConfig(array $input): array {
    achbotAudienceFields($input,['mode','start_at','period_seconds','grace_seconds','cooldown_seconds']);
    if (!in_array($input['mode'],['schedule','condition'],true)) throw new InvalidArgumentException('automation_mode');
    $out=['mode'=>$input['mode']];
    foreach (['start_at','period_seconds','grace_seconds','cooldown_seconds'] as $k)
        $out[$k]=achbotAudienceInt($input[$k],$k==='start_at'?1:0);
    if (($out['mode']==='schedule' && $out['cooldown_seconds']!==0) ||
        ($out['mode']==='condition' && ($out['period_seconds']!==0 || $out['grace_seconds']!==0)) ||
        $out['start_at']>PHP_INT_MAX-max(60,$out['period_seconds'],$out['grace_seconds'],$out['cooldown_seconds']))
        throw new InvalidArgumentException('automation_config');
    return $out;
}
function achbotAutomationActor(mysqli $db,int $actor,int $primary,bool $locked): ?int {
    $complete=false;
    $role=achbotAdminLevel($actor,$db,$primary,$locked,false,$complete);
    if (!$complete) throw new RuntimeException('automation_role_unconfirmed');
    if (!achbotAdminLevelCan($role,'operations')) return null;
    $q=achbotProviderStatement($db,'SELECT id FROM users WHERE userid=? AND (step IS NULL OR step<>\'banned\') LIMIT 2'.
        ($locked?' FOR UPDATE':''),'i',[$actor]);
    $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    return count($rows)===1?(int)$rows[0]['id']:null;
}
function achbotAutomationFacts(mysqli $db,int $actor,int $primary,int $draft,array $config,int $now,bool $locked): array {
    $config=achbotAutomationConfig($config);
    $owner=achbotAutomationActor($db,$actor,$primary,$locked);
    if ($owner===null) throw new DomainException('automation_denied');
    $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? AND state=0'.($locked?' FOR UPDATE':''),'i',[$draft]);
    if (!$job || $job['type']==='draft' || $job['delivery_purpose']!=='marketing' ||
        ($job['type']!=='forwardall' && $job['text_html']===null))
        throw new DomainException('automation_template_unavailable');
    if ($job['automation_draft_config']!==null &&
        achbotAutomationConfig(json_decode($job['automation_draft_config'],true,32,JSON_THROW_ON_ERROR))!==$config)
        throw new DomainException('automation_draft_changed');
    $snapshot=achbotBroadcastDraftSnapshot($job);
    if ($snapshot===null) throw new DomainException('automation_template_preview_required');
    $current=achbotBroadcastSnapshot($db,achbotBroadcastSnapshotGroup($snapshot),$now,$locked);
    if ($current!==$snapshot) throw new DomainException('automation_audience_changed');
    $template=achbotBroadcastConfirmToken($job,$snapshot,$actor);
    $token=substr(hash('sha256',achbotBroadcastSnapshotJson([$template,$owner,$config])),0,24);
    [$where,$params]=achbotAudienceCompile($snapshot['definition'],$now);
    $count=$locked?null:(int)achbotProviderRow($db,'SELECT COUNT(*) AS n FROM users u WHERE ('.$where.') AND '.
        achbotBroadcastRecipientPredicate('marketing'),str_repeat('i',count($params)),$params)['n'];
    return ['token'=>$token,'template_token'=>$template,'owner'=>$owner,'config'=>$config,'count'=>$count,'snapshot'=>$snapshot];
}
function achbotAutomationPreview(mysqli $db,int $actor,int $primary,int $draft,array $config,int $now): array {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
        !$db->begin_transaction()) throw new RuntimeException('automation_preview_begin');
    try {
        $facts=achbotAutomationFacts($db,$actor,$primary,$draft,$config,$now,false);
        if (!$db->commit()) throw new RuntimeException('automation_preview_commit');
        return $facts;
    } catch (Throwable $e) {$db->rollback();throw $e;}
}
/** Consume the reviewed content draft into a non-sendable template. Future
 * occurrences never mutate it; a different content/scope needs review. */
function achbotAutomationConfirmLocked(mysqli $db,int $actor,int $primary,int $draft,array $config,string $token,int $now): int {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1)
        throw new LogicException('automation_transaction_required');
    $f=achbotAutomationFacts($db,$actor,$primary,$draft,$config,$now,true);$c=$f['config'];
    if (!hash_equals($f['token'],$token)) throw new DomainException('automation_preview_stale');
    achbotBroadcastQuery($db,"INSERT INTO broadcast_automations(template_job_id,actor,actor_row_id,revision,approval_token,mode,
        start_at,period_seconds,grace_seconds,cooldown_seconds,next_due)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)",[$draft,$actor,$f['owner'],bin2hex(random_bytes(16)),$f['token'],$c['mode'],
        $c['start_at'],$c['period_seconds'],$c['grace_seconds'],$c['cooldown_seconds'],$c['start_at']]);
    $id=(int)$db->insert_id;
    if ($id<=0 || $db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('automation_insert');
    achbotBroadcastQuery($db,'UPDATE send_list SET state=5 WHERE id=? AND state=0',[$draft]);
    if ($db->affected_rows!==1) throw new RuntimeException('automation_template_claim');
    return $id;
}
function achbotAutomationConfirm(mysqli $db,int $actor,int $primary,int $draft,array $config,string $token,int $now): int {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
        !$db->begin_transaction()) throw new RuntimeException('automation_confirm_begin');
    try {
        $id=achbotAutomationConfirmLocked($db,$actor,$primary,$draft,$config,$token,$now);
        if (!$db->commit()) throw new RuntimeException('automation_confirm_commit');
        return $id;
    } catch (Throwable $e) {$db->rollback();throw $e;}
}
function achbotAutomationTemplate(mysqli $db,array $rule,int $now): ?array {
    $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? AND state=5 FOR UPDATE','i',[(int)$rule['template_job_id']]);
    if (!$job) return null;
    $snapshot=achbotBroadcastDraftSnapshot($job);
    if ($snapshot===null || $job['delivery_purpose']!=='marketing') return null;
    $c=achbotAutomationConfig(['mode'=>$rule['mode'],'start_at'=>(int)$rule['start_at'],
        'period_seconds'=>(int)$rule['period_seconds'],'grace_seconds'=>(int)$rule['grace_seconds'],
        'cooldown_seconds'=>(int)$rule['cooldown_seconds']]);
    $template=achbotBroadcastConfirmToken($job,$snapshot,(int)$rule['actor']);
    if (!hash_equals($rule['approval_token'],substr(hash('sha256',achbotBroadcastSnapshotJson(
        [$template,(int)$rule['actor_row_id'],$c])),0,24))) return null;
    $current=achbotBroadcastSnapshot($db,achbotBroadcastSnapshotGroup($snapshot),$now,true);
    return $current===$snapshot?$job:null;
}
/** Future-only pause/resume, not cancellation of an admitted send. */
function achbotAutomationStateLocked(mysqli $db,int $actor,int $primary,int $id,string $revision,string $action,int $now): void {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1 ||
        achbotAutomationActor($db,$actor,$primary,true)===null) throw new DomainException('automation_denied');
    $rule=achbotProviderRow($db,'SELECT * FROM broadcast_automations WHERE id=? FOR UPDATE','i',[$id]);
    $state=$rule['state']??null;
    $next=match($action) {
        'pause'=>$state==='active'?'paused':null,
        'resume'=>$state==='paused'?'active':null,
        'end'=>in_array($state,['active','paused','review'],true)?'ended':null,
        'archive'=>in_array($state,['finished','ended'],true)?'archived':null,
        default=>null
    };
    if (!$rule || !hash_equals($rule['revision'],$revision) || $next===null)
        throw new DomainException('automation_state_stale');
    if ($action==='resume' && (achbotAutomationTemplate($db,$rule,$now)===null ||
        achbotAutomationActor($db,(int)$rule['actor'],$primary,true)!==(int)$rule['actor_row_id']))
        throw new DomainException('automation_review_required');
    $due=in_array($next,['ended','archived'],true)?null:(int)$rule['next_due'];
    achbotBroadcastQuery($db,'UPDATE broadcast_automations SET state=?,next_due=?,revision=?,reason=NULL,updated_at=UTC_TIMESTAMP(6) WHERE id=?',
        [$next,$due,bin2hex(random_bytes(16)),$id]);
    if ($db->affected_rows!==1) throw new RuntimeException('automation_state_write');
}
/** Unknown business facts never create a false -> true episode. Keep a
 * previous true episode during uncertainty, but do not dispatch to UNKNOWN.
 * Cooldown facts survive a false observation and terminal job cleanup. */
function achbotAutomationObserveLocked(mysqli $db,int $id,array $snapshot,int $now,int $cooldown): void {
    [$where,$params]=achbotAudienceCompile($snapshot['definition'],$now);
    $allowed=achbotBroadcastRecipientPredicate('marketing');
    achbotBroadcastQuery($db,'UPDATE broadcast_automation_members m LEFT JOIN users u
        ON u.id=m.user_row_id AND u.userid=m.userid
        SET m.eligible=0,m.sent_in_episode=0 WHERE m.automation_id=? AND m.eligible=1
        AND (u.id IS NULL OR NOT COALESCE(('.$allowed.'),0) OR ('.$where.') IS FALSE)',[$id,...$params]);
    // An externally replaced row is no longer the same recipient.
    achbotBroadcastQuery($db,'DELETE m FROM broadcast_automation_members m JOIN users u ON u.id=m.user_row_id
        WHERE m.automation_id=? AND m.userid<>u.userid',[$id]);
    achbotBroadcastQuery($db,'INSERT INTO broadcast_automation_members(automation_id,user_row_id,userid)
        SELECT ?,u.id,u.userid FROM users u WHERE ('.$where.') AND '.$allowed.'
        ON DUPLICATE KEY UPDATE eligible=1',[$id,...$params]);
    if ($db->warning_count!==0) throw new RuntimeException('automation_membership_warning');
    achbotBroadcastQuery($db,'DELETE FROM broadcast_automation_members WHERE automation_id=? AND eligible=0
        AND (last_admitted_at IS NULL OR ?=0 OR last_admitted_at<=?)',[$id,$cooldown,$now-$cooldown]);
}
function achbotAutomationOccurrenceLocked(mysqli $db,array $rule,array $job,int $slot,int $now): ?int {
    $id=(int)$rule['id'];$condition=$rule['mode']==='condition';$cooldown=(int)$rule['cooldown_seconds'];
    $snapshot=achbotBroadcastDraftSnapshot($job);
    if ($condition) {
        achbotAutomationObserveLocked($db,$id,$snapshot,$now,$cooldown);
        [$where,$params]=achbotAudienceCompile($snapshot['definition'],$now);
        if (!achbotProviderRow($db,'SELECT m.user_row_id FROM broadcast_automation_members m JOIN users u ON u.id=m.user_row_id AND u.userid=m.userid
            WHERE m.automation_id=? AND m.eligible=1 AND (m.sent_in_episode=0 OR ?>0)
            AND (m.last_admitted_at IS NULL OR ?=0 OR m.last_admitted_at<=?) AND ('.$where.') AND '.
            achbotBroadcastRecipientPredicate('marketing').' LIMIT 1',str_repeat('i',4+count($params)),[$id,$cooldown,$cooldown,$now-$cooldown,...$params]))
            return null;
    }
    achbotBroadcastQuery($db,"INSERT INTO send_list(type,title,text,text_html,chat_id,message_id,file_id,state,target_group,
        audience_snapshot,audience_frozen_at,confirmed_by,delivery_purpose,automation_id,occurrence_at,automation_actor_row_id,tracking_seconds,attribution_seconds)
        VALUES (?,?,?,?,?,?,?,1,?,?,UTC_TIMESTAMP(6),?,'marketing',?,?,?,?,?)",[
        $job['type'],$job['title'],$job['text'],$job['text_html'],$job['chat_id'],$job['message_id'],$job['file_id'],
        $job['target_group'],$job['audience_snapshot'],(int)$rule['actor'],$id,$slot,(int)$rule['actor_row_id'],$job['tracking_seconds'],$job['attribution_seconds']]);
    $dispatch=(int)$db->insert_id;
    if ($dispatch<=0 || $db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('automation_occurrence_insert');
    $n=achbotBroadcastFreezeRecipientsLocked($db,$dispatch,$snapshot,'marketing',$now,$condition?$id:null,$cooldown);
    if ($condition) {
        achbotBroadcastQuery($db,'UPDATE broadcast_automation_members m JOIN broadcast_recipients r
            ON r.broadcast_id=? AND r.user_row_id=m.user_row_id AND r.userid=m.userid
            SET m.sent_in_episode=1,m.last_admitted_at=? WHERE m.automation_id=?',[$dispatch,$now,$id]);
        if ($db->affected_rows!==$n || $n===0) throw new RuntimeException('automation_episode_commit');
    }
    return $dispatch;
}
/** Latest due recurring slot only, never replay accumulated missed slots.
 * A once-only rule finishes even if the only slot has expired. */
function achbotAutomationDue(array $rule,int $now): array {
    $due=(int)$rule['next_due'];$period=(int)$rule['period_seconds'];
    if ($due<=0 || $due>$now) throw new InvalidArgumentException('automation_not_due');
    if ($rule['mode']==='condition') {
        if ($now>PHP_INT_MAX-60) throw new OverflowException('automation_next_due');
        return ['slot'=>$due,'next'=>$now+60,'skipped'=>0,'send'=>true];
    }
    $missed=$period>0?intdiv($now-$due,$period):0;
    $slot=$due+$missed*$period;$send=$now-$slot<=(int)$rule['grace_seconds'];
    if ($period>PHP_INT_MAX-$slot) throw new OverflowException('automation_next_due');
    return ['slot'=>$slot,'next'=>$period>0?$slot+$period:null,'skipped'=>$missed+($send?0:1),'send'=>$send];
}
/** Called only by the existing Cron broadcast worker, before queue take.
 * Rule row, occurrence identity, frozen recipients and episode checkpoint
 * share one transaction. Restart before commit has no effect; after commit
 * next_due has advanced and the existing queue owns delivery. */
function achbotAutomationSlice(mysqli $db,int $primary,int $now): bool {
    $pick=achbotProviderRow($db,"SELECT id,actor FROM broadcast_automations WHERE state='active' AND next_due<=?
        ORDER BY next_due,id LIMIT 1",'i',[$now]);
    if (!$pick) return false;
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
        !$db->begin_transaction()) throw new RuntimeException('automation_slice_begin');
    try {
        $actor=(int)$pick['actor'];$owner=achbotAutomationActor($db,$actor,$primary,true);
        $rule=achbotProviderRow($db,"SELECT * FROM broadcast_automations WHERE id=? AND state='active' AND next_due<=? FOR UPDATE",
            'ii',[(int)$pick['id'],$now]);
        if (!$rule) {$db->rollback();return false;}
        if ((int)$rule['actor']!==$actor || $owner!==(int)$rule['actor_row_id'] ||
            ($job=achbotAutomationTemplate($db,$rule,$now))===null) {
            achbotBroadcastQuery($db,"UPDATE broadcast_automations SET state='review',reason=?,revision=?,updated_at=UTC_TIMESTAMP(6) WHERE id=?",
                [$owner!==(int)$rule['actor_row_id']?'authorization_changed':'definition_changed',bin2hex(random_bytes(16)),(int)$rule['id']]);
        } else {
            $due=achbotAutomationDue($rule,$now);
            if ($due['send']) achbotAutomationOccurrenceLocked($db,$rule,$job,$due['slot'],$now);
            achbotBroadcastQuery($db,'UPDATE broadcast_automations SET next_due=?,state=?,skipped_occurrences=skipped_occurrences+?,
                updated_at=UTC_TIMESTAMP(6) WHERE id=?',[$due['next'],$due['next']===null?'finished':'active',$due['skipped'],(int)$rule['id']]);
        }
        if ($db->affected_rows!==1 || $db->warning_count!==0 || !$db->commit()) throw new RuntimeException('automation_slice_commit');
        return true;
    } catch (Throwable $e) {$db->rollback();throw $e;}
}

/** The content draft owns its editable delivery definition. A compact
 * revision binds each editor action to exactly the content/config it saw. */
function achbotAutomationDraftRevision(array $job): string {
    return substr(hash('sha256',achbotBroadcastSnapshotJson([
        achbotBroadcastConfirmToken($job,achbotBroadcastDraftSnapshot($job)??[],0),
        $job['automation_draft_config']??null
    ])),0,16);
}
function achbotAutomationReadDraft(mysqli $db,int $id,bool $locked=false): ?array {
    return achbotProviderRow($db,"SELECT * FROM send_list WHERE id=? AND state=0 AND type<>'draft' AND delivery_purpose='marketing'".
        ($locked?' FOR UPDATE':''),'i',[$id]);
}
function achbotAutomationDraftConfig(array $job): ?array {
    return $job['automation_draft_config']===null?null:json_decode($job['automation_draft_config'],true,32,JSON_THROW_ON_ERROR);
}
function achbotAutomationSaveDraftLocked(mysqli $db,int $actor,int $primary,int $id,string $revision,?array $config): void {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1 ||
        achbotAutomationActor($db,$actor,$primary,true)===null) throw new DomainException('automation_denied');
    $job=achbotAutomationReadDraft($db,$id,true);
    if (!$job || !hash_equals(achbotAutomationDraftRevision($job),$revision)) throw new DomainException('automation_draft_stale');
    // A not-yet-entered date may be 0 in a draft, never in confirmation.
    if ($config===null) {}
    elseif (($config['start_at']??null)===0 && ($config['mode']??null)==='schedule') {
        $config['start_at']=1;$config=achbotAutomationConfig($config);$config['start_at']=0;
    } else $config=achbotAutomationConfig($config);
    achbotBroadcastQuery($db,'UPDATE send_list SET automation_draft_config=? WHERE id=? AND state=0',
        [$config===null?null:achbotBroadcastSnapshotJson($config),$id]);
    if ($db->warning_count!==0) throw new RuntimeException('automation_draft_warning');
}
function achbotAutomationRuleConfig(array $rule): array {
    return achbotAutomationConfig(['mode'=>$rule['mode'],'start_at'=>(int)$rule['start_at'],
        'period_seconds'=>(int)$rule['period_seconds'],'grace_seconds'=>(int)$rule['grace_seconds'],
        'cooldown_seconds'=>(int)$rule['cooldown_seconds']]);
}
/** Fresh review of an existing paused/review rule; use the same stable rule
 * and next due/episode checkpoints. Earlier occurrence snapshots are immutable. */
function achbotAutomationReviewFacts(mysqli $db,int $actor,int $primary,int $id,int $now,bool $locked): array {
    $owner=achbotAutomationActor($db,$actor,$primary,$locked);
    if ($owner===null) throw new DomainException('automation_denied');
    $rule=achbotProviderRow($db,"SELECT * FROM broadcast_automations WHERE id=? AND state IN ('paused','review')".
        ($locked?' FOR UPDATE':''),'i',[$id]);
    if (!$rule) throw new DomainException('automation_state_stale');
    $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? AND state=5'.($locked?' FOR UPDATE':''),'i',[(int)$rule['template_job_id']]);
    $snapshot=$job?achbotBroadcastDraftSnapshot($job):null;
    if (!$snapshot || $job['delivery_purpose']!=='marketing') throw new DomainException('automation_template_unavailable');
    $current=achbotBroadcastSnapshot($db,achbotBroadcastSnapshotGroup($snapshot),$now,$locked);
    if (!$current) throw new DomainException('automation_audience_changed');
    $config=achbotAutomationRuleConfig($rule);
    $template=achbotBroadcastConfirmToken($job,$current,$actor);
    $approval=substr(hash('sha256',achbotBroadcastSnapshotJson([$template,$owner,$config])),0,24);
    $token=substr(hash('sha256',achbotBroadcastSnapshotJson([$id,$rule['revision'],$approval])),0,24);
    [$where,$params]=achbotAudienceCompile($current['definition'],$now);
    $count=$locked?null:(int)achbotProviderRow($db,'SELECT COUNT(*) AS n FROM users u WHERE ('.$where.') AND '.
        achbotBroadcastRecipientPredicate('marketing'),str_repeat('i',count($params)),$params)['n'];
    return ['rule'=>$rule,'job'=>$job,'snapshot'=>$current,'config'=>$config,'token'=>$token,'approval'=>$approval,'owner'=>$owner,'count'=>$count];
}
function achbotAutomationReapproveLocked(mysqli $db,int $actor,int $primary,int $id,string $token,int $now): void {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1) throw new LogicException('automation_transaction_required');
    $f=achbotAutomationReviewFacts($db,$actor,$primary,$id,$now,true);
    if (!hash_equals($f['token'],$token)) throw new DomainException('automation_preview_stale');
    achbotBroadcastQuery($db,'UPDATE send_list SET audience_snapshot=? WHERE id=? AND state=5',
        [achbotBroadcastSnapshotJson($f['snapshot']),(int)$f['job']['id']]);
    if ($db->warning_count!==0) throw new RuntimeException('automation_review_template');
    achbotBroadcastQuery($db,"UPDATE broadcast_automations SET actor=?,actor_row_id=?,approval_token=?,revision=?,state='active',reason=NULL,
        updated_at=UTC_TIMESTAMP(6) WHERE id=?",[$actor,$f['owner'],$f['approval'],bin2hex(random_bytes(16)),$id]);
    if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('automation_review_write');
}
