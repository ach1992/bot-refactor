<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/CampaignStages.php';
require_once __DIR__.'/../Finance/Routes/CommercialPromotions.php';
use AchBot\Presentation\AdminRich as Rich;

function achbotCampaignStageLabel(array $s,int $i): string {
    return '#'.($i+1).' — '.achbotBroadcastWorkingTitle($s['message']);
}
function achbotCampaignStageUnitLabel(string $unit): string {
    return match($unit) {
        'minute'=>achbotMessage('broadcast.composer.unit_minute'),
        'hour'=>achbotMessage('broadcast.composer.unit_hour'),
        'day'=>achbotMessage('broadcast.composer.unit_day'),
        'week'=>achbotMessage('broadcast.composer.unit_week'),
        default=>throw new DomainException('automation_minutes')
    };
}
function achbotCampaignStageTimingLabel(array $t): string {
    if ($t['anchor']==='absolute') return achbotAutomationDate($t['value']);
    $anchor=achbotMessage($t['anchor']==='start'?'payment.campaigns.stage_start':'payment.campaigns.stage_end');
    if ($t['value']===0) return $anchor;
    return achbotMessage($t['value']<0?'payment.campaigns.stage_before':'payment.campaigns.stage_after',
        ['duration'=>achbotPromotionDurationLabel(abs($t['value'])),'anchor'=>$anchor]);
}
function achbotCampaignStageConditionLabel(?array $c,array $stages): array {
    if ($c===null) return [achbotMessage('payment.campaigns.stage_no_condition')];
    $names=[];
    foreach ($stages as $i=>$s) $names[$s['key']]=achbotCampaignStageLabel($s,$i);
    $lines=achbotGroupTreeLines($c);
    foreach (achbotCampaignStageReferences($c) as $key)
        $names[$key]??=achbotMessage('payment.campaigns.stage_reference_unresolved');
    foreach ($names as $key=>$label) $lines=array_map(static fn($line)=>str_replace($key,$label,$line),$lines);
    return $lines;
}
function achbotCampaignStageDependentLabels(string $key,array $stages): array {
    $labels=[];
    foreach ($stages as $i=>$other) if (in_array($key,achbotCampaignStageReferences($other['conditions']),true))
        $labels[]=achbotCampaignStageLabel($other,$i);
    return $labels;
}
function achbotCampaignStageDependencyReview(string $key,array $stages,bool $includeLabels=true): array {
    $labels=achbotCampaignStageDependentLabels($key,$stages);
    return $labels?[achbotMessage('payment.campaigns.stage_dependency_review',['count'=>count($labels)]),...($includeLabels?$labels:[])]:[];
}
function achbotCampaignStageRecordState(array $records,array $stage): ?string {
    $record=$records[$stage['key']]??null;
    return $record===null?null:$record['rule']['state'];
}
function achbotCampaignStageListView(mysqli $db,array $e,int $now): array {
    $stages=$e['draft']['stages']??[];$n=$e['guide'];$records=$e['draft']['id']===null?[]:achbotCampaignStageRecords($db,$e['draft']['id']);
    $rows=[];$blocks=[Rich\heading(achbotMessage('payment.campaigns.stages'),1),
        Rich\paragraph(achbotMessage('payment.campaigns.stage_draft_note'))];
    $add=static function(string $label,string $action) use($e,&$rows):void {
        $rows[]=achbotPromoGuideRow($e,achbotPromotionEditorLabel($label,64),$action);
    };
    $page=min($n['page']??0,max(0,intdiv(count($stages)-1,10)));
    if ($n['screen']==='campaign_stage_copy_select') {
        $selected=array_fill_keys($n['selected'],true);
        $blocks[]=Rich\paragraph(achbotMessage('payment.campaigns.copy_stage_select'));
        foreach (array_slice($stages,$page*10,10,true) as $i=>$s) {
            $label=achbotCampaignStageLabel($s,$i);
            $blocks[]=Rich\paragraph($label."\n".achbotCampaignStageTimingLabel($s['timing']));
            if (isset($selected[$s['key']])) foreach (achbotCampaignStageReferences($s['conditions']) as $key)
                if (!isset($selected[$key])) {$blocks[]=Rich\paragraph(achbotMessage('payment.campaigns.stage_reference_unresolved'));break;}
            $add((isset($selected[$s['key']])?'✅ ':'◻️ ').$label,'stage_copy_toggle_'.$i);
        }
        if ($page>0) $add('‹ '.($page),'stage_page_'.($page-1));
        if (($page+1)*10<count($stages)) $add(($page+2).' ›','stage_page_'.($page+1));
        $add(achbotMessage('payment.campaigns.copy_stage_confirm'),'stage_copy_confirm');
    } elseif (in_array($n['screen'],['campaign_stage_list','campaign_stage_reminder'],true)) {
        foreach (array_slice($stages,$page*10,10,true) as $i=>$s) {
            $label=achbotCampaignStageLabel($s,$i);$state=achbotCampaignStageRecordState($records,$s);
            $blocks[]=Rich\paragraph($label."\n".achbotCampaignStageTimingLabel($s['timing']).' — '.
                ($state===null?achbotMessage('payment.promotions.guide_draft_status'):achbotAutomationStatusLabel($state)));
            $add($label,($n['screen']==='campaign_stage_reminder'?'stage_reminder_':'stage_open_').$i);
        }
        if (!$stages) $blocks[]=Rich\paragraph(achbotMessage('broadcast.auto.empty'));
        if ($page>0) $add('‹ '.($page),'stage_page_'.($page-1));
        if (($page+1)*10<count($stages)) $add(($page+2).' ›','stage_page_'.($page+1));
        if ($n['screen']==='campaign_stage_list') {
            $add(achbotMessage('payment.campaigns.stage_add'),'stage_add');
            if ($stages) $add(achbotMessage('payment.campaigns.stage_add_reminder'),'stage_reminder');
        } else $blocks[]=Rich\paragraph(achbotMessage('payment.campaigns.stage_choose_prior'));
    } else {
        $i=$n['index'];$s=$stages[$i]??throw new DomainException('campaign_stage_stale');
        $record=$records[$s['key']]??null;$state=$record['rule']['state']??null;
        $terminal=in_array($state,['finished','ended','archived'],true);
        $blocks[]=Rich\heading(achbotCampaignStageLabel($s,$i));
        $blocks[]=Rich\paragraph(achbotCampaignStageTimingLabel($s['timing']));
        $blocks[]=Rich\paragraph(implode("\n",achbotCampaignStageConditionLabel($s['conditions'],$stages)));
        if ($n['screen']==='campaign_stage_remove') {
            $blocks[]=Rich\paragraph(achbotMessage('payment.campaigns.stage_remove_note'));
            if (!$terminal) $add(achbotMessage('payment.customer_groups.remove_confirm_button'),'stage_remove_confirm');
        } else {
            if ($record!==null) $blocks[]=Rich\paragraph(achbotAutomationStatusLabel($state));
            if (!$terminal) {$add(achbotMessage('broadcast.auto.edit_future'),'stage_edit');$add(achbotMessage('labels.delete'),'stage_remove');}
            $add(achbotMessage('payment.promotions.copy_to_draft'),'stage_copy');
        }
        if (!$terminal) {
            $labels=achbotCampaignStageDependentLabels($s['key'],$stages);
            $depPage=min($n['dep_page']??0,max(0,intdiv(count($labels)-1,10)));
            foreach (achbotCampaignStageDependencyReview($s['key'],$stages,false) as $line) $blocks[]=Rich\paragraph($line);
            foreach (array_slice($labels,$depPage*10,10) as $label) $blocks[]=Rich\paragraph($label);
            if ($depPage>0) $add('‹ '.$depPage,'stage_dep_page_'.($depPage-1));
            if (($depPage+1)*10<count($labels)) $add(($depPage+2).' ›','stage_dep_page_'.($depPage+1));
        }
    }
    $add(achbotMessage('legacy_buttons.back_button'),'stage_back');
    return [Rich\document($blocks),achbotPromotionKeyboard($rows)];
}
function achbotCampaignStageOpen(array $cached,array $parent,array $stage,?int $index,int $now): void {
    require_once __DIR__.'/ComposerRoutes.php';
    $e=achbotBroadcastWorkingSession($stage['message']);
    $e['campaign_parent']=$parent;$e['campaign_stage']=$stage;$e['stage_index']=$index;
    $e['stage_baseline']=achbotServiceJson($stage);
    achbotBroadcastWorkingShow($cached,$e,true,$now);
}
function achbotCampaignStageListRoute(mysqli $db,array $cached,array $e,string $action,int $now): bool {
    if ($e['draft']['mode']!=='campaign') return false;
    $screen=$e['guide']['screen'];
    if ($screen==='home' && $action==='section_stages') {
        $e['guide']=['screen'=>'campaign_stage_list','page'=>0];
        achbotCommercialShow($cached,$e,true,$now);return true;
    }
    if (!str_starts_with($screen,'campaign_stage_')) return false;
    $stages=$e['draft']['stages']??[];$i=$e['guide']['index']??null;
    $record=($i!==null && isset($stages[$i]) && $e['draft']['id']!==null)?
        (achbotCampaignStageRecords($db,$e['draft']['id'])[$stages[$i]['key']]??null):null;
    $terminal=in_array($record['rule']['state']??null,['finished','ended','archived'],true);
    if ($screen==='campaign_stage_copy_select' && preg_match('/^stage_copy_toggle_([0-9]+)$/D',$action,$m) && isset($stages[(int)$m[1]])) {
        $key=$stages[(int)$m[1]]['key'];$selected=$e['guide']['selected'];
        $e['guide']['selected']=in_array($key,$selected,true)?array_values(array_diff($selected,[$key])):[...$selected,$key];
    } elseif ($screen==='campaign_stage_copy_select' && $action==='stage_copy_confirm') {
        $selected=array_fill_keys($e['guide']['selected'],true);
        $e['draft']['stages']=array_values(array_filter($stages,static fn($s)=>isset($selected[$s['key']])));
        $e['draft']['copy_stage_selection']=['included'=>count($e['draft']['stages']),'omitted'=>count($stages)-count($e['draft']['stages'])];
        $e['working_revision']=bin2hex(random_bytes(16));$e['guide']=['screen'=>'home'];
    } elseif ($action==='stage_back' && $screen==='campaign_stage_copy_select') {
        achbotCommercialExit($cached,$e,false,$now);return true;
    } elseif ($action==='stage_back') {
        $e['guide']=match($screen) {
            'campaign_stage_list'=>['screen'=>'home'],
            'campaign_stage_remove'=>['screen'=>'campaign_stage_detail','index'=>$i],
            default=>['screen'=>'campaign_stage_list','page'=>0]};
    } elseif (in_array($screen,['campaign_stage_list','campaign_stage_reminder','campaign_stage_copy_select'],true) && preg_match('/^stage_page_([0-9]+)$/D',$action,$m)) {
        $e['guide']['page']=min((int)$m[1],max(0,intdiv(count($stages)-1,10)));
    } elseif (in_array($screen,['campaign_stage_detail','campaign_stage_remove'],true) && isset($stages[$i]) &&
        preg_match('/^stage_dep_page_([0-9]+)$/D',$action,$m)) {
        $labels=achbotCampaignStageDependentLabels($stages[$i]['key'],$stages);
        $e['guide']['dep_page']=min((int)$m[1],max(0,intdiv(count($labels)-1,10)));
    } elseif ($screen==='campaign_stage_list' && $action==='stage_add') {
        achbotCampaignStageOpen($cached,$e,achbotCampaignStageNew(),null,$now);return true;
    } elseif ($screen==='campaign_stage_list' && $action==='stage_reminder' && $stages) {
        $e['guide']=['screen'=>'campaign_stage_reminder','page'=>0];
    } elseif ($screen==='campaign_stage_list' && preg_match('/^stage_open_([0-9]+)$/D',$action,$m) && isset($stages[(int)$m[1]])) {
        $e['guide']=['screen'=>'campaign_stage_detail','index'=>(int)$m[1]];
    } elseif ($screen==='campaign_stage_reminder' && preg_match('/^stage_reminder_([0-9]+)$/D',$action,$m) && isset($stages[(int)$m[1]])) {
        $e['guide']=['screen'=>'campaign_stage_list','page'=>0];
        achbotCampaignStageOpen($cached,$e,achbotCampaignStageNew(true,$stages[(int)$m[1]]['key']),null,$now);return true;
    } elseif ($screen==='campaign_stage_detail' && isset($stages[$i]) && $action==='stage_edit' && !$terminal) {
        achbotCampaignStageOpen($cached,$e,$stages[$i],$i,$now);return true;
    } elseif ($screen==='campaign_stage_detail' && isset($stages[$i]) && $action==='stage_copy') {
        $s=$stages[$i];$s['key']=bin2hex(random_bytes(16));$s['revision']=null;
        $s['message']['title']=achbotPromotionDraftCopyTitle($s['message']['title']);
        $e['guide']=['screen'=>'campaign_stage_list','page'=>0];
        achbotCampaignStageOpen($cached,$e,$s,null,$now);return true;
    } elseif ($screen==='campaign_stage_detail' && isset($stages[$i]) && $action==='stage_remove' && !$terminal) {
        $e['guide']['screen']='campaign_stage_remove';
    } elseif ($screen==='campaign_stage_remove' && isset($stages[$i]) && $action==='stage_remove_confirm' && !$terminal) {
        array_splice($stages,$i,1);$e['draft']['stages']=$stages;$e['working_revision']=bin2hex(random_bytes(16));
        $e['guide']=['screen'=>'campaign_stage_list','page'=>0];
    } else throw new DomainException('campaign_stage_stale');
    achbotCommercialShow($cached,$e,true,$now);return true;
}
function achbotCampaignStageWorkingValue(array $e): array {
    return array_replace($e['campaign_stage'],['message'=>$e['draft']]);
}
function achbotCampaignStageReturn(array $cached,array $e,bool $save,int $now): void {
    $parent=$e['campaign_parent'];$stages=$parent['draft']['stages']??[];
    if ($save) {
        $s=achbotCampaignStageWorkingValue($e);$i=$e['stage_index'];
        if ($i===null) $stages[]=$s;
        elseif (($stages[$i]['key']??null)===$s['key']) $stages[$i]=$s;
        else throw new DomainException('campaign_stage_stale');
        $parent['draft']['stages']=$stages;$parent['working_revision']=bin2hex(random_bytes(16));
        $parent['guide']=['screen'=>'campaign_stage_list','page'=>intdiv($i??(count($stages)-1),10)];
    }
    achbotCommercialShow($cached,$parent,true,$now);
}
function achbotCampaignStageComposerView(mysqli $db,array $e,int $now): ?array {
    $screen=$e['screen'];$s=achbotCampaignStageWorkingValue($e);$t=$s['timing'];
    if ($screen!=='home' && !str_starts_with($screen,'stage_')) return null;
    $rows=[];$blocks=[];$title=achbotMessage('payment.campaigns.stages');
    $add=static function(string $label,string $action) use($e,&$rows):void {$rows[]=achbotBroadcastWorkingRow($e,$label,$action);};
    if ($screen==='home') {
        $blocks=achbotBroadcastWorkingSummary($db,$e['draft'],$now,null,achbotMessage('payment.campaigns.stage_once'));
        $blocks[]=Rich\paragraph(achbotCampaignStageTimingLabel($t).' — '.achbotMessage('payment.campaigns.stage_admission_window').': '.achbotPromotionDurationLabel($t['grace_seconds']));
        $blocks[]=Rich\paragraph(implode("\n",achbotCampaignStageConditionLabel($s['conditions'],$e['campaign_parent']['draft']['stages']??[])));
        foreach (achbotCampaignStageDependencyReview($s['key'],$e['campaign_parent']['draft']['stages']??[],false) as $line)
            $blocks[]=Rich\paragraph($line);
        foreach (['title'=>achbotMessage('broadcast.composer.title'),'content'=>achbotMessage('broadcast.composer.content'),'audience'=>achbotMessage('broadcast.composer.audience'),'purpose'=>achbotMessage('broadcast.composer.purpose')] as $a=>$label) $add($label,$a);
        $add(achbotMessage('payment.campaigns.stage_send_conditions'),'stage_conditions');
        $add(achbotMessage('broadcast.composer.schedule'),'stage_schedule');
        if ($e['draft']['purpose']==='marketing' && !in_array($e['draft']['content']['type'],['draft','forwardall'],true)) $add(achbotMessage('broadcast.auto.tracking_menu'),'tracking');
        $add(achbotMessage('broadcast.auto.preview'),'stage_preview');
        $add(achbotMessage('payment.campaigns.stage_apply_draft'),'save');
    } elseif ($screen==='stage_schedule') {
        $title=achbotMessage('broadcast.composer.schedule');$blocks[]=Rich\paragraph(achbotCampaignStageTimingLabel($t));
        $blocks[]=Rich\paragraph(achbotMessage('payment.campaigns.stage_admission_window').': '.achbotPromotionDurationLabel($t['grace_seconds']));
        $add(achbotMessage('broadcast.auto.date'),'stage_date');
        foreach (['start','end'] as $a) $add(achbotMessage($a==='start'?'payment.campaigns.stage_start':'payment.campaigns.stage_end'),'stage_anchor_'.$a);
        $add(achbotMessage('payment.campaigns.stage_admission_window'),'stage_grace');
    } elseif ($screen==='stage_anchor') {
        $title=achbotMessage('payment.campaigns.stage_offset_title');
        foreach (['before','after','exact'] as $a) $add(achbotMessage(match($a){'before'=>'payment.campaigns.stage_before_choice','after'=>'payment.campaigns.stage_after_choice',default=>'payment.campaigns.stage_exact_choice'}),'stage_offset_'.$a);
    } elseif ($screen==='stage_units') {
        $title=achbotMessage('broadcast.composer.duration');
        foreach (achbotBroadcastWorkingDurations() as $u=>$seconds) $add(achbotCampaignStageUnitLabel($u),'stage_unit_'.$u);
    } elseif ($screen==='stage_date') $blocks[]=Rich\paragraph(achbotMessage('broadcast.auto.date_prompt'));
    elseif ($screen==='stage_duration') $blocks[]=Rich\paragraph(achbotMessage('broadcast.composer.duration_prompt',['unit'=>achbotCampaignStageUnitLabel($e['stage_unit'])]));
    else throw new DomainException('campaign_stage_stale');
    $add(achbotMessage('legacy_buttons.back_button'),'back');
    return [Rich\document([Rich\heading($title,1),...$blocks]),achbotPromotionKeyboard($rows)];
}
function achbotCampaignStageComposerAction(array $cached,array &$e,string $a,int $now): bool {
    $screen=$e['screen'];$t=&$e['campaign_stage']['timing'];
    if ($screen==='home') {
        if ($a==='save') {achbotCampaignStageReturn($cached,$e,true,$now);return true;}
        if ($a==='back') {
            if (!hash_equals($e['stage_baseline'],achbotServiceJson(achbotCampaignStageWorkingValue($e)))&&empty($e['exit_confirm'])) {
                $e['exit_confirm']=true;
                if (!achbotPromotionEditorTransition($cached,$e,null,'broadcastCompose')) throw new DomainException('broadcast_draft_stale');
                alert(achbotMessage('payment.customer_groups.unsaved_exit'),true);return true;
            }
            achbotCampaignStageReturn($cached,$e,false,$now);return true;
        }
        unset($e['exit_confirm']);
        if ($a==='stage_preview') {
            $job=achbotBroadcastWorkingJob($e['draft']);
            if ($job['type']==='draft' || !achbotBroadcastDispatchContentAvailable($job) || !achbotBroadcastPresentContent($job,(int)$GLOBALS['from_id']))
                throw new DomainException('broadcast_preview_content_unconfirmed');
            alert(achbotMessage('payment.campaigns.stage_private_preview'),true);return true;
        }
        if ($a==='stage_conditions') {
            $group=achbotGroupWorking(['mode'=>'segment','id'=>null,'revision'=>null,'title'=>'','definition'=>$e['campaign_stage']['conditions']??['kind'=>'everyone']]);
            $group['campaign_stage_parent']=$e;
            achbotGroupRouteShow($cached,$group,true,$now);return true;
        }
        if ($a==='stage_schedule') $e['screen']='stage_schedule';
        elseif (in_array($a,['title','content','audience','purpose','tracking'],true)) return false;
        else throw new DomainException('campaign_stage_stale');
    } elseif (!str_starts_with($screen,'stage_')) return false;
    elseif ($a==='back') $e['screen']=match($screen) {
        'stage_schedule'=>'home','stage_anchor','stage_date'=>'stage_schedule',
        'stage_units'=>$e['stage_amount']==='grace'?'stage_schedule':'stage_anchor','stage_duration'=>'stage_units',
        default=>throw new DomainException('campaign_stage_stale')};
    elseif ($screen==='stage_schedule' && $a==='stage_date') $e['screen']='stage_date';
    elseif ($screen==='stage_schedule' && preg_match('/^stage_anchor_(start|end)$/D',$a,$m)) {$e['stage_anchor']=$m[1];$e['screen']='stage_anchor';}
    elseif ($screen==='stage_schedule' && $a==='stage_grace') {$e['stage_amount']='grace';$e['screen']='stage_units';}
    elseif ($screen==='stage_anchor' && $a==='stage_offset_exact') {$t['anchor']=$e['stage_anchor'];$t['value']=0;$e['screen']='stage_schedule';}
    elseif ($screen==='stage_anchor' && preg_match('/^stage_offset_(before|after)$/D',$a,$m)) {$e['stage_amount']=$m[1];$e['screen']='stage_units';}
    elseif ($screen==='stage_units' && preg_match('/^stage_unit_(minute|hour|day|week)$/D',$a,$m)) {$e['stage_unit']=$m[1];$e['screen']='stage_duration';}
    else throw new DomainException('campaign_stage_stale');
    achbotBroadcastWorkingShow($cached,$e,true,$now);return true;
}
function achbotCampaignStageComposerInput(array &$e,string $text): bool {
    $t=&$e['campaign_stage']['timing'];
    if ($e['screen']==='stage_date') {$t['anchor']='absolute';$t['value']=achbotAutomationInputValue('date',$text);}
    elseif ($e['screen']==='stage_duration') {
        $v=achbotBroadcastWorkingDurationValue('grace',$e['stage_unit'],$text);
        if ($e['stage_amount']==='grace') $t['grace_seconds']=$v;
        else {$t['anchor']=$e['stage_anchor'];$t['value']=$e['stage_amount']==='before'?-$v:$v;}
    } else return false;
    $e['screen']='stage_schedule';return true;
}
function achbotCampaignStagePrior(array $e): array {
    $parent=$e['campaign_stage_parent'];
    return array_slice($parent['campaign_parent']['draft']['stages']??[],0,$parent['stage_index']??PHP_INT_MAX);
}
function achbotCampaignStagePreviewSections(mysqli $db,array $plan,array $draft,int $now,array $counts,array $times): array {
    $sections=[];$stages=$draft['stages']??[];
    foreach ($plan['items'] as $item) {
        $s=$item['stage'];
        $time=$times[$s['key']];
        $date=['date'=>achbotAutomationDate($time['start'])];
        $lines=[achbotCampaignStageTimingLabel($s['timing']),
            $time['relative']?achbotMessage('payment.campaigns.stage_estimated_date',$date):achbotMessage('payment.campaigns.stage_resolved_date',$date),
            achbotMessage('payment.campaigns.stage_admission_window').': '.achbotPromotionDurationLabel($s['timing']['grace_seconds']),
            achbotBroadcastWorkingPurpose($s['message']['purpose']),
            Rich\label('audience').': '.achbotBroadcastWorkingGroup($db,$s['message']['group'],$now),
            isset($counts[$s['key']])?achbotMessage('payment.campaigns.stage_estimate',['count'=>number_format($counts[$s['key']])]):achbotMessage('payment.campaigns.stage_count_pending'),
            ...achbotCampaignStageConditionLabel($s['conditions'],$stages)];
        if (!$item['terminal']) array_push($lines,...achbotCampaignStageDependencyReview($s['key'],$stages));
        if (!$item['terminal'] && $time['after_end']) $lines[]=achbotMessage('payment.campaigns.stage_expired_offer_warning');
        if (!$item['terminal'] && $time['elapsed']) $lines[]=achbotMessage('payment.promotions.copy_past_schedule');
        $sections[]=['heading'=>achbotCampaignStageLabel($s,$item['position']),'lines'=>$lines];
    }
    foreach ($plan['removals'] as $record) {
        $sections[]=['heading'=>achbotCampaignStageLabel($record['stage'],(int)$record['rule']['campaign_stage_position']),
            'lines'=>[achbotMessage('payment.campaigns.stage_remove_note')]];
    }
    return $sections;
}

/** The one-shot rule is finished after admission, not after delivery.
 * Project the native outcome snapshot, including retained aggregates. */
function achbotCampaignStageDeliveryStatus(int $state,array $report): string {
    $c=$report['counts'];
    if ($state===4) $status=stateFa($state);
    elseif ($state===1 || $state===2 || $c['pending'] || $c['sending'] || $c['deferred'])
        $status=achbotMessage($state===1?'payment.campaigns.stage_delivery_pending':'payment.campaigns.stage_delivery_running');
    elseif ($report['total']===null || ($c['unknown'] && !$c['acknowledged']))
        $status=achbotMessage('payment.campaigns.stage_delivery_unknown');
    elseif ($report['total']===0) $status=achbotMessage('payment.campaigns.stage_delivery_empty');
    elseif ($c['acknowledged']===$report['total']) $status=achbotMessage('payment.campaigns.stage_delivery_complete');
    elseif ($c['acknowledged']>0) $status=achbotMessage('payment.campaigns.stage_delivery_partial');
    else $status=achbotMessage('payment.campaigns.stage_delivery_none');
    if (($c['unknown'] || $report['total']===null) && $status!==achbotMessage('payment.campaigns.stage_delivery_unknown'))
        $status.=' — '.achbotMessage('payment.campaigns.stage_delivery_unknown');
    if ($state===4 && $c['sending']) $status.=' — '.achbotMessage('payment.campaigns.stage_delivery_running');
    return $status;
}

function achbotCampaignStageTimeline(mysqli $db,int $id,int $page,int $now): array {
    $parent=achbotPromotionAdminRule($db,$id,'campaign');
    if (!$parent) throw new DomainException('promotion_missing');
    $records=array_values(achbotCampaignStageRecords($db,$id));$page=min($page,max(0,intdiv(count($records)-1,10)));
    $blocks=[Rich\heading(achbotMessage('payment.campaigns.stages').' — '.$parent['title'],1)];$rows=[];
    foreach (array_slice($records,$page*10,10,true) as $i=>$record) {
        $rule=$record['rule'];$s=$record['stage'];$state=$rule['state'];
        $label=achbotCampaignStageLabel($s,$i);
        $paused=(int)$parent['is_active']===0 && $state==='active' && $parent['ended_at']===null && $parent['archived_at']===null;
        $status=achbotAutomationStatusLabel($paused?'paused':$state);
        $lines=[$status,achbotAutomationDate((int)$rule['start_at'])];
        $occ=achbotProviderRow($db,'SELECT id,state,audience_snapshot FROM send_list WHERE automation_id=? ORDER BY id DESC LIMIT 1','i',[(int)$rule['id']]);
        if ($occ) {
            $lines[0]=achbotCampaignStageDeliveryStatus((int)$occ['state'],achbotBroadcastOutcomeCounts($db,(int)$occ['id']));
            $ob=achbotBroadcastDraftSnapshot($occ)['observations']??null;
            if ($ob!==null) $lines[]=achbotMessage('payment.campaigns.stage_unknown_count',['count'=>$ob['unknown']]);
        } elseif ($rule['reason']!==null) $lines[]=achbotMessage(match($rule['reason']){
            'stage_waiting_prerequisite'=>'payment.campaigns.stage_waiting',
            'stage_prerequisite_unavailable'=>'payment.campaigns.stage_prerequisite_missing',
            'stage_grace_expired'=>'payment.campaigns.stage_expired',
            'stage_removed'=>'payment.campaigns.stage_removed',
            'campaign_ended'=>'payment.campaigns.stage_parent_ended',
            default=>'broadcast.auto.review_required'});
        if ($rule['next_due']!==null && !$paused && $state==='active') $lines[]=achbotMessage('broadcast.auto.next_dispatch').': '.achbotAutomationDate((int)$rule['next_due']);
        $blocks[]=Rich\heading($label);$blocks[]=Rich\paragraph(implode("\n",$lines));
        $rows[]=achbotBroadcastCleanupButton(achbotPromotionEditorLabel($label,64),'broadcastAutoRule_'.$rule['id']);
    }
    if ($page>0) $rows[]=achbotBroadcastCleanupButton('‹ '.$page,'promoStageTimeline_'.$id.'_'.($page-1));
    if (($page+1)*10<count($records)) $rows[]=achbotBroadcastCleanupButton(($page+2).' ›','promoStageTimeline_'.$id.'_'.($page+1));
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.refresh_status'),'promoStageTimeline_'.$id.'_'.$page);
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'promoView_campaign_'.$id);
    return [Rich\document($blocks),achbotPromotionKeyboard($rows)];
}
