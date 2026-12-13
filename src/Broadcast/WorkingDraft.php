<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Automation.php';
require_once __DIR__.'/../Finance/PromotionDrafts.php';

/** One actor-private working definition. No send_list row exists before
 * final approval; explicit saves use the existing common draft owner. */
function achbotBroadcastWorkingDraft(?array $rule=null,?array $job=null): array {
    $fields=['type'=>'draft','text'=>'','text_html'=>null,'chat_id'=>null,'message_id'=>null,'file_id'=>null,'copy_origin'=>null];
    if ($rule!==null) {
        if (($rule['campaign_id']??null)!==null) throw new DomainException('campaign_stage_owner');
        if ($job===null || (int)$job['state']!==5 || (int)$job['id']!==(int)$rule['template_job_id'] ||
            !in_array($rule['state'],['active','paused','review'],true))
            throw new DomainException('automation_template_unavailable');
    }
    if ($job!==null) $fields=array_intersect_key($job,$fields)+$fields;
    $draft=['mode'=>'broadcast','id'=>$rule===null?null:(int)$rule['id'],
        'revision'=>$rule===null?null:hash('sha256',$rule['revision']),
        'title'=>(string)($job['title']??''),'group'=>$job===null || ($snapshot=achbotBroadcastDraftSnapshot($job))===null || $snapshot['kind']==='campaign_stage'?null:achbotBroadcastSnapshotGroup($snapshot),
        'purpose'=>$job===null?'marketing':($job['delivery_purpose']??null),'content'=>$fields,
        'buttons'=>achbotBroadcastButtonDefinition($job['button_definition']??null),
        'schedule'=>$rule===null?null:achbotAutomationRuleConfig($rule),
        'tracking'=>$job['tracking_seconds']??null,'attribution'=>$job['attribution_seconds']??null];
    if ($rule!==null && achbotAutomationDraftConfig($job)===$draft['schedule'] && achbotAutomationStartOnActivation($job))
        $draft['schedule_start_on_activation']=true;
    return $draft;
}

function achbotBroadcastCopyDraft(array $job,?array $rule=null): array {
    if ($rule!==null && ((int)$job['state']!==5 || (int)$job['id']!==(int)$rule['template_job_id']))
        throw new DomainException('automation_template_unavailable');
    if ($rule===null && !in_array((int)$job['state'],[1,2,3,4],true))
        throw new DomainException('broadcast_copy_unavailable');
    if ((achbotBroadcastDraftSnapshot($job)['kind']??null)==='campaign_stage')
        throw new DomainException('campaign_stage_owner');
    $d=achbotBroadcastWorkingDraft(null,$job);
    if ($d['group']===null && ($job['audience_snapshot']??null)===null &&
        is_string($job['target_group']??null)) {
        // Legacy admitted jobs used the explicit built-in predicate. Do
        // not copy the delivery fallback for an absent/invalid group.
        try {
            achbotBroadcastAudienceDefinition($job['target_group']);
            $d['group']=$job['target_group'];
        } catch (InvalidArgumentException $e) {}
    }
    $d['title']=achbotPromotionDraftCopyTitle($d['title']!==''?$d['title']:achbotMessage('payment.promotions.draft_untitled'));
    $d['copy_new']=true;
    if ($rule!==null) $d['schedule']=achbotAutomationRuleConfig($rule);
    elseif ($job['automation_id']!==null) {
        $config=achbotAutomationDraftConfig($job);
        if ($config===null) $d['copy_schedule_unknown']=true;
        else $d['schedule']=achbotAutomationConfig($config);
    } elseif ($job['audience_frozen_at']===null) {
        // The legacy row cannot establish the originally reviewed delivery mode.
        $d['copy_schedule_unknown']=true;
    }
    if (($d['schedule']['mode']??null)==='condition' &&
        achbotAutomationDraftConfig($job)===$d['schedule'] && achbotAutomationStartOnActivation($job))
        $d['schedule']['start_at']=0;
    if (!achbotBroadcastDispatchContentAvailable($job))
        $d['content']=achbotBroadcastWorkingDraft()['content'];
    return $d;
}

function achbotBroadcastWorkingTarget(mysqli $db,array $draft,bool $locked=false): ?array {
    if ($draft['id']===null) return null;
    $rule=achbotProviderRow($db,"SELECT * FROM broadcast_automations WHERE id=? AND state IN ('active','paused','review')".
        ($locked?' FOR UPDATE':''),'i',[$draft['id']]);
    if (!$rule || ($rule['campaign_id']??null)!==null || !hash_equals($draft['revision'],hash('sha256',$rule['revision'])))
        throw new DomainException('automation_state_stale');
    return $rule;
}
function achbotBroadcastWorkingJob(array $d,?array $snapshot=null,?array $config=null,?string $revision=null): array {
    $activation=$config!==null && $config['mode']==='condition' &&
        (($d['schedule']['start_at']??null)===0 || !empty($d['schedule_start_on_activation']));
    return ['id'=>0,'state'=>0,'title'=>$d['title'],'target_group'=>$snapshot===null?null:
        match($snapshot['kind']){'segment'=>'segment','campaign_stage'=>'campaign',default=>$snapshot['group']},
        'audience_snapshot'=>$snapshot===null?null:achbotBroadcastSnapshotJson($snapshot),
        'delivery_purpose'=>$d['purpose'],'tracking_seconds'=>$d['tracking'],'attribution_seconds'=>$d['attribution'],
        'automation_draft_config'=>$config===null?null:achbotAutomationStoredConfig($config,$activation),
        'button_definition'=>$d['buttons']===null?null:achbotBroadcastSnapshotJson($d['buttons']),
        'draft_revision'=>$revision,'edit_automation_id'=>$d['id']]+$d['content'];
}

/** Validate exact content, scope and scheduling using the existing owners.
 * An unset condition start means activation time; that intent, not a
 * moving timestamp, belongs to the reviewed working definition. */
function achbotBroadcastWorkingFacts(mysqli $db,int $actor,int $primary,array $e,int $now,bool $locked=false): array {
    $owner=achbotPromotionDraftActor($db,$actor,$primary,$locked);
    $d=$e['draft'];
    if (achbotPromotionDraftIdentity($d)[0]!=='broadcast') throw new DomainException('broadcast_draft_stale');
    if ($e['saved_revision']!==null) {
        $saved=achbotPromotionDraftRead($db,$actor,$primary,$e['working_key'],$locked);
        if (!$saved || $saved['state']!=='open' || !hash_equals($saved['revision'],$e['saved_revision']) ||
            achbotPromotionDraftIdentity($saved['draft'])!==achbotPromotionDraftIdentity($d))
            throw new DomainException('promotion_draft_stale');
    }
    $rule=achbotBroadcastWorkingTarget($db,$d,$locked);
    achbotBroadcastTitle($d['title']);
    if ($d['group']===null) throw new DomainException('broadcast_group_unavailable');
    $snapshot=achbotBroadcastSnapshot($db,$d['group'],$now,$locked);
    if ($snapshot===null) throw new DomainException('broadcast_group_unavailable');
    if (!in_array($d['purpose'],['marketing','service'],true)) throw new DomainException('broadcast_purpose_invalid');
    if (!empty($d['copy_schedule_unknown'])) throw new DomainException('automation_config');
    $config=$d['schedule'];
    if ($config!==null) {
        if (($config['mode']??null)==='condition' && ($config['start_at']??null)===0) $config['start_at']=$now;
        $config=achbotAutomationConfig($config);
        if ($rule!==null) achbotAutomationEditedDue($db,$rule,$config,$now);
    } elseif ($rule!==null) throw new DomainException('automation_edit_requires_schedule');
    $job=achbotBroadcastWorkingJob($d,$snapshot,$config,$e['working_revision']);
    if ($job['type']==='draft' || ($job['type']!=='forwardall' && $job['text_html']===null))
        throw new DomainException('broadcast_content_invalid');
    achbotBroadcastButtonDefinition($job['button_definition']);
    $windows=achbotAdWindows($job);
    if ($windows!==null) {achbotAdWindowEnd($now,$windows['track']);achbotAdWindowEnd($now,$windows['attribute']);}
    $token=substr(hash('sha256',achbotBroadcastSnapshotJson([
        $actor,$owner,$e['working_key'],$e['working_revision'],$d,$snapshot,$rule['revision']??null
    ])),0,24);
    $count=$locked?null:achbotAudienceCountWhere($db,$snapshot['definition'],$now,achbotBroadcastAudienceQuery($d['purpose'],$now));
    return ['token'=>$token,'snapshot'=>$snapshot,'config'=>$config,'count'=>$count,'job'=>$job,'rule'=>$rule];
}
function achbotBroadcastWorkingPreview(mysqli $db,int $actor,int $primary,array $e,int $now): array {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
        !$db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') ||
        !$db->begin_transaction(MYSQLI_TRANS_START_READ_ONLY|MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT))
        throw new RuntimeException('broadcast_working_preview_begin');
    try {
        $facts=achbotBroadcastWorkingFacts($db,$actor,$primary,$e,$now);
        if (!$db->commit()) throw new RuntimeException('broadcast_working_preview_commit');
        return $facts;
    } catch (Throwable $error) {$db->rollback();throw $error;}
}

function achbotBroadcastMaterializeDraftLocked(mysqli $db,array $job): int {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1)
        throw new LogicException('broadcast_admission_transaction');
    $keys=['type','title','text','text_html','file_id','chat_id','message_id','target_group','audience_snapshot',
        'delivery_purpose','tracking_seconds','attribution_seconds','automation_draft_config','draft_revision',
        'edit_automation_id','button_definition','copy_origin'];
    achbotBroadcastQuery($db,'INSERT INTO send_list('.implode(',',$keys).',state) VALUES ('.
        implode(',',array_fill(0,count($keys),'?')).',0)',array_map(static fn($k)=>$job[$k],$keys));
    $source=(int)$db->insert_id;
    if ($source<=0 || $db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_admission_source');
    return $source;
}

/** Final approval alone materializes a transient source row, then delegates
 * admission to the existing immediate or automation owner inside the same
 * transaction. The row is never committed in draft state. */
function achbotBroadcastWorkingConfirmLocked(mysqli $db,int $actor,int $primary,array $e,string $token,int $now): array {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1)
        throw new LogicException('broadcast_admission_transaction');
    $d=$e['draft'];$action=$d['id']===null?'activate':'apply';
    $kind=$d['schedule']===null?'dispatch':'rule';
    if ($e['saved_revision']!==null || isset($e['working_key'])) {
        $receipt=achbotPromotionDraftRead($db,$actor,$primary,$e['working_key'],true);
        if ($receipt && $receipt['state']==='applied' && $receipt['mode']==='broadcast' &&
            $receipt['completion_action']===$action && hash_equals($receipt['completion_token'],$token))
            return ['kind'=>$kind,'id'=>(int)$receipt['result_id']];
    }
    $facts=achbotBroadcastWorkingFacts($db,$actor,$primary,$e,$now,true);
    if (!hash_equals($facts['token'],$token)) throw new DomainException('broadcast_preview_stale');
    achbotPromotionWorkingSaveLocked($db,$actor,$primary,$e);
    $job=$facts['job'];
    $source=achbotBroadcastMaterializeDraftLocked($db,$job);
    $job['id']=$source;
    if ($facts['config']===null) {
        if (achbotBroadcastConfirmDraftLocked($db,$actor,$primary,$source,
            achbotBroadcastConfirmToken($job,$facts['snapshot'],$actor),$now)!=='confirmed')
            throw new DomainException('broadcast_preview_stale');
        $id=$source;
    } else {
        $approval=achbotAutomationFacts($db,$actor,$primary,$source,$facts['config'],$now,true);
        $id=achbotAutomationConfirmLocked($db,$actor,$primary,$source,$facts['config'],$approval['token'],$now);
    }
    achbotPromotionDraftCompleteLocked($db,$e['working_key'],$e['working_revision'],$action,$token,$id);
    return ['kind'=>$kind,'id'=>$id];
}
