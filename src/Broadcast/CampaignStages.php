<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/WorkingDraft.php';

/** A campaign stage is one native one-shot automation. The template owns
 * content and approved audience/source intent; the rule owns identity,
 * timing, lifecycle and the existing unique occurrence coordinate. */
function achbotCampaignStageKey(mixed $key): string {
    if (!is_string($key) || !preg_match('/^[a-f0-9]{32}$/D',$key))
        throw new InvalidArgumentException('campaign_stage_identity');
    return $key;
}
function achbotCampaignStageNew(bool $reminder=false,?string $previous=null): array {
    if ($reminder) achbotCampaignStageKey($previous);
    $message=achbotBroadcastWorkingDraft();
    $message['group']='campaign';
    return ['key'=>bin2hex(random_bytes(16)),'revision'=>null,'message'=>$message,
        'timing'=>['anchor'=>'start','value'=>0,'grace_seconds'=>300],
        'conditions'=>$reminder?['kind'=>'all','conditions'=>[
            ['kind'=>'stage_ack','stage'=>$previous],['kind'=>'campaign_unused']]]:null];
}
function achbotCampaignStageTiming(array $timing,array $campaign): array {
    achbotAudienceFields($timing,['anchor','value','grace_seconds']);
    $anchor=$timing['anchor'];$value=$timing['value'];
    if (!in_array($anchor,['absolute','start','end'],true) || !is_int($value))
        throw new InvalidArgumentException('campaign_stage_timing');
    if ($anchor==='absolute') $start=achbotAudienceInt($value,1);
    else {
        $base=$campaign[$anchor==='start'?'starts_at':'ends_at']??null;
        if ($base===null || (int)$base<=0) throw new DomainException('campaign_stage_anchor_missing');
        $base=(int)$base;
        if ($value<=-$base || $value>PHP_INT_MAX-$base)
            throw new InvalidArgumentException('campaign_stage_timing');
        $start=$base+$value;
    }
    return achbotAutomationConfig(['mode'=>'schedule','start_at'=>$start,'period_seconds'=>0,
        'grace_seconds'=>achbotAudienceInt($timing['grace_seconds']),'cooldown_seconds'=>0]);
}
/** Symbolic campaign/stage facts have no guessed broadcast identity.
 * Ordinary condition leaves use the same authoring and segment resolver
 * as the existing audience editor. The outer boolean tree remains intact. */
function achbotCampaignStageCondition(mysqli $db,array $node,int $now,bool $locked,array &$dependencies,array &$references): array {
    $negated=$node['negated']??false;
    if (array_key_exists('negated',$node) && $negated!==true) throw new InvalidArgumentException('audience_negation');
    unset($node['negated']);
    $kind=$node['kind']??null;
    if (in_array($kind,['all','any'],true)) {
        achbotAudienceFields($node,['kind','conditions']);
        if (!is_array($node['conditions']) || !array_is_list($node['conditions']) || !$node['conditions'])
            throw new InvalidArgumentException('audience_empty_group');
        $children=[];
        foreach ($node['conditions'] as $child) {
            if (!is_array($child)) throw new InvalidArgumentException('audience_condition');
            $children[]=achbotCampaignStageCondition($db,$child,$now,$locked,$dependencies,$references);
        }
        $result=['kind'=>$kind,'conditions'=>$children];
    } elseif (in_array($kind,['stage_ack','stage_no_success'],true)) {
        achbotAudienceFields($node,$kind==='stage_ack'?['kind','stage']:['kind','stage','metrics']);
        if ($kind==='stage_no_success') achbotServiceCompletionMetrics($node['metrics']);
        $key=achbotCampaignStageKey($node['stage']);
        $references[$key]=true;$result=$node;
    } elseif (in_array($kind,['campaign_unused','campaign_eligible'],true)) {
        achbotAudienceFields($node,['kind']);$result=$node;
    } else {
        achbotAudienceValidate($node,$now);
        $r=achbotAudienceResolveReferences($db,$node,$now,$locked);
        foreach ($r['dependencies'] as $d) $dependencies[$d['id']]=$d['revision'];
        $result=$r['definition'];
    }
    if ($negated) $result['negated']=true;
    return $result;
}
function achbotCampaignStageReferences(?array $node): array {
    if ($node===null) return [];
    if (in_array($node['kind']??null,['stage_ack','stage_no_success'],true)) return [achbotCampaignStageKey($node['stage'])];
    $ids=[];
    foreach ($node['conditions']??[] as $child) foreach (achbotCampaignStageReferences($child) as $key) $ids[$key]=true;
    return array_keys($ids);
}
function achbotCampaignStageSource(array $stage): array {
    return ['group'=>$stage['message']['group'],'timing'=>$stage['timing'],'conditions'=>$stage['conditions']];
}
function achbotCampaignStageSnapshot(mysqli $db,array $campaign,string $key,array $source,int $now,bool $locked): array {
    achbotAudienceFields($source,['group','timing','conditions']);
    $group=$source['group'];
    if (!is_string($group)) throw new DomainException('broadcast_group_unavailable');
    $deps=[];$refs=[];$condition=null;
    if ($source['conditions']!==null) {
        if (!is_array($source['conditions'])) throw new InvalidArgumentException('audience_condition');
        $condition=achbotCampaignStageCondition($db,$source['conditions'],$now,$locked,$deps,$refs);
        ksort($deps,SORT_NUMERIC);
    }
    $campaignBase=null;
    if ($group==='campaign' || achbotCampaignStageHasKind($condition,'campaign_eligible')) {
        $aud=achbotPromotionAudienceDefinition($db,$campaign,achbotPromotionRuleConfig($campaign,$now),$now,$locked);
        if ($aud===null || $aud['definition']===null) throw new DomainException('promotion_group_unavailable');
        $campaignBase=['definition'=>$aud['definition'],'groups'=>array_map(static fn($s)=>['id'=>$s['id'],'revision'=>$s['revision']],$aud['segments'])];
        if (!empty($aud['inline_dependencies'])) $campaignBase['dependencies']=$aud['inline_dependencies'];
    }
    if ($group==='campaign') $base=$campaignBase;
    else {
        $base=achbotBroadcastSnapshot($db,$group,$now,$locked);
        if ($base===null) throw new DomainException('broadcast_group_unavailable');
    }
    $definition=$base['definition'];unset($base['definition']);
    $snapshot=['kind'=>'campaign_stage','campaign_id'=>(int)($campaign['id']??0),'stage_key'=>$key,
        'definition'=>$definition,'base'=>$base,'source'=>$source,'condition'=>$condition,
        'dependencies'=>$deps,'stage_references'=>array_keys($refs)];
    if (achbotCampaignStageHasKind($condition,'campaign_eligible')) $snapshot['eligibility']=$campaignBase;
    return $snapshot;
}
function achbotCampaignStageJob(array $stage,array $snapshot,array $config,string $revision,int $now): array {
    $message=$stage['message'];
    if (achbotPromotionDraftIdentity($message)!==['broadcast',null,null] || ($message['schedule']??null)!==null)
        throw new InvalidArgumentException('campaign_stage_message');
    achbotBroadcastTitle($message['title']);
    if (!in_array($message['purpose'],['marketing','service'],true)) throw new DomainException('broadcast_purpose_invalid');
    $job=achbotBroadcastWorkingJob($message,$snapshot,$config,$revision);
    $job['target_group']='campaign';
    if ($job['type']==='draft' || !achbotBroadcastDispatchContentAvailable($job))
        throw new DomainException('broadcast_content_invalid');
    achbotBroadcastButtonDefinition($job['button_definition']);
    $windows=achbotAdWindows($job);
    if ($windows!==null) {achbotAdWindowEnd($now,$windows['track']);achbotAdWindowEnd($now,$windows['attribute']);}
    return $job;
}
/** One durable stage identity and its template. Occurrences and their
 * recipient evidence are never editable stage content. */
function achbotCampaignStageRecords(mysqli $db,int $campaign,bool $locked=false): array {
    $q=achbotBroadcastQuery($db,'SELECT * FROM broadcast_automations WHERE campaign_id=?
        ORDER BY campaign_stage_position,id'.($locked?' FOR UPDATE':''),[$campaign]);
    $rows=$q->fetch_all(MYSQLI_ASSOC);$q->free();$out=[];
    foreach ($rows as $rule) {
        $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? AND state=5'.($locked?' FOR UPDATE':''),'i',[(int)$rule['template_job_id']]);
        if (!$job) throw new RuntimeException('campaign_stage_template_missing');
        $snapshot=achbotBroadcastDraftSnapshot($job);
        $key=achbotCampaignStageKey($rule['campaign_stage_key']);
        if (($snapshot['kind']??null)!=='campaign_stage' || $snapshot['campaign_id']!==$campaign || $snapshot['stage_key']!==$key)
            throw new RuntimeException('campaign_stage_binding');
        $message=achbotBroadcastWorkingDraft(null,$job);
        $message['group']=$snapshot['source']['group'];
        $stage=['key'=>$key,'revision'=>$rule['revision'],'message'=>$message,'timing'=>$snapshot['source']['timing'],
            'conditions'=>$snapshot['source']['conditions']];
        $out[$key]=['stage'=>$stage,'rule'=>$rule,'job'=>$job,'snapshot'=>$snapshot];
    }
    return $out;
}
function achbotCampaignStageDrafts(mysqli $db,int $campaign,bool $locked=false): array {
    return array_values(array_map(static fn($r)=>$r['stage'],
        array_filter(achbotCampaignStageRecords($db,$campaign,$locked),static fn($r)=>$r['rule']['reason']!=='stage_removed')));
}
function achbotCampaignStageRemap(?array $node,array $keys): ?array {
    if ($node===null) return null;
    if (in_array($node['kind']??null,['stage_ack','stage_no_success'],true)) $node['stage']=$keys[$node['stage']]??$node['stage'];
    if (isset($node['conditions'])) $node['conditions']=array_map(static fn($n)=>achbotCampaignStageRemap($n,$keys),$node['conditions']);
    return $node;
}
/** Copy authored definitions only. An omitted dependency retains its
 * unresolved symbolic identity, never an original occurrence or customer. */
function achbotCampaignStageCopy(array $stages,?array $selected=null): array {
    $keys=[];$out=[];
    foreach ($stages as $stage) if ($selected===null || in_array($stage['key'],$selected,true))
        $keys[$stage['key']]=bin2hex(random_bytes(16));
    foreach ($stages as $stage) if (isset($keys[$stage['key']])) {
        $stage['key']=$keys[$stage['key']];$stage['revision']=null;
        $stage['conditions']=achbotCampaignStageRemap($stage['conditions'],$keys);
        $out[]=$stage;
    }
    return $out;
}
/** Called from the existing commercial preview and locked apply. The
 * parent draft contains all proposed definitions; terminal stages retain
 * their admitted identity and source. No message writes during preview. */
function achbotCampaignStagePlan(mysqli $db,array $draft,array $candidate,int $now,bool $locked,bool $measure): ?array {
    $id=$draft['id'];
    $records=$id===null?[]:achbotCampaignStageRecords($db,$id,$locked);
    $stages=$draft['stages']??array_values(array_map(static fn($r)=>$r['stage'],
        array_filter($records,static fn($r)=>$r['rule']['reason']!=='stage_removed')));
    if (!is_array($stages)||!array_is_list($stages)) throw new InvalidArgumentException('campaign_stage_list');
    if (!$stages && !$records) return null;
    $seen=[];$items=[];$proof=[];$removals=[];$candidate['id']=$id??0;
    foreach ($stages as $position=>$stage) {
        if (!is_array($stage)) throw new InvalidArgumentException('campaign_stage_definition');
        achbotAudienceFields($stage,['key','revision','message','timing','conditions']);
        $key=achbotCampaignStageKey($stage['key']);
        if (isset($seen[$key])) throw new DomainException('campaign_stage_duplicate');
        $record=$records[$key]??null;
        if (($record['rule']['revision']??null)!==$stage['revision'])
            throw new DomainException('campaign_stage_stale');
        $state=$record['rule']['state']??null;
        if ($record!==null && in_array($state,['finished','ended','archived'],true)) {
            if ($stage!==$record['stage']) throw new DomainException('campaign_stage_terminal');
            $items[$key]=['stage'=>$stage,'record'=>$record,'terminal'=>true,'position'=>$position,
                'config'=>achbotAutomationRuleConfig($record['rule']),'count'=>null];
            $proof[]=[$key,$stage['revision'],$state,$position];
        } else {
            $source=achbotCampaignStageSource($stage);
            $snapshot=achbotCampaignStageSnapshot($db,$candidate,$key,$source,$now,$locked);
            foreach ($snapshot['stage_references'] as $ref) if (!isset($seen[$ref]))
                throw new DomainException('campaign_stage_dependency_unresolved');
            $config=achbotCampaignStageTiming($stage['timing'],$candidate);
            $job=achbotCampaignStageJob($stage,$snapshot,$config,$stage['revision']??str_repeat('0',32),$now);
            $count=null;
            if (!$locked && $measure && !$snapshot['stage_references']) {
                if (!achbotCampaignStageHasKind($snapshot['condition'],'campaign_eligible') &&
                    ($id!==null || !achbotCampaignStageHasKind($snapshot['condition'],'campaign_unused'))) {
                    $resolved=achbotCampaignStageResolvedSnapshot($snapshot,[]);
                    $count=achbotAudienceCountWhere($db,$resolved['definition'],$now,achbotBroadcastAudienceQuery($job['delivery_purpose'],$now));
                }
            }
            $items[$key]=['stage'=>$stage,'record'=>$record,'terminal'=>false,'position'=>$position,'snapshot'=>$snapshot,
                'config'=>$config,'job'=>$job,'count'=>$count];
            // Relative-to-activation time is intentionally resolved on the
            // final confirmation, not pinned to a moving preview clock.
            $proof[]=[$key,$stage['revision'],$state,$position,$snapshot];
        }
        $seen[$key]=true;
    }
    foreach ($records as $key=>$record) if (!isset($seen[$key])) {
        $state=$record['rule']['state'];
        $proof[]=[$key,$record['rule']['revision'],$state,'omitted'];
        if (in_array($state,['active','paused','review'],true)) $removals[$key]=$record;
    }
    return ['items'=>$items,'removals'=>$removals,'proof'=>$proof];
}
function achbotCampaignStageHasKind(?array $node,string $kind): bool {
    if ($node===null) return false;
    if (($node['kind']??null)===$kind) return true;
    foreach ($node['conditions']??[] as $child) if (achbotCampaignStageHasKind($child,$kind)) return true;
    return false;
}
function achbotCampaignStageResolveCondition(array $node,int $campaign,array $occurrences,?array $eligibility=null): array {
    $kind=$node['kind'];
    if ($kind==='stage_ack') {
        $result=['kind'=>'broadcast_delivery','broadcasts'=>[$occurrences[$node['stage']]],'operator'=>'at_least','value'=>1];
    } elseif ($kind==='stage_no_success') {
        $result=['kind'=>'campaign_no_success_after_ack','broadcast'=>$occurrences[$node['stage']],'metrics'=>$node['metrics']];
    } elseif ($kind==='campaign_unused') {
        $result=['kind'=>'promotion_use','rules'=>[$campaign],'status'=>'ever_consumed','operator'=>'exactly','value'=>0];
    } elseif ($kind==='campaign_eligible') {
        if ($eligibility===null) throw new LogicException('campaign_stage_eligibility_missing');
        $result=['kind'=>'all','conditions'=>[$eligibility['definition'],['kind'=>'campaign_customer_capacity','campaign'=>$campaign]]];
    } elseif (in_array($kind,['all','any'],true)) {
        $result=['kind'=>$kind,'conditions'=>array_map(static fn($n)=>achbotCampaignStageResolveCondition($n,$campaign,$occurrences,$eligibility),$node['conditions'])];
    } else return $node;
    if (!empty($node['negated'])) $result['negated']=true;
    return $result;
}
function achbotCampaignStageResolvedSnapshot(array $snapshot,array $occurrences): array {
    if ($snapshot['condition']!==null)
        $snapshot['definition']=['kind'=>'all','conditions'=>[$snapshot['definition'],
            achbotCampaignStageResolveCondition($snapshot['condition'],$snapshot['campaign_id'],$occurrences,$snapshot['eligibility']??null)]];
    $snapshot['resolved_occurrences']=$occurrences;
    return $snapshot;
}
function achbotCampaignStageTemplateCurrent(mysqli $db,array $rule,array $job,array $snapshot,?array $campaign,int $now): bool {
    if (!$campaign || $snapshot['kind']!=='campaign_stage' || (int)$rule['campaign_id']!==(int)$campaign['id'] ||
        $snapshot['campaign_id']!==(int)$campaign['id'] || $snapshot['stage_key']!==$rule['campaign_stage_key']) return false;
    try {
        return achbotCampaignStageTiming($snapshot['source']['timing'],$campaign)===achbotAutomationRuleConfig($rule) &&
            achbotCampaignStageSnapshot($db,$campaign,$rule['campaign_stage_key'],$snapshot['source'],$now,true)===$snapshot;
    } catch (DomainException|InvalidArgumentException|JsonException $e) {return false;}
}
function achbotCampaignStagePrerequisitesLocked(mysqli $db,int $campaign,array $references): ?array {
    $result=[];
    foreach ($references as $key) {
        $rule=achbotProviderRow($db,'SELECT id FROM broadcast_automations WHERE campaign_id=? AND campaign_stage_key=?','is',[$campaign,$key]);
        if (!$rule) return null;
        $q=achbotBroadcastQuery($db,'SELECT id,state FROM send_list WHERE automation_id=? ORDER BY id FOR UPDATE',[(int)$rule['id']]);
        $rows=$q->fetch_all(MYSQLI_ASSOC);$q->free();
        if (count($rows)!==1 || !in_array((int)$rows[0]['state'],[3,4],true)) return null;
        $occurrence=(int)$rows[0]['id'];
        if (!achbotBroadcastTerminalResultReady($db,$occurrence,(int)$rows[0]['state'],true)) return null;
        $result[$key]=$occurrence;
    }
    return $result;
}
/** The existing automation slice calls this only under its actor, parent,
 * rule and template locks. next_due may move while waiting, but the
 * original one-shot occurrence identity is always start_at. */
function achbotCampaignStageAdmitDueLocked(mysqli $db,array $campaign,array $rule,array $job,int $now): void {
    $slot=(int)$rule['start_at'];$deadline=$slot+(int)$rule['grace_seconds'];
    $snapshot=achbotBroadcastDraftSnapshot($job);
    $refs=$snapshot['stage_references'];
    $resolved=$now<=$deadline?achbotCampaignStagePrerequisitesLocked($db,(int)$campaign['id'],$refs):null;
    $next=null;$state='finished';$reason=null;$skipped=0;
    if ($now>$deadline) {$reason='stage_grace_expired';$skipped=1;}
    elseif ($resolved===null) {
        if ($now<$deadline) {$next=min($deadline,$now+min(60,PHP_INT_MAX-$now));$state='active';$reason='stage_waiting_prerequisite';}
        else {$reason='stage_prerequisite_unavailable';$skipped=1;}
    } else {
        achbotAutomationOccurrenceLocked($db,$rule,$job,$slot,$now,achbotCampaignStageResolvedSnapshot($snapshot,$resolved));
    }
    achbotBroadcastQuery($db,'UPDATE broadcast_automations SET next_due=?,state=?,reason=?,skipped_occurrences=skipped_occurrences+?,
        updated_at=UTC_TIMESTAMP(6) WHERE id=?',[$next,$state,$reason,$skipped,(int)$rule['id']]);
}
/** Reuse the native reviewed template insertion. Coupled future edits
 * retain the same rule and never rewrite the admitted occurrence. */
function achbotCampaignStageApplyLocked(mysqli $db,int $actor,int $primary,int $campaign,?array $plan,int $now): void {
    if ($plan===null) return;
    achbotPromotionAdminRequireActor($db,$actor,$primary);
    $parent=achbotPromotionAdminRule($db,$campaign,'campaign',true);
    $owner=achbotAutomationActor($db,$actor,$primary,true);
    if (!$parent || $owner===null) throw new DomainException('automation_denied');
    foreach ($plan['items'] as $key=>$item) {
        if ($item['terminal']) continue;
        $record=$item['record'];$stage=$item['stage'];$config=$item['config'];
        $snapshot=$item['snapshot'];$snapshot['campaign_id']=$campaign;
        $job=achbotCampaignStageJob($stage,$snapshot,$config,bin2hex(random_bytes(16)),$now);
        $position=$item['position'];
        if ($record===null) {
            $source=achbotBroadcastMaterializeDraftLocked($db,$job);$job['id']=$source;
            $approval=substr(hash('sha256',achbotBroadcastSnapshotJson([achbotBroadcastConfirmToken($job,$snapshot,$actor),$owner,$config])),0,24);
            achbotAutomationInsertLocked($db,$actor,$owner,$source,$config,$approval,
                ['campaign_id'=>$campaign,'key'=>$key,'position'=>$position]);
            continue;
        }
        $rule=$record['rule'];
        if ($stage===$record['stage'] && $snapshot===$record['snapshot'] &&
            $config===achbotAutomationRuleConfig($rule) && $position===(int)$rule['campaign_stage_position']) continue;
        if (achbotProviderRow($db,'SELECT id FROM send_list WHERE automation_id=? LIMIT 1 FOR UPDATE','i',[(int)$rule['id']]))
            throw new DomainException('campaign_stage_terminal');
        // Re-evaluate revised waiting work at its original slot or the
        // current instant, never beyond a newly shortened deadline. The
        // scheduler still owns expiration and the immutable occurrence slot.
        $scheduleChanged=$config['start_at']!==(int)$rule['start_at'];
        $waitingChanged=$config['grace_seconds']!==(int)$rule['grace_seconds'] ||
            $snapshot['condition']!==$record['snapshot']['condition'];
        $next=$scheduleChanged?$config['start_at']:($waitingChanged?
            max($config['start_at'],min($now,$config['start_at']+$config['grace_seconds'])):(int)$rule['next_due']);
        $job['id']=(int)$rule['template_job_id'];
        $approval=substr(hash('sha256',achbotBroadcastSnapshotJson([achbotBroadcastConfirmToken($job,$snapshot,$actor),$owner,$config])),0,24);
        $keys=['type','title','text','text_html','file_id','chat_id','message_id','target_group','audience_snapshot','delivery_purpose',
            'tracking_seconds','attribution_seconds','automation_draft_config','draft_revision','button_definition','copy_origin'];
        achbotBroadcastQuery($db,'UPDATE send_list SET '.implode('=?,',$keys).'=? WHERE id=? AND state=5',
            [...array_map(static fn($k)=>$job[$k],$keys),$job['id']]);
        if ($db->warning_count!==0) throw new RuntimeException('campaign_stage_template_write');
        achbotBroadcastQuery($db,"UPDATE broadcast_automations SET actor=?,actor_row_id=?,revision=?,approval_token=?,start_at=?,grace_seconds=?,
            next_due=?,campaign_stage_position=?,state=?,reason=NULL,updated_at=UTC_TIMESTAMP(6) WHERE id=? AND revision=?",
            [$actor,$owner,bin2hex(random_bytes(16)),$approval,$config['start_at'],$config['grace_seconds'],$next,$position,
                $rule['state']==='active'?'active':'paused',(int)$rule['id'],$rule['revision']]);
        if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('campaign_stage_write');
    }
    foreach ($plan['removals'] as $record) {
        $rule=$record['rule'];
        achbotBroadcastQuery($db,"UPDATE broadcast_automations SET state='ended',next_due=NULL,reason='stage_removed',revision=?,updated_at=UTC_TIMESTAMP(6)
            WHERE id=? AND revision=? AND state IN ('active','paused','review')",
            [bin2hex(random_bytes(16)),(int)$rule['id'],$rule['revision']]);
        if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('campaign_stage_remove');
    }
}
function achbotCampaignStageEndAllLocked(mysqli $db,int $campaign): void {
    achbotBroadcastQuery($db,"UPDATE broadcast_automations SET state='ended',next_due=NULL,reason='campaign_ended',
        revision=?,updated_at=UTC_TIMESTAMP(6) WHERE campaign_id=? AND state IN ('active','paused','review')",[bin2hex(random_bytes(16)),$campaign]);
    if ($db->warning_count!==0) throw new RuntimeException('campaign_stage_end');
}

/** Commercial expiry and the future message lifecycle are distinct. */
function achbotCampaignStageHasFuture(mysqli $db,array $parent): bool {
    return $parent['rule_mode']==='campaign' && $parent['ended_at']===null && $parent['archived_at']===null &&
        achbotProviderRow($db,"SELECT id FROM broadcast_automations WHERE campaign_id=? AND state IN ('active','paused','review') LIMIT 1",
            'i',[(int)$parent['id']])!==null;
}

/** Advisory only: keep the native cleanup policy and use remaining evidence
 * at admission. Never retain or delete history on the basis of this warning. */
function achbotCampaignStageCleanupDependencies(mysqli $db,array $jobs): array {
    $parents=[];$affected=[];
    foreach (array_chunk(array_unique(array_map('intval',$jobs)),500) as $ids) {
        [$where,$params]=achbotAudienceIn('s.id',$ids);
        $q=achbotBroadcastQuery($db,'SELECT s.id,a.campaign_id,a.campaign_stage_key FROM send_list s
            JOIN broadcast_automations a ON a.id=s.automation_id WHERE a.campaign_id IS NOT NULL AND '.$where,$params);
        foreach ($q->fetch_all(MYSQLI_ASSOC) as $row) $parents[(int)$row['campaign_id']][$row['campaign_stage_key']][]=(int)$row['id'];
    }
    foreach (array_chunk(array_keys($parents),500) as $ids) {
        [$where,$params]=achbotAudienceIn('a.campaign_id',$ids);
        $q=achbotBroadcastQuery($db,"SELECT a.id,a.campaign_id,s.title,s.audience_snapshot FROM broadcast_automations a
            JOIN send_list s ON s.id=a.template_job_id WHERE a.state IN ('active','paused','review') AND ".$where,$params);
        foreach ($q->fetch_all(MYSQLI_ASSOC) as $row) {
            $snapshot=achbotBroadcastDraftSnapshot($row);
            foreach ($snapshot['stage_references']??[] as $key) {
                foreach ($parents[(int)$row['campaign_id']][$key]??[] as $job) {
                    $id=(int)$row['id'];
                    $affected[$id]??=['id'=>$id,'title'=>$row['title'],'occurrences'=>[]];
                    $affected[$id]['occurrences'][$job]=$job;
                }
            }
        }
    }
    ksort($affected,SORT_NUMERIC);
    foreach ($affected as &$item) {$item['occurrences']=array_values($item['occurrences']);sort($item['occurrences'],SORT_NUMERIC);}
    unset($item);
    return array_values($affected);
}
