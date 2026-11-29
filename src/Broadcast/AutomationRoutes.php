<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Automation.php';
require_once __DIR__.'/AdvertisingReports.php';
require_once __DIR__.'/HistoryCleanupRoutes.php';

function achbotAutomationDate(int $stamp): string {
    return $stamp>0?(new DateTimeImmutable('@'.$stamp))->setTimezone(new DateTimeZone('Asia/Tehran'))->format('Y-m-d H:i'):achbotMessage('broadcast.auto.unset');
}
function achbotAutomationDuration(int $seconds): string {
    if ($seconds===0) return achbotMessage('broadcast.auto.no_interval');
    return achbotMessage('broadcast.auto.duration',['minutes'=>number_format($seconds/60,$seconds%60===0?0:2)]);
}
function achbotAutomationModeLabel(array $c): string {
    return $c['mode']==='condition'?achbotMessage('broadcast.auto.condition'):
        ($c['period_seconds']>0?achbotMessage('broadcast.auto.repeat'):achbotMessage('broadcast.auto.once'));
}
function achbotAutomationStatusLabel(string $s): string {
    return match($s) {
        'active'=>achbotMessage('broadcast.auto.active'),
        'paused'=>achbotMessage('broadcast.auto.paused'),
        'review'=>achbotMessage('broadcast.auto.review_required'),
        'finished'=>achbotMessage('broadcast.auto.finished'),
        'ended'=>achbotMessage('broadcast.auto.ended'),
        'archived'=>achbotMessage('broadcast.auto.archived'),
        default=>throw new DomainException('automation_state')
    };
}
function achbotAutomationSummary(array $job,array $c,array $snapshot,?int $count=null): string {
    $group=$snapshot['kind']==='segment'?$snapshot['title']:groupFa($snapshot['group']);
    $body=achbotMessageHtml('broadcast.auto.summary',[
        'name'=>$job['title'],'group'=>$group,'mode'=>achbotAutomationModeLabel($c),'start'=>achbotAutomationDate($c['start_at'])]);
    $body.="\n".($c['mode']==='condition'?achbotMessageHtml('broadcast.auto.condition_summary',[
        'cooldown'=>$c['cooldown_seconds']===0?achbotMessage('broadcast.auto.episode'):achbotAutomationDuration($c['cooldown_seconds'])]):
        achbotMessageHtml('broadcast.auto.schedule_summary',[
        'period'=>$c['period_seconds']===0?achbotMessage('broadcast.auto.once'):achbotAutomationDuration($c['period_seconds']),
        'grace'=>achbotAutomationDuration($c['grace_seconds'])]));
    if ($count!==null && is_string($job['text']??null) && trim($job['text'])!=='') $body.="\n".achbotMessageHtml('broadcast.auto.content',[
        'content'=>mb_strimwidth($job['text'],0,500,'…','UTF-8')]);
    if ($count!==null) $body.="\n".achbotMessageHtml('broadcast.auto.estimate',['count'=>number_format($count)]);
    $w=achbotAdWindows($job);
    $body.="\n".($w===null?achbotMessage('broadcast.auto.tracking_off'):achbotMessageHtml('broadcast.auto.tracking_on',[
        'track'=>achbotAutomationDuration($w['track']),'attribute'=>achbotAutomationDuration($w['attribute'])]));
    return $body;
}
function achbotAutomationDraftView(mysqli $db,int $actor,?int $message,int $id): void {
    $job=achbotAutomationReadDraft($db,$id);
    if (!$job) throw new DomainException('automation_draft_stale');
    $r=achbotAutomationDraftRevision($job);$c=achbotAutomationDraftConfig($job);
    $rows=[];$body=achbotMessage('broadcast.auto.choose_mode');
    $selected=$c===null?'now':($c['mode']==='condition'?'condition':($c['period_seconds']>0?'repeat':'once'));
    foreach (['now'=>achbotMessage('broadcast.auto.immediate'),'once'=>achbotMessage('broadcast.auto.once'),'repeat'=>achbotMessage('broadcast.auto.repeat'),
        'condition'=>achbotMessage('broadcast.auto.condition')] as $mode=>$label)
        $rows[]=achbotBroadcastCleanupButton(($mode===$selected?'✅ ':'').$label,'broadcastAutoMode_'.$mode.'_'.$id.'_'.$r);
    if ($c!==null) {
        $body=achbotAutomationSummary($job,$c,achbotBroadcastDraftSnapshot($job))."\n\n".$body;
        if ($c['mode']==='schedule') {
            $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.date'),'broadcastAutoInput_date_'.$id.'_'.$r);
            if ($c['period_seconds']>0) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.period'),'broadcastAutoInput_period_'.$id.'_'.$r);
            $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.grace'),'broadcastAutoInput_grace_'.$id.'_'.$r);
        } else $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.cooldown'),'broadcastAutoInput_cooldown_'.$id.'_'.$r);
        if ($c['start_at']>0) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.preview'),'broadcastAutoPreview_'.$id);
    }
    if ($job['type']!=='forwardall') {
        $windows=achbotAdWindows($job);$on=$windows!==null;
        if ($c===null) $body.="\n\n".($on?achbotMessageHtml('broadcast.auto.tracking_on',[
            'track'=>achbotAutomationDuration($windows['track']),'attribute'=>achbotAutomationDuration($windows['attribute'])]):achbotMessage('broadcast.auto.tracking_off'));
        $rows[]=achbotBroadcastCleanupButton(achbotMessage($on?'broadcast.auto.disable_tracking':'broadcast.auto.enable_tracking'),'broadcastAutoTrack_'.($on?'off':'on').'_'.$id.'_'.$r);
        if ($on) {
            $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.track_window'),'broadcastAutoInput_track_'.$id.'_'.$r);
            $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.attribute_window'),'broadcastAutoInput_attribute_'.$id.'_'.$r);
        }
    } else $body.="\n\n".achbotMessage('broadcast.auto.forward_unmeasurable');
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.saved_draft'),'broadcastAutoDrafts_0');
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastPreview_'.$id);
    achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
}
function achbotAutomationTransition(mysqli $db,int $actor,int $primary,array $cached,$update,callable $action): void {
    if (\AchBot\Telegram\Conversation\transitionEditor($db,$actor,$cached,'none',null,
        static function(mysqli $db) use($actor,$primary,$action): void {
            if (achbotAutomationActor($db,$actor,$primary,true)===null) throw new DomainException('automation_denied');
            $action($db);
        },$update)===null) throw new DomainException('automation_editor_stale');
}
function achbotAutomationInputValue(string $field,string $text): int {
    $text=strtr(trim($text),array_combine(preg_split('//u',"\u{06F0}\u{06F1}\u{06F2}\u{06F3}\u{06F4}\u{06F5}\u{06F6}\u{06F7}\u{06F8}\u{06F9}\u{0660}\u{0661}\u{0662}\u{0663}\u{0664}\u{0665}\u{0666}\u{0667}\u{0668}\u{0669}",-1,PREG_SPLIT_NO_EMPTY),str_split('01234567890123456789')));
    if ($field==='date') {
        $d=DateTimeImmutable::createFromFormat('!Y-m-d H:i',$text,new DateTimeZone('Asia/Tehran'));
        if (!$d || $d->format('Y-m-d H:i')!==$text || $d->getTimestamp()<=0) throw new DomainException('automation_date');
        return $d->getTimestamp();
    }
    $n=filter_var($text,FILTER_VALIDATE_INT,['options'=>['min_range'=>in_array($field,['grace','cooldown'],true)?0:1,'max_range'=>intdiv(PHP_INT_MAX,60)]]);
    if ($n===false) throw new DomainException('automation_minutes');
    return $n*60;
}
function achbotAutomationListView(mysqli $db,int $actor,?int $message,string $type,int $after): void {
    $draft=$type==='draft';
    $q=achbotBroadcastQuery($db,$draft?
        "SELECT id,title FROM send_list WHERE id>? AND state=0 AND type<>'draft' AND delivery_purpose='marketing' ORDER BY id LIMIT 21":
        "SELECT a.id,a.state,s.title FROM broadcast_automations a JOIN send_list s ON s.id=a.template_job_id WHERE a.id>? AND a.state".($type==='archived'?"='archived'":"<>'archived'")." ORDER BY a.id LIMIT 21",[$after]);
    $items=$q->fetch_all(MYSQLI_ASSOC);$q->free();$more=count($items)>20;if ($more) array_pop($items);
    $rows=[];
    foreach ($items as $row) $rows[]=achbotBroadcastCleanupButton(mb_strimwidth((string)$row['title'],0,48,'…','UTF-8').
        ($draft?'':' · '.achbotAutomationStatusLabel($row['state'])),($draft?'broadcastAutoDraft_':'broadcastAutoRule_').$row['id']);
    $prefix=$draft?'broadcastAutoDrafts_':($type==='archived'?'broadcastAutoArchived_':'broadcastAutoList_');
    if ($more) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.next_segments'),$prefix.end($items)['id']);
    if ($after>0) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.first_segments'),$prefix.'0');
    if ($type==='rule') $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.archive_list'),'broadcastAutoArchived_0');
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$type==='archived'?'broadcastAutoList_0':'message2All');
    achbotBroadcastCleanupEmit($actor,$message,achbotMessage($draft?'broadcast.auto.drafts':($type==='archived'?'broadcast.auto.archive_list':'broadcast.auto.rules')).(!$items?"\n".achbotMessage('broadcast.auto.empty'):''),$rows);
}
function achbotAutomationRuleView(mysqli $db,int $actor,?int $message,int $id,int $before=0): void {
    $rule=achbotProviderRow($db,'SELECT * FROM broadcast_automations WHERE id=?','i',[$id]);
    $job=$rule?achbotProviderRow($db,'SELECT * FROM send_list WHERE id=?','i',[(int)$rule['template_job_id']]):null;
    if (!$job) throw new DomainException('automation_rule_missing');
    $body=achbotAutomationSummary($job,achbotAutomationRuleConfig($rule),achbotBroadcastDraftSnapshot($job)).
        "\n\n".achbotMessageHtml('broadcast.auto.rule_state',['state'=>achbotAutomationStatusLabel($rule['state']),
        'next'=>$rule['next_due']===null?achbotMessage('broadcast.auto.no_interval'):achbotAutomationDate((int)$rule['next_due']),
        'skipped'=>number_format((int)$rule['skipped_occurrences'])]);
    $rows=[];
    if ($rule['state']==='active') $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.pause'),'broadcastAutoPause_'.$id.'_'.$rule['revision']);
    elseif (in_array($rule['state'],['paused','review'],true))
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.review_resume'),'broadcastAutoReview_'.$id);
    if (in_array($rule['state'],['active','paused','review'],true))
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.end_rule'),'broadcastAutoA_e_'.$id.'_'.$rule['revision']);
    elseif (in_array($rule['state'],['ended','finished'],true))
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.archive_rule'),'broadcastAutoA_a_'.$id.'_'.$rule['revision']);
    $q=achbotBroadcastQuery($db,'SELECT id,occurrence_at,state FROM send_list WHERE automation_id=?'.
        ($before>0?' AND id<?':'').' ORDER BY id DESC LIMIT 11',$before>0?[$id,$before]:[$id]);
    $occurrences=$q->fetch_all(MYSQLI_ASSOC);$q->free();$more=count($occurrences)>10;
    if ($more) array_pop($occurrences);
    foreach ($occurrences as $occ) {
        $rows[]=achbotBroadcastCleanupButton(achbotAutomationDate((int)$occ['occurrence_at']).' · '.achbotMessage('broadcast.auto.report'),
            'broadcastAdReport_'.$occ['id'].'_r'.$id.'_'.$before);
    }
    if ($more) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.older_occurrences'),'broadcastAutoRule_'.$id.'_'.end($occurrences)['id']);
    if ($before>0) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.latest_occurrences'),'broadcastAutoRule_'.$id);
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$rule['state']==='archived'?'broadcastAutoArchived_0':'broadcastAutoList_0');
    achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
}
function achbotAdReportView(mysqli $db,int $actor,?int $message,int $id,string $back): void {
    $report=achbotAdReport($db,$id);
    $body=achbotMessage('broadcast.auto.report')."\n\n".htmlspecialchars(achbotBroadcastOutcomeText($report['outcome']),ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');
    if (!$report['measurable']) $body.="\n\n".achbotMessage('broadcast.auto.unmeasurable');
    else {
        $c=$report['conversion'];
        $rate=static fn(?array $r): string=>$r===null?achbotMessage('broadcast.auto.unavailable'):number_format($r['numerator']/$r['denominator']*100,1).'%';
        $body.="\n\n".achbotMessageHtml('broadcast.auto.conversion',[
            'ack'=>number_format($report['tracked_ack']),'entry'=>number_format($report['unique_entry']),
            'entry_rate'=>$rate($report['entry_rate']),'funded_rate'=>$rate($report['funded_rate']),
            'admitted'=>number_format($c['admitted']),'funded'=>number_format($c['funded']),
            'paid_orders'=>number_format($c['paid_operations']),'zero'=>number_format($c['zero_operations']),
            'completed'=>number_format($c['completed']),'unique_funded'=>number_format($c['unique_funded']),
            'unique_completed'=>number_format($c['unique_completed']),'paid'=>number_format($c['paid']),
            'refund'=>number_format($c['refunded']),'net'=>number_format($c['net']),'unknown'=>number_format($c['unknown'])]);
        $body.="\n".achbotMessageHtml('broadcast.auto.tracking_on',['track'=>achbotAutomationDuration($report['windows']['track']),
            'attribute'=>achbotAutomationDuration($report['windows']['attribute'])]);
        if (!$report['evidence_complete']) $body.="\n".achbotMessage('broadcast.auto.evidence_incomplete');
    }
    $rows=[];
    $job=achbotProviderRow($db,'SELECT state FROM send_list WHERE id=?','i',[$id]);
    if ($job && in_array((int)$job['state'],[1,2],true))
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.stop_current'),'broadcastAutoStopAsk_'.$id);
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$back);
    achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
}
function achbotAutomationHandle(mysqli $db,int $actor,int $primary,array $cached,$update): bool {
    $action=$update->callback_query->data??null;$text=$update->message->text??null;
    if (is_string($action) && preg_match('/^cancelBroadcast([1-9][0-9]*)$/D',$action,$legacy)) $action='broadcastAutoStopAsk_'.$legacy[1];
    $cb=is_string($action) && (str_starts_with($action,'broadcastAuto')||str_starts_with($action,'broadcastAdReport_'));
    $input=is_string($text) && !isset($update->callback_query) &&
        preg_match('/^broadcastAutoInput_(date|period|grace|cooldown|track|attribute)_([1-9][0-9]*)_([a-f0-9]{16})$/D',(string)($cached['step']??''),$i);
    if (!$cb&&!$input) return false;
    if ($input && $text===achbotMessage('legacy_buttons.cancel')) return false;
    $frame=\AchBot\Telegram\Conversation\source($update,$actor,$cb);
    if (!$frame || ($cb&&!\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id)) ||
        !achbotAdminCanFor($db,$actor,$primary,'operations')) return true;
    $message=$cb?$frame->message_id:null;$now=time();
    $back='message2All';$jobId=null;
    try {
        if ($input) {
            $field=$i[1];$jobId=(int)$i[2];$rev=$i[3];$value=achbotAutomationInputValue($field,$text);
            if (\AchBot\Telegram\Conversation\editorOpeningGeneration($cached)===null) throw new DomainException('automation_editor_stale');
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db) use($actor,$primary,$jobId,$rev,$field,$value,$now): void {
                $job=achbotAutomationReadDraft($db,$jobId,true);
                if (!$job || !hash_equals(achbotAutomationDraftRevision($job),$rev)) throw new DomainException('automation_draft_stale');
                if (in_array($field,['track','attribute'],true)) {
                    $w=achbotAdWindows($job);if (!$w) throw new DomainException('ad_config_stale');
                    achbotAdConfigureLocked($db,$actor,$primary,$jobId,$field==='track'?$value:$w['track'],$field==='attribute'?$value:$w['attribute'],$now);
                } else {
                    $c=achbotAutomationDraftConfig($job);if (!$c) throw new DomainException('automation_draft_stale');
                    $c[match($field){'date'=>'start_at','period'=>'period_seconds','grace'=>'grace_seconds','cooldown'=>'cooldown_seconds'}]=$value;
                    achbotAutomationSaveDraftLocked($db,$actor,$primary,$jobId,$rev,$c);
                }
            });
            achbotAutomationDraftView($db,$actor,null,$jobId);
        } elseif (preg_match('/^broadcastAuto(Drafts|List|Archived)_([0-9]+)$/D',$action,$m))
            achbotAutomationListView($db,$actor,$message,match($m[1]){'Drafts'=>'draft','Archived'=>'archived',default=>'rule'},(int)$m[2]);
        elseif (preg_match('/^broadcastAutoDraft_([1-9][0-9]*)$/D',$action,$m)) {
            $jobId=(int)$m[1];
            if (str_starts_with((string)($cached['step']??''),'broadcastAutoInput_'))
                achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db):void{});
            achbotAutomationDraftView($db,$actor,$message,$jobId);
        } elseif (preg_match('/^broadcastAutoMode_(now|once|repeat|condition)_([1-9][0-9]*)_([a-f0-9]{16})$/D',$action,$m)) {
            $jobId=(int)$m[2];$mode=$m[1];$rev=$m[3];
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db) use($actor,$primary,$jobId,$mode,$rev,$now): void {
                $job=achbotAutomationReadDraft($db,$jobId,true);
                if (!$job || !hash_equals(achbotAutomationDraftRevision($job),$rev)) throw new DomainException('automation_draft_stale');
                if ($mode==='now') {achbotAutomationSaveDraftLocked($db,$actor,$primary,$jobId,$rev,null);return;}
                $old=achbotAutomationDraftConfig($job);$condition=$mode==='condition';
                $c=['mode'=>$condition?'condition':'schedule',
                    'start_at'=>$condition?(($old['mode']??null)==='condition'?$old['start_at']:$now):(($old['mode']??null)==='schedule'?$old['start_at']:0),
                    'period_seconds'=>$mode==='repeat'?(($old['period_seconds']??0)>0?$old['period_seconds']:86400):0,
                    'grace_seconds'=>$condition?0:(($old['mode']??null)==='schedule'?$old['grace_seconds']:300),
                    'cooldown_seconds'=>$condition?($old['cooldown_seconds']??0):0];
                achbotAutomationSaveDraftLocked($db,$actor,$primary,$jobId,$rev,$c);
            });
            achbotAutomationDraftView($db,$actor,$message,$jobId);
        } elseif (preg_match('/^broadcastAutoTrack_(on|off)_([1-9][0-9]*)_([a-f0-9]{16})$/D',$action,$m)) {
            $jobId=(int)$m[2];$rev=$m[3];$seconds=$m[1]==='on'?604800:null;
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db) use($actor,$primary,$jobId,$rev,$seconds,$now):void {
                $job=achbotAutomationReadDraft($db,$jobId,true);
                if (!$job || !hash_equals(achbotAutomationDraftRevision($job),$rev)) throw new DomainException('automation_draft_stale');
                achbotAdConfigureLocked($db,$actor,$primary,$jobId,$seconds,$seconds,$now);
            });
            achbotAutomationDraftView($db,$actor,$message,$jobId);
        } elseif (preg_match('/^broadcastAutoInput_(date|period|grace|cooldown|track|attribute)_([1-9][0-9]*)_([a-f0-9]{16})$/D',$action,$m)) {
            $jobId=(int)$m[2];$j=achbotAutomationReadDraft($db,$jobId);
            if (!$j || !hash_equals(achbotAutomationDraftRevision($j),$m[3]) || !achbotBroadcastOpenEditor($db,$actor,$primary,$cached,$action,$update)) throw new DomainException('automation_draft_stale');
            achbotBroadcastCleanupEmit($actor,$message,achbotMessage($m[1]==='date'?'broadcast.auto.date_prompt':
                (in_array($m[1],['grace','cooldown'],true)?'broadcast.auto.minutes_optional':'broadcast.auto.minutes_positive')),
                [achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastAutoDraft_'.$jobId)]);
        } elseif (preg_match('/^broadcastAutoPreview_([1-9][0-9]*)$/D',$action,$m)) {
            $jobId=(int)$m[1];$j=achbotAutomationReadDraft($db,$jobId);$c=$j?achbotAutomationDraftConfig($j):null;
            if (!$c) throw new DomainException('automation_draft_stale');
            $f=achbotAutomationPreview($db,$actor,$primary,$jobId,$c,$now);
            achbotBroadcastCleanupEmit($actor,$message,achbotAutomationSummary($j,$c,$f['snapshot'],$f['count'])."\n\n".achbotMessage('broadcast.auto.preview_note'),[
                achbotBroadcastCleanupButton(achbotMessage($c['mode']==='condition'?'broadcast.auto.activate':'broadcast.auto.register_schedule'),'broadcastAutoGo_'.$jobId.'_'.$f['token']),
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastAutoDraft_'.$jobId)]);
        } elseif (preg_match('/^broadcastAutoGo_([1-9][0-9]*)_([a-f0-9]{24})$/D',$action,$m)) {
            $jobId=(int)$m[1];$token=$m[2];$ruleId=null;
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db) use($actor,$primary,$jobId,$token,$now,&$ruleId):void {
                $j=achbotAutomationReadDraft($db,$jobId,true);$c=$j?achbotAutomationDraftConfig($j):null;
                if (!$c) throw new DomainException('automation_draft_stale');
                $ruleId=achbotAutomationConfirmLocked($db,$actor,$primary,$jobId,$c,$token,$now);
            });
            achbotAutomationRuleView($db,$actor,$message,$ruleId);
        } elseif (preg_match('/^broadcastAutoRule_([1-9][0-9]*)(?:_([0-9]+))?$/D',$action,$m)) achbotAutomationRuleView($db,$actor,$message,(int)$m[1],(int)($m[2]??0));
        elseif (preg_match('/^broadcastAutoA_(e|a)_([1-9][0-9]*)_([a-f0-9]{32})$/D',$action,$m)) {
            $id=(int)$m[2];$rule=achbotProviderRow($db,'SELECT state,revision FROM broadcast_automations WHERE id=?','i',[$id]);
            if (!$rule || !hash_equals($rule['revision'],$m[3])) throw new DomainException('automation_state_stale');
            achbotBroadcastCleanupEmit($actor,$message,achbotMessage($m[1]==='e'?'broadcast.auto.confirm_end':'broadcast.auto.confirm_archive'),[
                achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.confirm_transition'),'broadcastAutoD_'.$m[1].'_'.$id.'_'.$m[3]),
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastAutoRule_'.$id)]);
        } elseif (preg_match('/^broadcastAutoD_(e|a)_([1-9][0-9]*)_([a-f0-9]{32})$/D',$action,$m)) {
            $id=(int)$m[2];$rev=$m[3];$change=$m[1]==='e'?'end':'archive';
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static fn(mysqli $db)=>achbotAutomationStateLocked($db,$actor,$primary,$id,$rev,$change,$now));
            achbotAutomationRuleView($db,$actor,$message,$id);
        } elseif (preg_match('/^broadcastAutoStopAsk_([1-9][0-9]*)$/D',$action,$m)) {
            $id=(int)$m[1];
            $job=achbotProviderRow($db,'SELECT state,automation_id FROM send_list WHERE id=?','i',[$id]);
            if (!$job || !in_array((int)$job['state'],[1,2],true)) throw new DomainException('automation_state_stale');
            $back=$job['automation_id']===null?'h0':'r'.$job['automation_id'];
            achbotBroadcastCleanupEmit($actor,$message,achbotMessage('broadcast.auto.confirm_stop'),[
                achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.confirm_transition'),'broadcastAutoStop_'.$id),
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastAdReport_'.$id.'_'.$back)]);
        } elseif (preg_match('/^broadcastAutoStop_([1-9][0-9]*)$/D',$action,$m)) {
            $id=(int)$m[1];
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static fn(mysqli $db)=>achbotBroadcastCancelLocked($db,$actor,$primary,$id));
            $job=achbotProviderRow($db,'SELECT automation_id FROM send_list WHERE id=?','i',[$id]);
            achbotAdReportView($db,$actor,$message,$id,$job['automation_id']===null?'broadcastHistory_0':'broadcastAutoRule_'.$job['automation_id']);
        }
        elseif (preg_match('/^broadcastAutoPause_([1-9][0-9]*)_([a-f0-9]{32})$/D',$action,$m)) {
            $id=(int)$m[1];$rev=$m[2];
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static fn(mysqli $db)=>achbotAutomationStateLocked($db,$actor,$primary,$id,$rev,'pause',$now));
            achbotAutomationRuleView($db,$actor,$message,$id);
        } elseif (preg_match('/^broadcastAutoReview_([1-9][0-9]*)$/D',$action,$m)) {
            $id=(int)$m[1];$db->begin_transaction();
            try {$f=achbotAutomationReviewFacts($db,$actor,$primary,$id,$now,false);if (!$db->commit()) throw new RuntimeException('automation_review_commit');}
            catch (Throwable $e) {$db->rollback();throw $e;}
            achbotBroadcastCleanupEmit($actor,$message,achbotAutomationSummary($f['job'],$f['config'],$f['snapshot'],$f['count'])."\n\n".achbotMessage('broadcast.auto.preview_note'),[
                achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.resume'),'broadcastAutoResume_'.$id.'_'.$f['token']),
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastAutoRule_'.$id)]);
        } elseif (preg_match('/^broadcastAutoResume_([1-9][0-9]*)_([a-f0-9]{24})$/D',$action,$m)) {
            $id=(int)$m[1];$token=$m[2];
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static fn(mysqli $db)=>achbotAutomationReapproveLocked($db,$actor,$primary,$id,$token,$now));
            achbotAutomationRuleView($db,$actor,$message,$id);
        } elseif (preg_match('/^broadcastAdReport_([1-9][0-9]*)_(h[0-9]+|r[1-9][0-9]*(?:_[0-9]+)?)$/D',$action,$m))
            achbotAdReportView($db,$actor,$message,(int)$m[1],($m[2][0]==='h'?'broadcastHistory_':'broadcastAutoRule_').substr($m[2],1));
    } catch (Throwable $e) {
        if (!($e instanceof DomainException) && !($e instanceof InvalidArgumentException)) error_log('achbot_automation_route actor='.$actor.' class='.get_class($e));
        if ($jobId!==null) $back='broadcastAutoDraft_'.$jobId;
        achbotBroadcastCleanupEmit($actor,$message,achbotMessage('broadcast.auto.invalid_or_stale'),[
            achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$back)]);
    }
    return true;
}
