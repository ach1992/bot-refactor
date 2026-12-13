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
    $blocks=achbotAutomationSummaryBlocks($f['job'],$f['config'],$f['snapshot'],$f['count']);
    if (isset($f['campaign_stages'])) {
        require_once __DIR__.'/CampaignStageRoutes.php';
        foreach ([...achbotCampaignStageConditionLabel($f['snapshot']['source']['conditions'],$f['campaign_stages']),
            ...achbotCampaignStageDependencyReview($f['snapshot']['stage_key'],$f['campaign_stages'],false)] as $line)
            $blocks[]=Rich\paragraph($line);
    }
    $blocks[]=Rich\paragraph(achbotMessage('broadcast.auto.preview_note'));
    return Rich\document($blocks);
}
/** Reply to the exact private content ACK for inspection or approval.
 * Retire only the verified source controls after positive summary ACK. */
function achbotBroadcastEmitPrivateContent(array $job,int $actor,string|array $body,array $rows,?int $previous=null): void {
    $identity=achbotBroadcastPresentContent($job,$actor);
    if ($identity===null) throw new DomainException('broadcast_preview_content_unconfirmed');
    if (($identity['fidelity']??null)!==null)
        $body=Rich\notice($body,achbotMessage($identity['fidelity']==='emoji'?'broadcast.cta.preview_emoji':'broadcast.cta.preview_plain'),false);
    $approval=achbotBroadcastCleanupEmit($actor,null,$body,$rows,$identity['message_id']);
    if ($approval===null) error_log('achbot_broadcast_approval_unconfirmed actor='.$actor.' preview_id='.$identity['message_id']);
    if ($approval!==null && $previous!==null && $approval!==$previous && $identity['message_id']!==$previous)
        \AchBot\Telegram\Conversation\retireTransientControls($actor,$previous);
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
    $q=achbotBroadcastQuery($db,"SELECT a.id,a.state,a.mode,a.period_seconds,s.title,s.delivery_purpose FROM broadcast_automations a JOIN send_list s ON s.id=a.template_job_id WHERE a.id>? AND ".$where." ORDER BY a.id LIMIT 21",array_merge([$after],$params));
    $items=$q->fetch_all(MYSQLI_ASSOC);$q->free();$more=count($items)>20;if ($more) array_pop($items);
    $rows=[];$facts=[];
    foreach ($items as $row) {
        $name=\AchBot\Presentation\Text\namedReference((int)$row['id'],(string)$row['title'],48);
        $facts[]=[achbotAutomationStatusLabel($row['state']),achbotBroadcastDispatchPurpose($row)."\n".achbotAutomationModeLabel($row),$name];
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
/** One actor-private rule cursor shared by inspection, lifecycle actions
 * and the working editor. The list scope is the origin, not current state. */
function achbotAutomationRuleCursor(?array $origin,int $id): int {
    $r=$origin['rule']??null;
    return is_array($r) && ($r['id']??null)===$id && is_int($r['before']??null) && $r['before']>=0?$r['before']:0;
}
function achbotAutomationRuleAction(int $id,int $before=0): string {
    return 'broadcastAutoRule_'.$id.($before>0?'_'.$before:'');
}
function achbotAutomationRuleOrigin(array $origin,int $id,int $before,string $state): array {
    if (($origin['kind']??null)!=='dependency' && !in_array($origin['list']['kind']??null,['rule','archived'],true))
        $origin['list']=['kind'=>$state==='archived'?'archived':'rule','query'=>'','page'=>0];
    $origin['rule']=['id'=>$id,'before'=>$before];
    return $origin;
}
function achbotAutomationRuleView(mysqli $db,int $actor,?int $message,int $id,?int $before=null): void {
    $origin=achbotBroadcastNavigationFor($db,$actor);
    $before??=achbotAutomationRuleCursor($origin,$id);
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
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.edit_future'),
            ($rule['campaign_id']===null?'broadcastAutoEdit_':'promoStageEdit_').$id.'_'.$rule['revision']);
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.end_rule'),'broadcastAutoA_e_'.$id.'_'.$rule['revision']);
    } elseif (in_array($rule['state'],['ended','finished'],true))
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.archive_rule'),'broadcastAutoA_a_'.$id.'_'.$rule['revision']);
    if (achbotBroadcastDispatchContentAvailable($job)) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.manage.view_content'),'broadcastRuleContent_'.$id.($before>0?'_'.$before:''));
    if ($rule['campaign_id']===null) $rows[]=achbotBroadcastCleanupButton(achbotMessage('payment.promotions.copy_to_draft'),'broadcastAutoCopy_'.$id.'_'.$rule['revision']);
    else $rows[]=achbotBroadcastCleanupButton(achbotMessage('payment.campaigns.view'),'promoView_campaign_'.$rule['campaign_id']);
    $q=achbotBroadcastQuery($db,'SELECT id,occurrence_at,state FROM send_list WHERE automation_id=?'.
        ($before>0?' AND id<?':'').' ORDER BY id DESC LIMIT 11',$before>0?[$id,$before]:[$id]);
    $occurrences=$q->fetch_all(MYSQLI_ASSOC);$q->free();$more=count($occurrences)>10;
    if ($more) array_pop($occurrences);
    foreach ($occurrences as $occ) {
        $rows[]=achbotBroadcastCleanupButton(achbotAutomationDate((int)$occ['occurrence_at']).' — '.stateFa((int)$occ['state']),
            'broadcastDispatch_'.$occ['id'].'_r'.$id.'_'.$before);
    }
    if ($more) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.older_occurrences'),achbotAutomationRuleAction($id,(int)end($occurrences)['id']));
    if ($before>0) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.latest_occurrences'),achbotAutomationRuleAction($id));
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.refresh_status'),achbotAutomationRuleAction($id,$before));
    $kind=($origin['rule']['id']??null)===$id && in_array($origin['list']['kind']??null,['rule','archived'],true)?
        $origin['list']['kind']:($rule['state']==='archived'?'archived':'rule');
    $after=($origin['list']['kind']??null)===$kind?(int)($origin['list']['page']??0):0;
    $back=$origin===null?null:achbotBroadcastDraftReturn($origin,'rule',$id);
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$back??
        achbotBroadcastDependencyBack($db,$actor,'automation',$id,($kind==='archived'?'broadcastAutoArchived_':'broadcastAutoList_').$after));
    achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
}
/** Preserve the existing lifecycle error presentation for rule and dispatch actions. */
function achbotBroadcastActionRouteError(int $actor,int $message,string $back,Throwable $e): void {
    if (!($e instanceof DomainException) && !($e instanceof InvalidArgumentException))
        error_log('achbot_automation_route actor='.$actor.' class='.get_class($e));
    $error=achbotMessage($e->getMessage()==='broadcast_preview_content_unconfirmed'?
        'broadcast.routes.preview_unavailable':'broadcast.auto.invalid_or_stale');
    achbotBroadcastCleanupEmit($actor,$message,$error,[
        achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$back)]);
}
function achbotAutomationHandle(mysqli $db,int $actor,int $primary,array $cached,$update): bool {
    $action=$update->callback_query->data??null;
    if (!is_string($action) || !preg_match('/^(?:broadcastAuto|broadcastDraft|broadcastCta|broadcastPreview_|broadcastPurpose|yesSend2All|noDontSend2all|chooseSendGroup_|pinManageAll)/D',$action)) return false;
    $frame=\AchBot\Telegram\Conversation\source($update,$actor,true);
    if (!$frame || !\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id) ||
        !achbotAdminCanFor($db,$actor,$primary,'operations')) return true;
    if (!\AchBot\Telegram\Conversation\editorAcceptsUpdate($cached,$actor,$update)) return true;
    $message=$frame->message_id;$now=time();$back=achbotBroadcastRootAction($db,$actor);
    $origin=achbotBroadcastListOrigin($cached);
    try {
        if (preg_match('/^broadcastAuto(List|Archived)_([0-9]+)$/D',$action,$m)) {
            $scope=$m[1]==='Archived'?'archived':'rule';
            if (($origin['list']['kind']??null)!==$scope) $origin['list']=['kind'=>$scope,'query'=>''];
            $origin['list']['page']=(int)$m[2];unset($origin['dispatch'],$origin['draft_return'],$origin['rule']);
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db):void{},$origin);
            achbotAutomationListView($db,$actor,$message,$scope,(int)$m[2]);
        } elseif (preg_match('/^broadcastAutoRule_([1-9][0-9]*)(?:_([0-9]+))?$/D',$action,$m)) {
            $id=(int)$m[1];$before=(int)($m[2]??0);
            $rule=achbotProviderRow($db,'SELECT state FROM broadcast_automations WHERE id=?','i',[$id]);
            if (!$rule) throw new DomainException('automation_rule_missing');
            $origin=achbotAutomationRuleOrigin($origin,$id,$before,$rule['state']);
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db):void{},$origin);
            achbotAutomationRuleView($db,$actor,$message,$id,$before);
        } elseif (preg_match('/^broadcastAutoA_(e|a)_([1-9][0-9]*)_([a-f0-9]{32})$/D',$action,$m)) {
            $id=(int)$m[2];$back=achbotAutomationRuleAction($id,achbotAutomationRuleCursor($origin,$id));
            $rule=achbotProviderRow($db,'SELECT state,revision FROM broadcast_automations WHERE id=?','i',[$id]);
            if (!$rule || !hash_equals($rule['revision'],$m[3])) throw new DomainException('automation_state_stale');
            achbotBroadcastCleanupEmit($actor,$message,achbotMessage($m[1]==='e'?'broadcast.auto.confirm_end':'broadcast.auto.confirm_archive'),[
                achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.confirm_transition'),'broadcastAutoD_'.$m[1].'_'.$id.'_'.$m[3]),
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$back)]);
        } elseif (preg_match('/^broadcastAutoD_(e|a)_([1-9][0-9]*)_([a-f0-9]{32})$/D',$action,$m)) {
            $id=(int)$m[2];$rev=$m[3];$change=$m[1]==='e'?'end':'archive';
            $rule=achbotProviderRow($db,'SELECT state FROM broadcast_automations WHERE id=?','i',[$id]);
            if (!$rule) throw new DomainException('automation_rule_missing');
            $origin=achbotAutomationRuleOrigin($origin,$id,achbotAutomationRuleCursor($origin,$id),$rule['state']);
            $back=achbotAutomationRuleAction($id,$origin['rule']['before']);
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static fn(mysqli $db)=>achbotAutomationStateLocked($db,$actor,$primary,$id,$rev,$change,$now),$origin);
            achbotAutomationRuleView($db,$actor,$message,$id);
        } elseif (preg_match('/^broadcastAutoPause_([1-9][0-9]*)_([a-f0-9]{32})$/D',$action,$m)) {
            $id=(int)$m[1];$back=achbotAutomationRuleAction($id,achbotAutomationRuleCursor($origin,$id));$rev=$m[2];
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static fn(mysqli $db)=>achbotAutomationStateLocked($db,$actor,$primary,$id,$rev,'pause',$now));
            achbotAutomationRuleView($db,$actor,$message,$id);
        } elseif (preg_match('/^broadcastAutoReview_([1-9][0-9]*)$/D',$action,$m)) {
            $id=(int)$m[1];$back=achbotAutomationRuleAction($id,achbotAutomationRuleCursor($origin,$id));
            if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
                !$db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') ||
                !$db->begin_transaction(MYSQLI_TRANS_START_READ_ONLY|MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT))
                throw new RuntimeException('automation_review_begin');
            try {$f=achbotAutomationReviewFacts($db,$actor,$primary,$id,$now,false);if (!$db->commit()) throw new RuntimeException('automation_review_commit');}
            catch (Throwable $e) {$db->rollback();throw $e;}
            achbotBroadcastEmitPrivateContent($f['job'],$actor,achbotAutomationApprovalBody($f),[
                achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.resume'),'broadcastAutoResume_'.$id.'_'.$f['token']),
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$back)],$message);
        } elseif (preg_match('/^broadcastAutoResume_([1-9][0-9]*)_([a-f0-9]{24})$/D',$action,$m)) {
            $id=(int)$m[1];$back=achbotAutomationRuleAction($id,achbotAutomationRuleCursor($origin,$id));$token=$m[2];
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static fn(mysqli $db)=>achbotAutomationReapproveLocked($db,$actor,$primary,$id,$token,$now));
            achbotAutomationRuleView($db,$actor,$message,$id);
        } else throw new DomainException('broadcast_draft_stale');
    } catch (Throwable $e) {
        achbotBroadcastActionRouteError($actor,$message,$back,$e);
    }
    return true;
}
