<?php
declare(strict_types=1);
require_once __DIR__.'/../Presentation/Text.php';
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Automation.php';
require_once __DIR__.'/Content.php';
require_once __DIR__.'/AdvertisingReports.php';
require_once __DIR__.'/HistoryCleanupRoutes.php';
use AchBot\Presentation\AdminRich as Rich;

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
/** A native read-only projection of the existing captured schedule and
 * content metadata. The separate content ACK and approval token are unchanged. */
function achbotAutomationSummaryBlocks(array $job,array $c,array $snapshot,?int $count=null,bool $includeTracking=true): array {
    $group=achbotBroadcastAudienceLabel($snapshot);
    $facts=[
        [Rich\label('title'),$job['title'],'right'],[Rich\label('audience'),$group,'right'],
        [Rich\label('type'),achbotMessage($job['delivery_purpose']==='marketing'?'broadcast.auto.purpose_marketing_label':'broadcast.auto.purpose_service_label')],
        [achbotMessage('admin_rich.broadcast_mode'),achbotAutomationModeLabel($c)],
        [achbotMessage('admin_rich.broadcast_start'),Rich\dateTime(achbotAutomationDate($c['start_at']))]
    ];
    if ($c['mode']==='condition') $facts[]=[achbotMessage('admin_rich.broadcast_cooldown'),
        $c['cooldown_seconds']===0?achbotMessage('broadcast.auto.episode'):achbotAutomationDuration($c['cooldown_seconds'])];
    else {
        $facts[]=[achbotMessage('admin_rich.broadcast_period'),$c['period_seconds']===0?
            achbotMessage('broadcast.auto.once'):achbotAutomationDuration($c['period_seconds'])];
        $facts[]=[achbotMessage('admin_rich.broadcast_grace'),achbotAutomationDuration($c['grace_seconds'])];
    }
    if ($count!==null) $facts[]=[achbotMessage('admin_rich.broadcast_eligible'),number_format($count)];
    if ($count!==null && $includeTracking)
        $facts[]=[achbotMessage('admin_rich.broadcast_buttons'),achbotBroadcastButtonSummary($job)];
    $blocks=[Rich\heading(achbotMessage('admin_rich.broadcast_settings')),Rich\facts($facts,'right')];
    if (!$includeTracking || $job['delivery_purpose']!=='marketing') return $blocks;
    $w=achbotAdWindows($job);
    $blocks[]=Rich\paragraph($job['type']==='forwardall'?achbotMessage('broadcast.auto.forward_unmeasurable'):
        ($w===null?achbotMessage('broadcast.auto.tracking_off'):achbotMessage('broadcast.auto.tracking_on',[
            'track'=>achbotAutomationDuration($w['track']),'attribute'=>achbotAutomationDuration($w['attribute'])])));
    if ($w!==null && !achbotBroadcastHasPurchaseButton($job)) $blocks[]=Rich\paragraph(achbotMessage('broadcast.cta.tracking_without_buy'));
    return $blocks;
}
function achbotAutomationApprovalBody(array $f): array {
    return Rich\document([...achbotAutomationSummaryBlocks($f['job'],$f['config'],$f['snapshot'],$f['count']),
        Rich\paragraph(achbotMessage('broadcast.auto.preview_note'))]);
}
/** All unadmitted drafts, including incomplete and service notices, share
 * the same revision-bound editor. A rule edit is never an immediate job. */
function achbotAutomationDraftView(mysqli $db,int $actor,?int $message,int $id,string $section='draft'): void {
    $job=achbotBroadcastReadDraft($db,$id);
    if (!$job) throw new DomainException('automation_draft_stale');
    $r=achbotBroadcastDraftRevision($job);$c=achbotAutomationDraftConfig($job);
    $snapshot=achbotBroadcastDraftSnapshot($job);
    $group=$snapshot===null?(in_array($job['target_group'],['all','has','none','agents'],true)?groupFa($job['target_group']):achbotMessage('broadcast.auto.unavailable')):achbotBroadcastAudienceLabel($snapshot);
    $complete=$job['type']!=='draft';$staged=$job['edit_automation_id']!==null;
    $marketing=$job['delivery_purpose']==='marketing';
    if (!in_array($section,['draft','schedule','tracking'],true) ||
        ($section==='tracking' && (!$marketing || !$complete || $job['type']==='forwardall')))
        throw new DomainException('automation_draft_stale');
    $mode=$c===null?achbotMessage('broadcast.auto.immediate'):achbotAutomationModeLabel($c);
    $rows=[];
    if ($section==='draft') {
        $body=achbotMessageHtml('broadcast.auto.draft_details',['name'=>$job['title'],'group'=>$group,
            'content'=>achbotMessage($complete?'broadcast.auto.content_saved':'broadcast.auto.content_missing')]);
        $body.="\n".achbotMessageHtml('broadcast.auto.current_purpose',['purpose'=>achbotMessage($marketing?'broadcast.auto.purpose_marketing_label':'broadcast.auto.purpose_service_label')]);
        if ($complete && $job['type']!=='forwardall') $body.="\n".achbotMessageHtml('broadcast.auto.current_buttons',['buttons'=>achbotBroadcastButtonSummary($job)]);
        if ($marketing && $complete && $job['type']!=='forwardall') $body.="\n".achbotMessage(achbotAdWindows($job)===null?'broadcast.auto.tracking_off':'broadcast.auto.tracking_enabled');
        $rows=[
            achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.edit_title'),'broadcastDraftTitle_'.$id.'_'.$r),
            achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.edit_content'),'broadcastDraftContent_'.$id.'_'.$r),
            achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.edit_audience'),'broadcastDraftAudience_'.$id.'_'.$r.'_0')
        ];
        if ($complete && $job['type']!=='forwardall')
            $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.cta.menu'),'broadcastCtaOpen_'.$id.'_'.$r.'_draft');
        if ($job['type']==='forwardall' && achbotBroadcastCopyAvailable($job)) {
            $body.="\n".achbotMessage('broadcast.cta.forward_copy_hint');
            $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.cta.copy'),'broadcastAutoCopy_'.$id.'_'.$r);
        }
        if ($staged) $body.="\n".achbotMessage('broadcast.auto.future_edit_note');
        $body.="\n".achbotMessageHtml('broadcast.auto.draft_mode',['mode'=>$mode]);
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.schedule_menu'),'broadcastAutoSchedule_'.$id);
        if ($marketing && $complete && $job['type']!=='forwardall')
            $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.tracking_menu'),'broadcastAutoTracking_'.$id);
        if ($complete) $rows[]=achbotBroadcastCleanupButton(achbotMessage($marketing?'broadcast.routes.switch_service':'broadcast.routes.switch_marketing'),
            'broadcastPurpose_'.($marketing?'service':'marketing').'_'.$id.'_'.$r);
    } elseif ($section==='schedule') {
        $body=achbotMessage('broadcast.auto.schedule_heading')."\n\n".achbotMessage('broadcast.auto.choose_mode');
        $selected=$c===null?'now':($c['mode']==='condition'?'condition':($c['period_seconds']>0?'repeat':'once'));
        foreach (['now'=>achbotMessage('broadcast.auto.immediate'),'once'=>achbotMessage('broadcast.auto.once'),'repeat'=>achbotMessage('broadcast.auto.repeat'),
            'condition'=>achbotMessage('broadcast.auto.condition')] as $choice=>$label) {
            if ($staged && $choice==='now') continue;
            $rows[]=achbotBroadcastCleanupButton(($choice===$selected?'✅ ':'').$label,'broadcastAutoMode_'.$choice.'_'.$id.'_'.$r);
        }
        if ($c!==null) {
            if ($snapshot!==null) $body=Rich\document([
                Rich\paragraph(Rich\catalogLiteral($body)),...achbotAutomationSummaryBlocks($job,$c,$snapshot,includeTracking:false)]);
            if ($c['mode']==='schedule') {
                $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.date'),'broadcastAutoInput_date_'.$id.'_'.$r);
                if ($c['period_seconds']>0) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.period'),'broadcastAutoInput_period_'.$id.'_'.$r);
                $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.grace'),'broadcastAutoInput_grace_'.$id.'_'.$r);
            } else {
                $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.date'),'broadcastAutoInput_date_'.$id.'_'.$r);
                $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.cooldown'),'broadcastAutoInput_cooldown_'.$id.'_'.$r);
            }
        }
    } else {
        $windows=achbotAdWindows($job);$on=$windows!==null;
        $body=achbotMessage('broadcast.auto.tracking_heading')."\n\n".($on?achbotMessageHtml('broadcast.auto.tracking_on',[
            'track'=>achbotAutomationDuration($windows['track']),'attribute'=>achbotAutomationDuration($windows['attribute'])]):achbotMessage('broadcast.auto.tracking_off'));
        if ($on && !achbotBroadcastHasPurchaseButton($job)) $body.="\n".achbotMessage('broadcast.cta.tracking_without_buy');
        $rows[]=achbotBroadcastCleanupButton(achbotMessage($on?'broadcast.auto.disable_tracking':'broadcast.auto.enable_tracking'),'broadcastAutoTrack_'.($on?'off':'on').'_'.$id.'_'.$r);
        if ($on) {
            $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.track_window'),'broadcastAutoInput_track_'.$id.'_'.$r);
            $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.attribute_window'),'broadcastAutoInput_attribute_'.$id.'_'.$r);
        }
    }
    if ($complete && ($c===null || $c['start_at']>0))
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.preview'),($c===null?'broadcastPreview_':'broadcastAutoPreview_').$id);
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.broadcast_start.button.5734fc6a07'),'broadcastDraftDiscard_'.$id.'_'.achbotBroadcastDiscardToken($job,$actor));
    if ($section==='draft') {
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.saved_draft'),'broadcastAutoDrafts_0');
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),achbotBroadcastDependencyBack($db,$actor,'broadcast_draft',$id,$staged?'broadcastAutoRule_'.$job['edit_automation_id']:'message2All'));
    } else $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastAutoDraft_'.$id);
    achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
}
function achbotBroadcastDraftAudienceView(mysqli $db,int $actor,?int $message,int $id,string $rev,int $after): void {
    $j=achbotBroadcastReadDraft($db,$id);
    if (!$j || !hash_equals(achbotBroadcastDraftRevision($j),$rev)) throw new DomainException('automation_draft_stale');
    $prefix='broadcastDraftG_'.$id.'_'.$rev.'_';
    $page='broadcastDraftAudience_'.$id.'_'.$rev.'_';
    $rows=[];
    $snapshot=achbotBroadcastDraftSnapshot($j);
    $current=$snapshot?($snapshot['kind']==='segment'?'seg_'.$snapshot['id']:$snapshot['group']):null;
    if ($after===0) foreach (['all','has','none','agents'] as $group)
        $rows[]=achbotBroadcastCleanupButton(($current===$group?'✅ ':'').groupFa($group),$prefix.$group);
    $q=achbotBroadcastQuery($db,'SELECT id,title FROM customer_segments WHERE archived_at IS NULL AND id>? ORDER BY id LIMIT 21',[$after]);
    $items=$q->fetch_all(MYSQLI_ASSOC);$q->free();$more=count($items)>20;if ($more) array_pop($items);
    foreach ($items as $row) $rows[]=achbotBroadcastCleanupButton(($current==='seg_'.$row['id']?'✅ ':'').\AchBot\Presentation\Text\namedReference((int)$row['id'],$row['title'],48),$prefix.'seg_'.$row['id']);
    if ($more) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.next_segments'),$page.end($items)['id']);
    if ($after>0) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.first_segments'),$page.'0');
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastAutoDraft_'.$id);
    $body=achbotMessage('broadcast.auto.edit_audience');
    if ($snapshot!==null) {
        $name=achbotBroadcastAudienceLabel($snapshot);
        $body.="\n".achbotMessage('broadcast.auto.current_audience',['name'=>htmlspecialchars($name,ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8')]);
        if ($snapshot['kind']==='segment' && !achbotSegmentRead($db,(int)$snapshot['id'],time()))
            $body.="\n".achbotMessage('broadcast.auto.audience_unavailable');
    }
    achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
}
/** Reply to the exact private content ACK, not the most recent message.
 * Concurrent previews can interleave without confusing their approvals. */
function achbotBroadcastEmitApproval(array $job,int $actor,string|array $body,array $rows,?int $previous=null): void {
    $identity=achbotBroadcastPresentContent($job,$actor);
    if ($identity===null) throw new DomainException('broadcast_preview_content_unconfirmed');
    if (($identity['fidelity']??null)!==null)
        $body=Rich\notice($body,achbotMessage($identity['fidelity']==='emoji'?'broadcast.cta.preview_emoji':'broadcast.cta.preview_plain'),false);
    $approval=achbotBroadcastCleanupEmit($actor,null,$body,$rows,$identity['message_id']);
    if ($approval===null) error_log('achbot_broadcast_approval_unconfirmed actor='.$actor.' preview_id='.$identity['message_id']);
    if ($approval!==null && $previous!==null && $approval!==$previous && $identity['message_id']!==$previous)
        \AchBot\Telegram\Conversation\retireTransientControls($actor,$previous);
}
/** One review projection, with admission controls only for an explicitly
 * requested, freshly prepared preview. Returning from CTA edits is a read
 * of the current draft, not a new content/approval request. */
function achbotBroadcastReviewProjection(int $id,int $actor,array $job,?array $snapshot,?array $preview=null): array {
    $group=$snapshot===null?achbotMessage('broadcast.auto.unavailable'):achbotBroadcastAudienceLabel($snapshot);
    $marketing=$job['delivery_purpose']==='marketing';
    $c=achbotAutomationDraftConfig($job);
    $blocks=[Rich\heading(achbotMessage('broadcast.auto.preview_heading'),1),
        Rich\facts([
            [Rich\label('title'),(string)$job['title']],[Rich\label('audience'),$group],
            ...($preview===null?[]:[[achbotMessage('admin_rich.broadcast_estimate'),number_format($preview['count'])]]),
            [Rich\label('type'),achbotMessage($marketing?'broadcast.auto.purpose_marketing_label':'broadcast.auto.purpose_service_label')],
            [achbotMessage('admin_rich.broadcast_mode'),$c===null?achbotMessage('broadcast.auto.immediate'):achbotAutomationModeLabel($c)],
            [achbotMessage('admin_rich.broadcast_buttons'),achbotBroadcastButtonSummary($job)]
        ],'right')];
    $rows=[];
    if ($preview===null) $blocks[]=Rich\paragraph(achbotMessage('broadcast.cta.review_return'));
    if ($preview!==null && !$preview['scheduled'] && $job['edit_automation_id']===null)
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.broadcast_start.button.8157c7d122'),'yesSend2All'.$id.'_'.$preview['token']);
    elseif ($c!==null || $job['edit_automation_id']!==null) $blocks[]=Rich\paragraph(achbotMessage($job['edit_automation_id']!==null?
        'broadcast.auto.future_edit_note':'broadcast.auto.scheduled_review'));
    $trackable=$preview['trackable']??($marketing && $job['type']!=='forwardall');
    $windows=$job['type']==='forwardall'?null:achbotAdWindows($job);
    if ($marketing) $blocks[]=Rich\paragraph(!$trackable?achbotMessage('broadcast.auto.forward_unmeasurable'):
        ($windows===null?achbotMessage('broadcast.auto.tracking_off'):
            achbotMessage('broadcast.auto.tracking_on',['track'=>achbotAutomationDuration($windows['track']),
                'attribute'=>achbotAutomationDuration($windows['attribute'])])));
    $blocks[]=Rich\paragraph(achbotMessage($marketing?'broadcast.routes.purpose_marketing':'broadcast.routes.purpose_service'));
    $blocks[]=Rich\paragraph(achbotMessage('broadcast.routes.preview_audience'));
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.edit_message_audience'),'broadcastAutoDraft_'.$id);
    if ($job['type']==='forwardall' && achbotBroadcastCopyAvailable($job)) {
        $blocks[]=Rich\paragraph(achbotMessage('broadcast.cta.forward_copy_hint'));
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.cta.copy'),'broadcastAutoCopy_'.$id.'_'.achbotBroadcastDraftRevision($job));
    }
    if ($job['type']!=='forwardall') {
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.cta.menu'),'broadcastCtaOpen_'.$id.'_'.achbotBroadcastDraftRevision($job).'_review');
        if ($windows!==null && !achbotBroadcastHasPurchaseButton($job))
            $blocks[]=Rich\paragraph(achbotMessage('broadcast.cta.tracking_without_buy'));
    }
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.schedule_menu'),'broadcastAutoSchedule_'.$id);
    if ($marketing && $trackable)
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.tracking_menu'),'broadcastAutoTracking_'.$id);
    $rows[]=achbotBroadcastCleanupButton(achbotMessage($marketing?'broadcast.routes.switch_service':'broadcast.routes.switch_marketing'),'broadcastPurpose_'.($marketing?'service':'marketing').'_'.$id.'_'.achbotBroadcastDraftRevision($job));
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.refresh_preview'),'broadcastPreview_'.$id);
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.broadcast_start.button.5734fc6a07'),'broadcastDraftDiscard_'.$id.'_'.achbotBroadcastDiscardToken($job,$actor));
    return [Rich\document($blocks),$rows];
}
function achbotBroadcastShowPreview(int $id,array $preview,int $actor,?int $previous=null): void {
    $job=$preview['job'];
    [$body,$rows]=achbotBroadcastReviewProjection($id,$actor,$job,$preview['snapshot'],$preview);
    achbotBroadcastEmitApproval($job,$actor,$body,$rows,$previous);
}
function achbotBroadcastReviewView(mysqli $db,int $actor,?int $message,int $id): void {
    $job=achbotBroadcastReadDraft($db,$id);
    if (!$job || $job['type']==='draft') throw new DomainException('broadcast_draft_stale');
    [$body,$rows]=achbotBroadcastReviewProjection($id,$actor,$job,achbotBroadcastDraftSnapshot($job));
    achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
}
function achbotAutomationTransition(mysqli $db,int $actor,int $primary,array $cached,$update,callable $action,?array $origin=null): void {
    [$next,$temp]=achbotBroadcastNavigationDestination($origin??achbotBroadcastNavigation($cached),$update);
    if (\AchBot\Telegram\Conversation\transitionEditor($db,$actor,$cached,$next,$temp,
        static function(mysqli $db) use($actor,$primary,$action): void {
            if (achbotAutomationActor($db,$actor,$primary,true)===null) throw new DomainException('automation_denied');
            $action($db);
        },$update)===null) throw new DomainException('automation_editor_stale');
}
function achbotAutomationInputValue(string $field,string $text): int {
    $text=\AchBot\Presentation\Text\decimalDigits(trim($text));
    if ($field==='date') {
        $d=DateTimeImmutable::createFromFormat('!Y-m-d H:i',$text,new DateTimeZone('Asia/Tehran'));
        if (!$d || $d->format('Y-m-d H:i')!==$text || $d->getTimestamp()<=0) throw new DomainException('automation_date');
        return $d->getTimestamp();
    }
    $n=filter_var($text,FILTER_VALIDATE_INT,['options'=>['min_range'=>in_array($field,['grace','cooldown'],true)?0:1,'max_range'=>intdiv(PHP_INT_MAX,60)]]);
    if ($n===false) throw new DomainException('automation_minutes');
    return $n*60;
}
function achbotAutomationListView(mysqli $db,int $actor,?int $message,string $type,int $after,?string $notice=null): void {
    if (!in_array($type,['rule','archived'],true)) throw new DomainException('automation_state_stale');
    $origin=achbotBroadcastNavigationFor($db,$actor);
    $query=($origin['list']['kind']??null)===$type?($origin['list']['query']??''):'';
    [$filter,$params]=achbotBroadcastListFilter($query,'s.title','a.id');
    $where="a.state".($type==='archived'?"='archived'":"<>'archived'").$filter;
    $q=achbotBroadcastQuery($db,"SELECT a.id,a.state,s.title,s.delivery_purpose FROM broadcast_automations a JOIN send_list s ON s.id=a.template_job_id WHERE a.id>? AND ".$where." ORDER BY a.id LIMIT 21",array_merge([$after],$params));
    $items=$q->fetch_all(MYSQLI_ASSOC);$q->free();$more=count($items)>20;if ($more) array_pop($items);
    $rows=[];$facts=[];
    foreach ($items as $row) {
        $name=\AchBot\Presentation\Text\namedReference((int)$row['id'],(string)$row['title'],48);
        $facts[]=[achbotAutomationStatusLabel($row['state']),achbotBroadcastDispatchPurpose($row),$name];
        $rows[]=achbotBroadcastCleanupButton($name.' — '.achbotAutomationStatusLabel($row['state']),'broadcastAutoRule_'.$row['id']);
    }
    $prefix=$type==='archived'?'broadcastAutoArchived_':'broadcastAutoList_';
    if ($more) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.next_segments'),$prefix.end($items)['id']);
    if ($after>0) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.first_segments'),$prefix.'0');
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('payment.customer_groups.search'),'broadcastListSearch_'.$type);
    if ($query!=='') $rows[]=achbotBroadcastCleanupButton(achbotMessage('payment.promotions.search_reset'),'broadcastListReset_'.$type);
    if ($type==='rule') $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.archive_list'),'broadcastAutoArchived_0');
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$type==='archived'?'broadcastAutoList_0':achbotBroadcastRootAction($db,$actor));
    $blocks=[Rich\heading(achbotMessage($type==='archived'?'broadcast.auto.archive_list':'broadcast.auto.rules'),1)];
    if ($notice!==null) $blocks[]=Rich\paragraph($notice);
    if ($query!=='') $blocks[]=Rich\paragraph(achbotMessage('payment.promotions.search_results',['query'=>$query]));
    if ($facts) $blocks[]=Rich\table([Rich\label('status'),Rich\label('type'),Rich\label('title')],$facts,['center','right','right']);
    else $blocks[]=Rich\paragraph(achbotMessage($query===''?'broadcast.auto.empty':'broadcast.manage.no_match'));
    achbotBroadcastCleanupEmit($actor,$message,Rich\document($blocks),$rows);
}
function achbotAutomationRuleView(mysqli $db,int $actor,?int $message,int $id,int $before=0): void {
    $rule=achbotProviderRow($db,'SELECT * FROM broadcast_automations WHERE id=?','i',[$id]);
    $job=$rule?achbotProviderRow($db,'SELECT * FROM send_list WHERE id=?','i',[(int)$rule['template_job_id']]):null;
    if (!$job) throw new DomainException('automation_rule_missing');
    $blocks=[Rich\heading(achbotMessage('broadcast.auto.rule_identity',['id'=>$id,'asof'=>achbotAutomationDate(time())]),1),
        ...achbotAutomationSummaryBlocks($job,achbotAutomationRuleConfig($rule),achbotBroadcastDraftSnapshot($job)),
        Rich\heading(Rich\label('status')),
        Rich\facts([
            [Rich\label('status'),achbotAutomationStatusLabel($rule['state'])],
            [achbotMessage($rule['mode']==='condition'?'broadcast.auto.next_evaluation':'broadcast.auto.next_dispatch'),
                $rule['state']!=='active' || $rule['next_due']===null?achbotMessage('broadcast.auto.no_future_dispatch'):Rich\dateTime(achbotAutomationDate((int)$rule['next_due']))],
            [Rich\label('skipped_occurrences'),number_format((int)$rule['skipped_occurrences'])]
        ],'right')];
    if ($rule['state']==='review') $blocks[]=Rich\paragraph(achbotMessage(match($rule['reason']??null) {
        'authorization_changed'=>'broadcast.auto.review_actor_changed',
        'definition_changed'=>'broadcast.auto.review_definition_changed',
        default=>'broadcast.auto.review_required'
    }));
    elseif ($rule['state']==='active') {
        $snapshot=achbotBroadcastDraftSnapshot($job);
        if ($snapshot!==null && $snapshot['kind']==='segment') {
            $current=achbotBroadcastSnapshot($db,achbotBroadcastSnapshotGroup($snapshot),time());
            if ($current!==$snapshot) $blocks[]=Rich\paragraph(achbotMessage('broadcast.auto.review_definition_changed'));
        }
    }
    $body=Rich\document($blocks);
    $rows=[];
    if ($rule['state']==='active') $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.pause'),'broadcastAutoPause_'.$id.'_'.$rule['revision']);
    elseif (in_array($rule['state'],['paused','review'],true))
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.review_resume'),'broadcastAutoReview_'.$id);
    if (in_array($rule['state'],['active','paused','review'],true)) {
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.edit_future'),'broadcastAutoEdit_'.$id.'_'.$rule['revision']);
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.end_rule'),'broadcastAutoA_e_'.$id.'_'.$rule['revision']);
    } elseif (in_array($rule['state'],['ended','finished'],true))
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.archive_rule'),'broadcastAutoA_a_'.$id.'_'.$rule['revision']);
    if (achbotBroadcastDispatchContentAvailable($job)) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.manage.view_content'),'broadcastRuleContent_'.$id);
    $q=achbotBroadcastQuery($db,'SELECT id,occurrence_at,state FROM send_list WHERE automation_id=?'.
        ($before>0?' AND id<?':'').' ORDER BY id DESC LIMIT 11',$before>0?[$id,$before]:[$id]);
    $occurrences=$q->fetch_all(MYSQLI_ASSOC);$q->free();$more=count($occurrences)>10;
    if ($more) array_pop($occurrences);
    foreach ($occurrences as $occ) {
        $rows[]=achbotBroadcastCleanupButton(achbotAutomationDate((int)$occ['occurrence_at']).' — '.stateFa((int)$occ['state']),
            'broadcastDispatch_'.$occ['id'].'_r'.$id.'_'.$before);
    }
    if ($more) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.older_occurrences'),'broadcastAutoRule_'.$id.'_'.end($occurrences)['id']);
    if ($before>0) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.latest_occurrences'),'broadcastAutoRule_'.$id);
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.refresh_status'),'broadcastAutoRule_'.$id.($before>0?'_'.$before:''));
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),achbotBroadcastDependencyBack($db,$actor,'automation',$id,$rule['state']==='archived'?'broadcastAutoArchived_0':'broadcastAutoList_0'));
    achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
}
function achbotAdReportView(mysqli $db,int $actor,?int $message,int $id,string $back): void {
    $report=achbotAdReport($db,$id);
    $label=static fn(string $key)=>Rich\label($key);
    $blocks=[Rich\heading(achbotMessage('broadcast.auto.report'),1),...achbotBroadcastOutcomeBlocks($report['outcome'])];
    if (!$report['measurable']) $blocks[]=Rich\paragraph(achbotMessage('broadcast.auto.unmeasurable'));
    else {
        $c=$report['conversion'];
        $rate=static fn(?array $r): string=>$r===null?achbotMessage('broadcast.auto.unavailable'):number_format($r['numerator']/$r['denominator']*100,1).'%';
        $blocks[]=Rich\heading($label('tracking'));
        $blocks[]=Rich\facts([
            [$label('tracked_ack'),number_format($report['tracked_ack'])],
            [$label('unique_entry'),number_format($report['unique_entry'])],
            [$label('entry_rate'),$rate($report['entry_rate'])],
            [$label('funded_rate'),$rate($report['funded_rate'])]
        ],'right');
        $blocks[]=Rich\heading($label('execution'));
        $facts=[];
        foreach (['admitted'=>'admitted','funded'=>'funded','unique_funded'=>'unique_funded','paid_orders'=>'paid_operations',
            'zero_orders'=>'zero_operations','completed'=>'completed','unique_completed'=>'unique_completed'] as $name=>$key)
            $facts[]=[$label($name),number_format($c[$key])];
        $blocks[]=Rich\facts($facts,'right');
        $blocks[]=Rich\heading($label('financial'));
        $blocks[]=Rich\facts([
            [$label('paid'),number_format($c['paid'])],[$label('refunded'),number_format($c['refunded'])],
            [$label('net'),number_format($c['net'])],[$label('financial_unknown'),number_format($c['unknown'])]
        ],'right');
        $blocks[]=Rich\paragraph($label('conversion_note'));
        $blocks[]=Rich\paragraph(achbotMessage('broadcast.auto.tracking_on',['track'=>achbotAutomationDuration($report['windows']['track']),
            'attribute'=>achbotAutomationDuration($report['windows']['attribute'])]));
        if (!$report['evidence_complete']) $blocks[]=Rich\paragraph(achbotMessage('broadcast.auto.evidence_incomplete'));
    }
    $body=Rich\document($blocks);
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
    $cb=is_string($action) && (preg_match('/^(?:broadcastAuto|broadcastAdReport_|broadcastDraft|broadcastPreview_|broadcastPurpose(?:Confirm)?_|yesSend2All|noDontSend2all)/D',$action)===1);
    $input=is_string($text) && !isset($update->callback_query) &&
        preg_match('/^broadcastAutoInput_(date|period|grace|cooldown|track|attribute)_([1-9][0-9]*)_([a-f0-9]{16})$/D',(string)($cached['step']??''),$i);
    $titleInput=is_string($text) && !$cb && preg_match('/^broadcastDraftTitle_([1-9][0-9]*)_([a-f0-9]{16})$/D',(string)($cached['step']??''),$title);
    $contentInput=isset($update->message) && !$cb && preg_match('/^s2a_msg_([1-9][0-9]*)(?:_[a-f0-9]{16})?$/D',(string)($cached['step']??''),$content);
    if (!$cb&&!$input&&!$titleInput&&!$contentInput) return false;
    if (!$cb && $text===achbotMessage('legacy_buttons.cancel')) return false;
    $frame=\AchBot\Telegram\Conversation\source($update,$actor,$cb);
    if (!$frame || ($cb&&!\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id)) ||
        !achbotAdminCanFor($db,$actor,$primary,'operations')) return true;
    if (!$cb && !\AchBot\Telegram\Conversation\editorAcceptsUpdate($cached,$actor,$update)) return true;
    $message=$cb?$frame->message_id:\AchBot\Telegram\Conversation\broadcastEditorPrompt($cached);$now=time();
    $back=achbotBroadcastRootAction($db,$actor);$jobId=null;
    try {
        if ($contentInput) {
            $jobId=(int)$content[1];$payload=achbotBroadcastIncomingPayload($frame);
            if (!achbotBroadcastSubmitDraft($db,$actor,$primary,$cached,$jobId,$payload,$update)) {
                achbotBroadcastCleanupEmit($actor,$message,achbotMessage('broadcast.routes.content_unconfirmed'),[achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastAutoDraft_'.$jobId)]);return true;
            }
            if ($message===null)
                sendMessage(achbotMessage('broadcast.routes.broadcast_start.message.e3d28dd838'),json_encode(['remove_keyboard'=>true]),'HTML',$actor);
            $preview=achbotBroadcastPreviewDraft($db,$actor,$primary,$jobId);
            if ($preview===null) throw new DomainException('broadcast_preview_unavailable');
            if ($preview['scheduled'] || $preview['job']['edit_automation_id']!==null) achbotAutomationDraftView($db,$actor,$message,$jobId);
            else achbotBroadcastShowPreview($jobId,$preview,$actor,$message);
        } elseif ($titleInput) {
            $jobId=(int)$title[1];$rev=$title[2];$value=achbotBroadcastTitle($text);
            if (\AchBot\Telegram\Conversation\editorOpeningGeneration($cached)===null) throw new DomainException('automation_editor_stale');
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static fn(mysqli $db)=>achbotBroadcastEditDraftLocked($db,$actor,$primary,$jobId,$rev,$value));
            achbotAutomationDraftView($db,$actor,$message,$jobId);
        } elseif ($input) {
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
            achbotAutomationDraftView($db,$actor,$message,$jobId,in_array($field,['track','attribute'],true)?'tracking':'schedule');
        } elseif (preg_match('/^broadcastDraft(Title|Content)_([1-9][0-9]*)_([a-f0-9]{16})$/D',$action,$m)) {
            $jobId=(int)$m[2];$rev=$m[3];$j=achbotBroadcastReadDraft($db,$jobId);
            $step=$m[1]==='Title'?$action:'s2a_msg_'.$jobId.'_'.$rev;
            if (!$j || !hash_equals(achbotBroadcastDraftRevision($j),$rev) ||
                !achbotBroadcastOpenInlinePrompt($db,$actor,$primary,$cached,$update,$step,$message,achbotMessage($m[1]==='Title'?'broadcast.routes.broadcast_start.message.f7c7bcfe5e':'broadcast.routes.broadcast_start.message.45cbfc9bc3'),[
                    achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastAutoDraft_'.$jobId)]))
                throw new DomainException('automation_draft_stale');
        } elseif (preg_match('/^broadcastDraftAudience_([1-9][0-9]*)_([a-f0-9]{16})_([0-9]+)$/D',$action,$m)) {
            $jobId=(int)$m[1];achbotBroadcastDraftAudienceView($db,$actor,$message,$jobId,$m[2],(int)$m[3]);
        } elseif (preg_match('/^broadcastDraftG_([1-9][0-9]*)_([a-f0-9]{16})_(all|has|none|agents|seg_[1-9][0-9]*)$/D',$action,$m)) {
            $jobId=(int)$m[1];$rev=$m[2];$group=$m[3];
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static fn(mysqli $db)=>achbotBroadcastEditDraftLocked($db,$actor,$primary,$jobId,$rev,null,$group));
            achbotAutomationDraftView($db,$actor,$message,$jobId);
        } elseif (preg_match('/^broadcastPurpose(Confirm)?_(marketing|service)_([1-9][0-9]*)_([a-f0-9]{16})$/D',$action,$m)) {
            $jobId=(int)$m[3];$job=achbotBroadcastReadDraft($db,$jobId);
            if (!$job || !hash_equals(achbotBroadcastDraftRevision($job),$m[4])) throw new DomainException('automation_draft_stale');
            if ($m[1]==='' && $m[2]==='service' &&
                ($job['tracking_seconds']!==null || $job['attribution_seconds']!==null)) {
                achbotBroadcastCleanupEmit($actor,$message,achbotMessage('broadcast.auto.confirm_service_switch'),[
                    achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.switch_service'),'broadcastPurposeConfirm_service_'.$jobId.'_'.$m[4]),
                    achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastAutoDraft_'.$jobId)]);
                return true;
            }
            $preview=achbotBroadcastPreviewDraft($db,$actor,$primary,$jobId,$m[2],$m[4]);
            if (!$preview) throw new DomainException('broadcast_preview_unavailable');
            if ($preview['job']['type']==='draft') achbotAutomationDraftView($db,$actor,$message,$jobId);
            else achbotBroadcastShowPreview($jobId,$preview,$actor,$message);
        } elseif (preg_match('/^broadcastPreview_([1-9][0-9]*)$/D',$action,$m)) {
            $jobId=(int)$m[1];$preview=achbotBroadcastPreviewDraft($db,$actor,$primary,$jobId);
            if (!$preview) throw new DomainException('broadcast_preview_unavailable');
            achbotBroadcastShowPreview($jobId,$preview,$actor,$message);
        } elseif (preg_match('/^broadcastDraftDiscard_([1-9][0-9]*)_([a-f0-9]{24})$/D',$action,$m)) {
            $jobId=(int)$m[1];$job=achbotBroadcastReadDraft($db,$jobId);
            if (!$job || !hash_equals(achbotBroadcastDiscardToken($job,$actor),$m[2])) throw new DomainException('broadcast_draft_stale');
            achbotBroadcastCleanupEmit($actor,$message,achbotMessage('broadcast.auto.confirm_discard'),[
                achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.broadcast_start.button.5734fc6a07'),'noDontSend2all'.$jobId.'_'.$m[2]),
                achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.saved_draft'),'broadcastAutoDrafts_0'),
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastAutoDraft_'.$jobId)]);
        } elseif (preg_match('/^noDontSend2all([1-9][0-9]*)(?:_([a-f0-9]{24}))?$/D',$action,$m)) {
            $jobId=(int)$m[1];$token=$m[2]??'';$discarded=false;
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db) use($actor,$primary,$jobId,$token,&$discarded):void {
                $discarded=achbotBroadcastDiscardLocked($db,$actor,$primary,$jobId,$token);
                if (!$discarded) throw new DomainException('broadcast_draft_stale');
            });
            achbotAutomationListView($db,$actor,$message,'draft',0);
        } elseif (preg_match('/^yesSend2All([1-9][0-9]*)(?:_([a-f0-9]{24}))?$/D',$action,$m)) {
            $jobId=(int)$m[1];$result=achbotBroadcastConfirm($db,$actor,$primary,$jobId,$m[2]??null,$update);
            if (!in_array($result,['confirmed','state'],true)) throw new DomainException('broadcast_preview_stale');
            achbotBroadcastCleanupEmit($actor,$message,achbotBroadcastStateText($db,$jobId),[
                achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.report'),'broadcastAdReport_'.$jobId.'_h0'),
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),achbotBroadcastRootAction($db,$actor))]);
        } elseif (preg_match('/^broadcastAutoEdit_([1-9][0-9]*)_([a-f0-9]{32})$/D',$action,$m)) {
            $id=(int)$m[1];$rev=$m[2];$back='broadcastAutoRule_'.$id;
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db) use($actor,$primary,$id,$rev,&$jobId):void {
                $jobId=achbotAutomationStageEditLocked($db,$actor,$primary,$id,$rev);
            });
            achbotAutomationDraftView($db,$actor,$message,$jobId);
        } elseif (preg_match('/^broadcastAuto(List|Archived)_([0-9]+)$/D',$action,$m)) {
            $scope=$m[1]==='Archived'?'archived':'rule';$origin=achbotBroadcastListOrigin($cached);
            if (($origin['list']['kind']??null)!==$scope) $origin['list']=['kind'=>$scope,'query'=>''];
            unset($origin['dispatch']);
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db):void{},$origin);
            achbotAutomationListView($db,$actor,$message,$scope,(int)$m[2]);
        }
        elseif (preg_match('/^broadcastAuto(Draft|Schedule|Tracking)_([1-9][0-9]*)$/D',$action,$m)) {
            $jobId=(int)$m[2];
            if (preg_match('/^(?:broadcastAutoInput_|broadcastDraftTitle_|broadcastCtaInput_|s2a_msg_)/D',(string)($cached['step']??'')))
                achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db):void{});
            achbotAutomationDraftView($db,$actor,$message,$jobId,match($m[1]){'Schedule'=>'schedule','Tracking'=>'tracking',default=>'draft'});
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
            achbotAutomationDraftView($db,$actor,$message,$jobId,'schedule');
        } elseif (preg_match('/^broadcastAutoCopy_([1-9][0-9]*)_([a-f0-9]{16})$/D',$action,$m)) {
            $jobId=(int)$m[1];$rev=$m[2];
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static fn(mysqli $db)=>
                achbotBroadcastConvertCopyLocked($db,$actor,$primary,$jobId,$rev));
            achbotAutomationDraftView($db,$actor,$message,$jobId);
        } elseif (preg_match('/^broadcastAutoTrack_(on|off)_([1-9][0-9]*)_([a-f0-9]{16})$/D',$action,$m)) {
            $jobId=(int)$m[2];$rev=$m[3];$seconds=$m[1]==='on'?604800:null;
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db) use($actor,$primary,$jobId,$rev,$seconds,$now):void {
                $job=achbotAutomationReadDraft($db,$jobId,true);
                if (!$job || !hash_equals(achbotAutomationDraftRevision($job),$rev)) throw new DomainException('automation_draft_stale');
                achbotAdConfigureLocked($db,$actor,$primary,$jobId,$seconds,$seconds,$now);
            });
            achbotAutomationDraftView($db,$actor,$message,$jobId,'tracking');
        } elseif (preg_match('/^broadcastAutoInput_(date|period|grace|cooldown|track|attribute)_([1-9][0-9]*)_([a-f0-9]{16})$/D',$action,$m)) {
            $jobId=(int)$m[2];$j=achbotAutomationReadDraft($db,$jobId);
            if (!$j || !hash_equals(achbotAutomationDraftRevision($j),$m[3]) ||
                !achbotBroadcastOpenInlinePrompt($db,$actor,$primary,$cached,$update,$action,$message,achbotMessage($m[1]==='date'?'broadcast.auto.date_prompt':
                    (in_array($m[1],['grace','cooldown'],true)?'broadcast.auto.minutes_optional':'broadcast.auto.minutes_positive')),
                    [achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),(in_array($m[1],['track','attribute'],true)?'broadcastAutoTracking_':'broadcastAutoSchedule_').$jobId)]))
                throw new DomainException('automation_draft_stale');
        } elseif (preg_match('/^broadcastAutoPreview_([1-9][0-9]*)$/D',$action,$m)) {
            $jobId=(int)$m[1];$p=achbotBroadcastPreviewDraft($db,$actor,$primary,$jobId);$j=$p['job']??null;$c=$j?achbotAutomationDraftConfig($j):null;
            if (!$c) throw new DomainException('automation_draft_stale');
            $f=achbotAutomationPreview($db,$actor,$primary,$jobId,$c,$now);
            achbotBroadcastEmitApproval($f['job'],$actor,achbotAutomationApprovalBody($f),[
                achbotBroadcastCleanupButton(achbotMessage($f['job']['edit_automation_id']!==null?'broadcast.auto.apply_future':($f['config']['mode']==='condition'?'broadcast.auto.activate':'broadcast.auto.register_schedule')),'broadcastAutoGo_'.$jobId.'_'.$f['token']),
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastAutoDraft_'.$jobId)],$message);
        } elseif (preg_match('/^broadcastAutoGo_([1-9][0-9]*)_([a-f0-9]{24})$/D',$action,$m)) {
            $jobId=(int)$m[1];$token=$m[2];$ruleId=null;
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db) use($actor,$primary,$jobId,$token,$now,&$ruleId):void {
                $j=achbotAutomationReadDraft($db,$jobId);$c=$j?achbotAutomationDraftConfig($j):null;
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
            achbotBroadcastCleanupEmit($actor,$message,achbotMessage('broadcast.auto.confirm_stop'),[
                achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.confirm_transition'),'broadcastAutoStop_'.$id),
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastDispatch_'.$id)]);
        } elseif (preg_match('/^broadcastAutoStop_([1-9][0-9]*)$/D',$action,$m)) {
            $id=(int)$m[1];
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static fn(mysqli $db)=>achbotBroadcastCancelLocked($db,$actor,$primary,$id));
            achbotBroadcastDispatchDetail($db,$actor,$message,$id,achbotBroadcastDispatchBack($db,$actor,$id));
        }
        elseif (preg_match('/^broadcastAutoPause_([1-9][0-9]*)_([a-f0-9]{32})$/D',$action,$m)) {
            $id=(int)$m[1];$back='broadcastAutoRule_'.$id;$rev=$m[2];
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static fn(mysqli $db)=>achbotAutomationStateLocked($db,$actor,$primary,$id,$rev,'pause',$now));
            achbotAutomationRuleView($db,$actor,$message,$id);
        } elseif (preg_match('/^broadcastAutoReview_([1-9][0-9]*)$/D',$action,$m)) {
            $id=(int)$m[1];$back='broadcastAutoRule_'.$id;
            if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
                !$db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') ||
                !$db->begin_transaction(MYSQLI_TRANS_START_READ_ONLY|MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT))
                throw new RuntimeException('automation_review_begin');
            try {$f=achbotAutomationReviewFacts($db,$actor,$primary,$id,$now,false);if (!$db->commit()) throw new RuntimeException('automation_review_commit');}
            catch (Throwable $e) {$db->rollback();throw $e;}
            achbotBroadcastEmitApproval($f['job'],$actor,achbotAutomationApprovalBody($f),[
                achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.resume'),'broadcastAutoResume_'.$id.'_'.$f['token']),
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastAutoRule_'.$id)],$message);
        } elseif (preg_match('/^broadcastAutoResume_([1-9][0-9]*)_([a-f0-9]{24})$/D',$action,$m)) {
            $id=(int)$m[1];$back='broadcastAutoRule_'.$id;$token=$m[2];
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static fn(mysqli $db)=>achbotAutomationReapproveLocked($db,$actor,$primary,$id,$token,$now));
            achbotAutomationRuleView($db,$actor,$message,$id);
        } elseif (preg_match('/^broadcastAdReport_([1-9][0-9]*)_(h[0-9]+|r[1-9][0-9]*(?:_[0-9]+)?)$/D',$action,$m)) {
            achbotAdReportView($db,$actor,$message,(int)$m[1],'broadcastDispatch_'.$m[1]);
        }
    } catch (Throwable $e) {
        if (!($e instanceof DomainException) && !($e instanceof InvalidArgumentException)) error_log('achbot_automation_route actor='.$actor.' class='.get_class($e));
        if ($jobId!==null) {
            // Recovery presentation must not depend on a second successful
            // database read after the original database/transaction failure.
            $back='broadcastAutoDrafts_0';
            try {
                $current=achbotProviderRow($db,'SELECT state,automation_id,edit_automation_id FROM send_list WHERE id=?','i',[$jobId]);
                $back=$current&&(int)$current['state']===0?'broadcastAutoDraft_'.$jobId:
                    ($current&&in_array((int)$current['state'],[1,2,3],true)?'broadcastAdReport_'.$jobId.'_'.($current['automation_id']===null?'h0':'r'.$current['automation_id']):$back);
            } catch (Throwable $recovery) {
                error_log('achbot_automation_recovery_lookup actor='.$actor.' draft_id='.$jobId.' class='.get_class($recovery));
            }
        }
        $error=match($e->getMessage()) {
            'broadcast_preview_unavailable','broadcast_preview_content_unconfirmed'=>achbotMessage('broadcast.routes.preview_unavailable'),
            'broadcast_preview_stale'=>achbotMessage('broadcast.routes.preview_stale'),
            'broadcast_title_too_long'=>achbotMessage('broadcast.routes.broadcast_start.message.adb061a104'),
            'broadcast_title_invalid'=>achbotMessage('broadcast.routes.broadcast_start.message.9df7171b87').
                achbotMessage('broadcast.routes.broadcast_start.message.b6d57f844e'),
            'broadcast_content_invalid'=>achbotMessage('broadcast.routes.content_unconfirmed'),
            'automation_date'=>achbotMessage('broadcast.auto.date_invalid')."\n".
                achbotMessage('broadcast.auto.date_prompt'),
            'automation_minutes'=>achbotMessage('broadcast.auto.minutes_invalid')."\n".
                achbotMessage(in_array($field??null,['grace','cooldown'],true)?'broadcast.auto.minutes_optional':'broadcast.auto.minutes_positive'),
            default=>achbotMessage('broadcast.auto.invalid_or_stale')
        };
        achbotBroadcastCleanupEmit($actor,$message,$error,[
            achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$back)]);
    }
    return true;
}
