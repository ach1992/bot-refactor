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
    // A staged edit and Cron serialize through the stable rule row first.
    $initial=achbotBroadcastReadDraft($db,$draft);
    $rule=null;
    if ($initial && $initial['edit_automation_id']!==null) {
        $rule=achbotProviderRow($db,"SELECT * FROM broadcast_automations WHERE id=? AND state IN ('active','paused','review')".
            ($locked?' FOR UPDATE':''),'i',[(int)$initial['edit_automation_id']]);
        if (!$rule || ($rule['campaign_id']??null)!==null) throw new DomainException('automation_state_stale');
    }
    $job=achbotBroadcastReadDraft($db,$draft,$locked);
    if (!$job || $job['edit_automation_id']!==($initial['edit_automation_id']??null) ||
        $job['type']==='draft' || !in_array($job['delivery_purpose'],['marketing','service'],true) ||
        ($job['type']!=='forwardall' && $job['text_html']===null) ||
        ($rule!==null && $job['automation_draft_config']===null))
        throw new DomainException('automation_template_unavailable');
    if ($job['automation_draft_config']!==null &&
        achbotAutomationDraftConfig($job)!==$config)
        throw new DomainException('automation_draft_changed');
    $snapshot=achbotBroadcastDraftSnapshot($job);
    if ($snapshot===null) throw new DomainException('automation_template_preview_required');
    $current=achbotBroadcastSnapshot($db,achbotBroadcastSnapshotGroup($snapshot),$now,$locked);
    if ($current!==$snapshot) throw new DomainException('automation_audience_changed');
    if ($rule!==null) achbotAutomationEditedDue($db,$rule,$config,$now);
    $template=achbotBroadcastConfirmToken($job,$snapshot,$actor);
    $approval=substr(hash('sha256',achbotBroadcastSnapshotJson([$template,$owner,$config])),0,24);
    $token=$rule===null?$approval:substr(hash('sha256',achbotBroadcastSnapshotJson([
        $approval,(int)$rule['id'],$rule['revision']
    ])),0,24);
    $count=$locked?null:achbotAudienceCountWhere($db,$snapshot['definition'],$now,achbotBroadcastAudienceQuery($job['delivery_purpose'],$now));
    return ['token'=>$token,'template_token'=>$template,'owner'=>$owner,'config'=>$config,'count'=>$count,'snapshot'=>$snapshot,'job'=>$job,'rule'=>$rule];
}
/** Consume the reviewed content draft into a non-sendable template. Future
 * occurrences never mutate it; a different content/scope needs review. */
function achbotAutomationConfirmLocked(mysqli $db,int $actor,int $primary,int $draft,array $config,string $token,int $now): int {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1)
        throw new LogicException('automation_transaction_required');
    $f=achbotAutomationFacts($db,$actor,$primary,$draft,$config,$now,true);$c=$f['config'];
    if (!hash_equals($f['token'],$token)) throw new DomainException('automation_preview_stale');
    if ($f['rule']!==null) return achbotAutomationApplyEditLocked($db,$actor,$f,$now);
    return achbotAutomationInsertLocked($db,$actor,$f['owner'],$draft,$c,$f['token']);
}
/** One automation owner for reviewed independent and campaign-linked templates.
 * The campaign owner locks and validates its parent and exact stage first. */
function achbotAutomationInsertLocked(mysqli $db,int $actor,int $owner,int $draft,array $c,string $approval,?array $stage=null): int {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1)
        throw new LogicException('automation_transaction_required');
    $c=achbotAutomationConfig($c);
    achbotBroadcastQuery($db,"INSERT INTO broadcast_automations(template_job_id,actor,actor_row_id,revision,approval_token,mode,
        start_at,period_seconds,grace_seconds,cooldown_seconds,next_due,campaign_id,campaign_stage_key,campaign_stage_position)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",[$draft,$actor,$owner,bin2hex(random_bytes(16)),$approval,$c['mode'],
        $c['start_at'],$c['period_seconds'],$c['grace_seconds'],$c['cooldown_seconds'],$c['start_at'],
        $stage['campaign_id']??null,$stage['key']??null,$stage['position']??null]);
    $id=(int)$db->insert_id;
    if ($id<=0 || $db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('automation_insert');
    achbotBroadcastQuery($db,'UPDATE send_list SET state=5 WHERE id=? AND state=0',[$draft]);
    if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('automation_template_claim');
    return $id;
}
/** When timing changes, align a new future slot to the reviewed schedule.
 * Never replay an already admitted slot or an old missed window. Changing
 * only content/audience/windows keeps the live due and episode checkpoint. */
function achbotAutomationEditedDue(mysqli $db,array $rule,array $config,int $now): int {
    $old=achbotAutomationRuleConfig($rule);
    if ($old['mode']===$config['mode'] && $old['start_at']===$config['start_at'] &&
        $old['period_seconds']===$config['period_seconds']) return (int)$rule['next_due'];
    $last=(int)achbotProviderRow($db,'SELECT COALESCE(MAX(occurrence_at),0) AS last_slot FROM send_list WHERE automation_id=?','i',[(int)$rule['id']])['last_slot'];
    if ($last===PHP_INT_MAX) throw new DomainException('automation_no_future_slot');
    $minimum=max($now,$last+1);$start=$config['start_at'];$period=$config['period_seconds'];
    if ($config['mode']==='condition') return max($minimum,$start);
    if ($start>=$minimum) return $start;
    if ($period===0) throw new DomainException('automation_no_future_slot');
    $delta=$minimum-$start;
    $steps=intdiv($delta,$period)+($delta%$period===0?0:1);
    if ($steps>intdiv(PHP_INT_MAX-$start,$period)) throw new DomainException('automation_no_future_slot');
    return $start+$steps*$period;
}
/** Apply a reviewed stage to the existing effective template. All admitted
 * occurrences own their copied content, scope and tracking evidence. Keep
 * the rule identity and membership history; paused rules remain paused. */
function achbotAutomationApplyEditLocked(mysqli $db,int $actor,array $facts,int $now): int {
    $rule=$facts['rule'];$draft=$facts['job'];$config=$facts['config'];
    $id=(int)$rule['id'];$templateId=(int)$rule['template_job_id'];
    $next=achbotAutomationEditedDue($db,$rule,$config,$now);
    $template=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? AND state=5 FOR UPDATE','i',[$templateId]);
    if (!$template) throw new DomainException('automation_template_unavailable');
    $job=$draft;$job['id']=$templateId;$job['edit_automation_id']=null;
    $job['audience_snapshot']=achbotBroadcastSnapshotJson($facts['snapshot']);
    $job['automation_draft_config']=achbotAutomationStoredConfig($config,achbotAutomationStartOnActivation($draft));
    $approval=substr(hash('sha256',achbotBroadcastSnapshotJson([
        achbotBroadcastConfirmToken($job,$facts['snapshot'],$actor),$facts['owner'],$config
    ])),0,24);
    achbotBroadcastQuery($db,'UPDATE send_list SET type=?,title=?,text=?,text_html=?,file_id=?,chat_id=?,message_id=?,
        target_group=?,audience_snapshot=?,delivery_purpose=?,tracking_seconds=?,attribution_seconds=?,automation_draft_config=?,draft_revision=?,button_definition=?,copy_origin=?
        WHERE id=? AND state=5',[
        $job['type'],$job['title'],$job['text'],$job['text_html'],$job['file_id'],$job['chat_id'],$job['message_id'],
        $job['target_group'],$job['audience_snapshot'],$job['delivery_purpose'],$job['tracking_seconds'],$job['attribution_seconds'],
        $job['automation_draft_config'],$job['draft_revision'],$job['button_definition'],$job['copy_origin'],$templateId]);
    if ($db->warning_count!==0) throw new RuntimeException('automation_edit_template');
    achbotBroadcastQuery($db,'UPDATE broadcast_automations SET actor=?,actor_row_id=?,revision=?,approval_token=?,mode=?,
        start_at=?,period_seconds=?,grace_seconds=?,cooldown_seconds=?,next_due=?,state=?,reason=NULL,updated_at=UTC_TIMESTAMP(6)
        WHERE id=?',[$actor,$facts['owner'],bin2hex(random_bytes(16)),$approval,$config['mode'],$config['start_at'],
        $config['period_seconds'],$config['grace_seconds'],$config['cooldown_seconds'],$next,$rule['state']==='active'?'active':'paused',$id]);
    if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('automation_edit_rule');
    // The stage is consumed, never a dispatch, and has no recipient or
    // financial evidence. Its rule's effective template remains the owner.
    achbotBroadcastQuery($db,'DELETE FROM send_list WHERE id=? AND state=0 AND edit_automation_id=?',[(int)$draft['id'],$id]);
    if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('automation_edit_consume');
    return $id;
}

function achbotAutomationTemplate(mysqli $db,array $rule,int $now,?array $campaign=null): ?array {
    $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? AND state=5 FOR UPDATE','i',[(int)$rule['template_job_id']]);
    if (!$job) return null;
    $snapshot=achbotBroadcastDraftSnapshot($job);
    if ($snapshot===null || !in_array($job['delivery_purpose'],['marketing','service'],true)) return null;
    $c=achbotAutomationConfig(['mode'=>$rule['mode'],'start_at'=>(int)$rule['start_at'],
        'period_seconds'=>(int)$rule['period_seconds'],'grace_seconds'=>(int)$rule['grace_seconds'],
        'cooldown_seconds'=>(int)$rule['cooldown_seconds']]);
    $template=achbotBroadcastConfirmToken($job,$snapshot,(int)$rule['actor']);
    if (!hash_equals($rule['approval_token'],substr(hash('sha256',achbotBroadcastSnapshotJson(
        [$template,(int)$rule['actor_row_id'],$c])),0,24))) return null;
    if (($rule['campaign_id']??null)!==null) {
        require_once __DIR__.'/CampaignStages.php';
        return achbotCampaignStageTemplateCurrent($db,$rule,$job,$snapshot,$campaign,$now)?$job:null;
    }
    if ($snapshot['kind']==='campaign_stage') return null;
    $current=achbotBroadcastSnapshot($db,achbotBroadcastSnapshotGroup($snapshot),$now,true);
    return $current===$snapshot?$job:null;
}
/** Future-only pause/resume, not cancellation of an admitted send. */
function achbotAutomationStateLocked(mysqli $db,int $actor,int $primary,int $id,string $revision,string $action,int $now): void {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1 ||
        achbotAutomationActor($db,$actor,$primary,true)===null) throw new DomainException('automation_denied');
    $before=achbotProviderRow($db,'SELECT campaign_id FROM broadcast_automations WHERE id=?','i',[$id]);
    $campaign=null;
    if (($before['campaign_id']??null)!==null) {
        require_once __DIR__.'/CampaignStages.php';
        $campaign=achbotPromotionAdminRule($db,(int)$before['campaign_id'],'campaign',true);
        if (!$campaign) throw new DomainException('automation_state_stale');
    }
    $rule=achbotProviderRow($db,'SELECT * FROM broadcast_automations WHERE id=? FOR UPDATE','i',[$id]);
    if (!$rule || $rule['campaign_id']!==($before['campaign_id']??null)) throw new DomainException('automation_state_stale');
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
    if ($action==='resume' && (achbotAutomationTemplate($db,$rule,$now,$campaign)===null ||
        achbotAutomationActor($db,(int)$rule['actor'],$primary,true)!==(int)$rule['actor_row_id']))
        throw new DomainException('automation_review_required');
    $due=in_array($next,['ended','archived'],true)?null:(int)$rule['next_due'];
    // Archiving a linked terminal stage must preserve its lifecycle reason,
    // particularly removal from the current editable/copyable journey.
    $reason=$next==='archived' && $campaign!==null?$rule['reason']:null;
    achbotBroadcastQuery($db,'UPDATE broadcast_automations SET state=?,next_due=?,revision=?,reason=?,updated_at=UTC_TIMESTAMP(6) WHERE id=?',
        [$next,$due,bin2hex(random_bytes(16)),$reason,$id]);
    if ($db->affected_rows!==1) throw new RuntimeException('automation_state_write');
}
/** Unknown business facts never create a false -> true episode. Keep a
 * previous true episode during uncertainty, but do not dispatch to UNKNOWN.
 * Cooldown facts survive a false observation and terminal job cleanup. */
function achbotAutomationObserveLocked(mysqli $db,int $id,array $snapshot,string $purpose,int $now,int $cooldown): void {
    $definition=$snapshot['definition'];
    $plan=achbotAudienceExecutionPlan($definition,$now,false,1);
    $allowed=achbotBroadcastRecipientPredicate($purpose);
    $reset='UPDATE broadcast_automation_members m LEFT JOIN users u ON u.id=m.user_row_id AND u.userid=m.userid
        SET m.eligible=0,m.sent_in_episode=0 WHERE m.automation_id=? AND m.eligible=1';
    $insert='INSERT INTO broadcast_automation_members(automation_id,user_row_id,userid) SELECT ?,u.id,u.userid FROM users u WHERE ';
    if (isset($plan['compiled'])) {
        [$where,$params]=$plan['compiled'];
        achbotBroadcastQuery($db,$reset.' AND (u.id IS NULL OR NOT COALESCE(('.$allowed.'),0) OR ('.$where.') IS FALSE)',[$id,...$params]);
    } else achbotBroadcastQuery($db,$reset.' AND (u.id IS NULL OR NOT COALESCE(('.$allowed.'),0))',[$id]);
    // An externally replaced row is no longer the same recipient.
    achbotBroadcastQuery($db,'DELETE m FROM broadcast_automation_members m JOIN users u ON u.id=m.user_row_id
        WHERE m.automation_id=? AND m.userid<>u.userid',[$id]);
    if (isset($plan['compiled'])) {
        achbotBroadcastQuery($db,$insert.'('.$where.') AND '.$allowed.' ON DUPLICATE KEY UPDATE eligible=1',[$id,...$params]);
        if ($db->warning_count!==0) throw new RuntimeException('automation_membership_warning');
    } else {
        // Both false resets and true admissions use the same observation
        // per locked row. UNKNOWN leaves the previous episode untouched.
        achbotAudienceVisit($db,$definition,$now,['where'=>$allowed],static function(array $page) use($db,$id,$reset,$insert):bool {
            $positive=[];$negative=[];
            foreach ($page as $row) {
                if ($row['matched']===true) $positive[]=$row['id'];
                elseif ($row['matched']===false) $negative[]=$row['id'];
            }
            if ($negative) {
                [$where,$params]=achbotAudienceIn('u.id',$negative);
                achbotBroadcastQuery($db,$reset.' AND '.$where,[$id,...$params]);
                if ($db->warning_count!==0) throw new RuntimeException('automation_membership_warning');
            }
            if ($positive) {
                [$where,$params]=achbotAudienceIn('u.id',$positive);
                achbotBroadcastQuery($db,$insert.$where.' ON DUPLICATE KEY UPDATE eligible=1',[$id,...$params]);
                if ($db->warning_count!==0) throw new RuntimeException('automation_membership_warning');
            }
            return true;
        },true);
    }
    achbotBroadcastQuery($db,'DELETE FROM broadcast_automation_members WHERE automation_id=? AND eligible=0
        AND (last_admitted_at IS NULL OR ?=0 OR last_admitted_at<=?)',[$id,$cooldown,$now-$cooldown]);
}
function achbotAutomationOccurrenceLocked(mysqli $db,array $rule,array $job,int $slot,int $now,?array $resolved=null): ?int {
    $id=(int)$rule['id'];$condition=$rule['mode']==='condition';$cooldown=(int)$rule['cooldown_seconds'];
    $snapshot=$resolved??achbotBroadcastDraftSnapshot($job);
    $purpose=$job['delivery_purpose'];
    if ($condition) {
        achbotAutomationObserveLocked($db,$id,$snapshot,$purpose,$now,$cooldown);
        if (!achbotBroadcastAudienceHasRecipient($db,$snapshot,$purpose,$now,$id,$cooldown)) return null;
    }
    achbotBroadcastQuery($db,"INSERT INTO send_list(type,title,text,text_html,chat_id,message_id,file_id,state,target_group,
        audience_snapshot,audience_frozen_at,confirmed_by,delivery_purpose,automation_id,occurrence_at,automation_actor_row_id,tracking_seconds,attribution_seconds,button_definition,copy_origin,automation_draft_config)
        VALUES (?,?,?,?,?,?,?,1,?,?,UTC_TIMESTAMP(6),?,?,?,?,?,?,?,?,?,?)",[
        $job['type'],$job['title'],$job['text'],$job['text_html'],$job['chat_id'],$job['message_id'],$job['file_id'],
        $job['target_group'],$resolved===null?$job['audience_snapshot']:achbotBroadcastSnapshotJson($snapshot),(int)$rule['actor'],$purpose,$id,$slot,(int)$rule['actor_row_id'],$job['tracking_seconds'],$job['attribution_seconds'],$job['button_definition'],$job['copy_origin'],achbotAutomationStoredConfig(achbotAutomationRuleConfig($rule),achbotAutomationStartOnActivation($job))]);
    $dispatch=(int)$db->insert_id;
    if ($dispatch<=0 || $db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('automation_occurrence_insert');
    $observations=$resolved===null?null:['matched'=>0,'excluded'=>0,'unknown'=>0];
    $n=achbotBroadcastFreezeRecipientsLocked($db,$dispatch,$snapshot,$purpose,$now,$condition?$id:null,$cooldown,$observations);
    if ($observations!==null) {
        if ($n!==$observations['matched']) throw new RuntimeException('campaign_stage_recipient_count');
        $snapshot['observations']=$observations;
        achbotBroadcastQuery($db,'UPDATE send_list SET audience_snapshot=? WHERE id=?',
            [achbotBroadcastSnapshotJson($snapshot),$dispatch]);
        if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('campaign_stage_observation_write');
    }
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
    $pick=achbotProviderRow($db,"SELECT a.id,a.actor,a.campaign_id FROM broadcast_automations a
        LEFT JOIN discounts c ON c.id=a.campaign_id
        WHERE a.state='active' AND a.next_due<=? AND (a.campaign_id IS NULL OR
            (c.rule_mode='campaign' AND c.is_active=1 AND c.ended_at IS NULL AND c.archived_at IS NULL))
        ORDER BY a.next_due,a.id LIMIT 1",'i',[$now]);
    if (!$pick) return false;
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
        !$db->begin_transaction()) throw new RuntimeException('automation_slice_begin');
    try {
        $actor=(int)$pick['actor'];$owner=achbotAutomationActor($db,$actor,$primary,true);
        $campaign=null;
        if ($pick['campaign_id']!==null) {
            require_once __DIR__.'/CampaignStages.php';
            // Actor -> parent -> stage is shared with campaign apply.
            $campaign=achbotPromotionAdminRule($db,(int)$pick['campaign_id'],'campaign',true);
            if (!$campaign || !(int)$campaign['is_active'] || $campaign['ended_at']!==null || $campaign['archived_at']!==null) {
                $db->rollback();return false;
            }
        }
        $rule=achbotProviderRow($db,"SELECT * FROM broadcast_automations WHERE id=? AND state='active' AND next_due<=? FOR UPDATE",
            'ii',[(int)$pick['id'],$now]);
        if (!$rule) {$db->rollback();return false;}
        // The picked owner can change through a concurrent reviewed revision.
        // Retry from a fresh pick instead of invalidating that revision.
        if ((int)$rule['actor']!==$actor || $rule['campaign_id']!==$pick['campaign_id']) {$db->rollback();return false;}
        if ($owner!==(int)$rule['actor_row_id'] ||
            ($job=achbotAutomationTemplate($db,$rule,$now,$campaign))===null) {
            achbotBroadcastQuery($db,"UPDATE broadcast_automations SET state='review',reason=?,revision=?,updated_at=UTC_TIMESTAMP(6) WHERE id=?",
                [$owner!==(int)$rule['actor_row_id']?'authorization_changed':'definition_changed',bin2hex(random_bytes(16)),(int)$rule['id']]);
        } elseif ($campaign!==null) {
            achbotCampaignStageAdmitDueLocked($db,$campaign,$rule,$job,$now);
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

/** Stored schedule keeps the reviewed resolved time and optional known
 * original activation-relative intent. No legacy inference or schema copy. */
function achbotAutomationStoredConfig(array $config,bool $activation=false): string {
    $config=achbotAutomationConfig($config);
    if ($activation && $config['mode']!=='condition') throw new InvalidArgumentException('automation_config');
    if ($activation) $config['start_on_activation']=true;
    return achbotBroadcastSnapshotJson($config);
}
function achbotAutomationStoredDefinition(array $job): ?array {
    if ($job['automation_draft_config']===null) return null;
    $config=json_decode($job['automation_draft_config'],true,32,JSON_THROW_ON_ERROR);
    $activation=$config['start_on_activation']??false;
    if (!is_bool($activation)) throw new InvalidArgumentException('automation_config');
    unset($config['start_on_activation']);
    $config=achbotAutomationConfig($config);
    if ($activation && $config['mode']!=='condition') throw new InvalidArgumentException('automation_config');
    return ['config'=>$config,'activation'=>$activation];
}
function achbotAutomationDraftConfig(array $job): ?array {
    return achbotAutomationStoredDefinition($job)['config']??null;
}
function achbotAutomationStartOnActivation(array $job): bool {
    return achbotAutomationStoredDefinition($job)['activation']??false;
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
    $before=achbotProviderRow($db,'SELECT campaign_id FROM broadcast_automations WHERE id=?','i',[$id]);
    $campaign=null;
    if (($before['campaign_id']??null)!==null) {
        require_once __DIR__.'/CampaignStages.php';
        $campaign=achbotPromotionAdminRule($db,(int)$before['campaign_id'],'campaign',$locked);
        if (!$campaign) throw new DomainException('automation_state_stale');
    }
    $rule=achbotProviderRow($db,"SELECT * FROM broadcast_automations WHERE id=? AND state IN ('paused','review')".
        ($locked?' FOR UPDATE':''),'i',[$id]);
    if (!$rule || $rule['campaign_id']!==($before['campaign_id']??null)) throw new DomainException('automation_state_stale');
    $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? AND state=5'.($locked?' FOR UPDATE':''),'i',[(int)$rule['template_job_id']]);
    $snapshot=$job?achbotBroadcastDraftSnapshot($job):null;
    if (!$snapshot || !in_array($job['delivery_purpose'],['marketing','service'],true)) throw new DomainException('automation_template_unavailable');
    $config=achbotAutomationRuleConfig($rule);
    if ($campaign!==null) {
        if ($snapshot['kind']!=='campaign_stage' || $snapshot['campaign_id']!==(int)$campaign['id'] ||
            $snapshot['stage_key']!==$rule['campaign_stage_key'] ||
            achbotCampaignStageTiming($snapshot['source']['timing'],$campaign)!==$config)
            throw new DomainException('automation_audience_changed');
        $current=achbotCampaignStageSnapshot($db,$campaign,$rule['campaign_stage_key'],$snapshot['source'],$now,$locked);
    } else $current=achbotBroadcastSnapshot($db,achbotBroadcastSnapshotGroup($snapshot),$now,$locked);
    if (!$current) throw new DomainException('automation_audience_changed');
    $template=achbotBroadcastConfirmToken($job,$current,$actor);
    $approval=substr(hash('sha256',achbotBroadcastSnapshotJson([$template,$owner,$config])),0,24);
    $proof=[$id,$rule['revision'],$approval];
    $stages=null;
    if ($campaign!==null) {
        $stages=achbotCampaignStageDrafts($db,(int)$campaign['id'],$locked);
        $references=$current['stage_references'];
        $related=array_values(array_filter($stages,static fn($s)=>in_array($s['key'],$references,true) ||
            in_array($rule['campaign_stage_key'],achbotCampaignStageReferences($s['conditions']),true)));
        $proof[]=array_map(static fn($s)=>[$s['key'],$s['revision']],$related);
    }
    $token=substr(hash('sha256',achbotBroadcastSnapshotJson($proof)),0,24);
    $count=$locked||$campaign!==null?null:achbotAudienceCountWhere($db,$current['definition'],$now,achbotBroadcastAudienceQuery($job['delivery_purpose'],$now));
    return ['rule'=>$rule,'job'=>$job,'snapshot'=>$current,'config'=>$config,'token'=>$token,'approval'=>$approval,'owner'=>$owner,'count'=>$count,'campaign_stages'=>$stages];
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
