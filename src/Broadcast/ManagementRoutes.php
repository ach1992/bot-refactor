<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/AutomationRoutes.php';
require_once __DIR__.'/../Finance/PromotionDrafts.php';
use AchBot\Presentation\AdminRich as Rich;

/** The same root is rendered from both admin and marketing navigation. */
function achbotBroadcastRootProjection(mysqli $db,int $actor,int $primary,?array $origin,?string $notice=null): array {
    $current=(int)achbotProviderRow($db,'SELECT COUNT(*) AS n FROM send_list WHERE state IN (1,2)')['n'];
    $rules=(int)achbotProviderRow($db,"SELECT COUNT(*) AS n FROM broadcast_automations WHERE state='active'")['n'];
    $drafts=achbotPromotionDraftCount($db,$actor,$primary,'broadcast','');
    $blocks=[Rich\heading(achbotMessage('broadcast.auto.ads'),1)];
    if ($notice!==null) $blocks[]=Rich\paragraph($notice);
    $blocks[]=Rich\facts([
        [achbotMessage('broadcast.manage.current'),number_format($current)],
        [achbotMessage('broadcast.manage.active_rules'),number_format($rules)],
        [achbotMessage('broadcast.auto.drafts'),number_format($drafts)]
    ],'right');
    $rows=[
        achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.new_send'),'broadcastStart'),
        achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.rules'),'broadcastAutoList_0'),
        achbotBroadcastCleanupButton(achbotMessage('broadcast.manage.history'),'broadcastHistory_0'),
        achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.drafts'),'broadcastAutoDrafts_0'),
        achbotBroadcastCleanupButton(achbotMessage('broadcast.preference.menu'),'broadcastMarketing')
    ];
    if ($current>0) array_splice($rows,2,0,[achbotBroadcastCleanupButton(achbotMessage('broadcast.manage.current'),'broadcastCurrent_0')]);
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),match($origin['kind']??null){
        'marketing'=>'promoHome','dependency'=>'promoDepReturn_'.$origin['token'],default=>'managePanel'});
    return [Rich\document($blocks),$rows];
}
function achbotBroadcastRootRender(mysqli $db,int $actor,int $primary,?int $message,?array $origin,?string $notice=null): void {
    [$body,$rows]=achbotBroadcastRootProjection($db,$actor,$primary,$origin,$notice);
    achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
}
/** A new occurrence owns its approved timing projection; old occurrences
 * without this evidence are labelled automated, never inferred from a
 * subsequently edited rule's current schedule. */
function achbotBroadcastDispatchMode(array $job): string {
    if ($job['automation_id']===null)
        return achbotMessage($job['audience_frozen_at']===null?'broadcast.auto.unavailable':'broadcast.auto.immediate');
    $c=achbotAutomationDraftConfig($job);
    return $c===null?achbotMessage('broadcast.manage.automated_unknown'):achbotAutomationModeLabel($c);
}
function achbotBroadcastDispatchRead(mysqli $db,int $id,bool $editEvidence=false): ?array {
    // Read the current body and latest admitted Edit evidence in the same
    // statement, since Edit admission changes the body before remote work.
    $fields=$editEvidence?',e.id AS edit_id,e.state AS edit_state,
        e.ok_cnt AS edit_ok,e.fail_cnt AS edit_fail,e.unknown_markup_cnt AS edit_unknown':'';
    $join=$editEvidence?" LEFT JOIN bc_jobs e ON e.id=(SELECT MAX(j.id) FROM bc_jobs j WHERE j.broadcast_id=s.id AND j.action='edit')":'';
    return achbotProviderRow($db,'SELECT s.*'.$fields.' FROM send_list s'.$join.' WHERE s.id=? AND s.state IN (1,2,3,4) AND NOT '.achbotBroadcastDiscardedDraftSql('s.'),'i',[$id]);
}
function achbotBroadcastDispatchContentBlocks(array $job): array {
    $blocks=[Rich\paragraph(achbotMessage('broadcast.manage.dispatch_content_note'))];
    if ($job['edit_id']===null)
        $blocks[]=Rich\paragraph(achbotMessage('broadcast.manage.dispatch_edit_unknown'));
    else {
        $blocks[]=Rich\paragraph(achbotMessage('broadcast.manage.dispatch_edit_state',[
            'id'=>(int)$job['edit_id'],'state'=>achbotBroadcastActionStateLabel((int)$job['edit_state'])]));
        $blocks[]=Rich\paragraph(achbotMessage('broadcast.cta.action_summary',[
            'ok'=>(int)$job['edit_ok'],'fail'=>(int)$job['edit_fail']]));
        if ((int)$job['edit_unknown']>0) $blocks[]=Rich\paragraph(achbotMessage('broadcast.cta.skipped_unknown',['count'=>(int)$job['edit_unknown']]));
    }
    return $blocks;
}
function achbotBroadcastDispatchDetail(mysqli $db,int $actor,?int $message,int $id,string $back): void {
    $job=achbotBroadcastDispatchRead($db,$id);
    if (!$job) throw new DomainException('broadcast_report_missing');
    $blocks=[Rich\heading('#'.$id.' — '.($job['title']?:achbotMessage('payment.promotions.draft_untitled')),1),
        Rich\facts([[Rich\label('status'),stateFa((int)$job['state'])],
            [Rich\label('type'),achbotBroadcastDispatchPurpose($job)],
            [Rich\label('mode'),achbotBroadcastDispatchMode($job)],
            [Rich\label('audience'),achbotBroadcastJobLabel($job)],
            [Rich\label('date'),Rich\dateTime($job['occurrence_at']===null?(string)$job['created_at']:achbotAutomationDate((int)$job['occurrence_at']))]],'right'),
        ...achbotBroadcastOutcomeBlocks(achbotBroadcastOutcomeCounts($db,$id))];
    $messages=achbotBroadcastMessageManagementCounts($db,$id);
    $management=achbotBroadcastHistoryManagementState($db,$id);
    $count=static fn(string $key):string=>$management!=='available' && !$messages['retained']?
        achbotMessage('broadcast.auto.unavailable'):number_format($messages[$key]);
    $blocks[]=Rich\facts([[Rich\label('pin_count'),$count('pinned')],
        [Rich\label('deleted_count'),$count('deleted')],
        [Rich\label('pin_unknown'),$count('uncertain')]],'right');
    $blocks[]=Rich\paragraph(achbotMessage('broadcast.routes.cleanup_partial_counts',['retained'=>number_format($messages['retained'])]));
    if ($management==='queued') $blocks[]=Rich\paragraph(achbotMessage('broadcast.routes.cleanup_management_blocked'));
    elseif ($management==='partial') $blocks[]=Rich\paragraph(achbotMessage('broadcast.routes.cleanup_management_partial'));
    $cleanup=achbotBroadcastCleanupStatus($db,$id);
    if ($cleanup!==null) $blocks[]=Rich\paragraph(Rich\catalogLiteral(achbotBroadcastCleanupStatusText($cleanup)));
    $rows=[achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.refresh_status'),'broadcastDispatch_'.$id)];
    if (achbotBroadcastDispatchContentAvailable($job)) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.manage.view_content'),'broadcastViewContent_'.$id);
    $snapshot=achbotBroadcastDraftSnapshot($job);
    if (($snapshot['kind']??null)==='campaign_stage') $rows[]=achbotBroadcastCleanupButton(achbotMessage('payment.campaigns.view'),'promoView_campaign_'.$snapshot['campaign_id']);
    else $rows[]=achbotBroadcastCleanupButton(achbotMessage('payment.promotions.copy_to_draft'),'broadcastCopyDispatch_'.$id.'_'.achbotBroadcastCopyFingerprint($job));
    if (in_array((int)$job['state'],[1,2],true))
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.stop_current'),'broadcastAutoStopAsk_'.$id);
    if (achbotAdDispatchWindows($job)!==null)
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.report'),'broadcastAdReport_'.$id.'_h0');
    if ((int)$job['state']===3) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.manage.sent_messages'),'pinManageSelect_'.$id);
    if (in_array((int)$job['state'],[3,4],true)) {
        $rows[]=achbotBroadcastCleanupButton(achbotBroadcastCleanupModeLabel(1),'broadcastCleanPreview_1_j'.$id);
        $rows[]=achbotBroadcastCleanupButton(achbotBroadcastCleanupModeLabel(2),'broadcastCleanPreview_2_j'.$id);
    }
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$back);
    achbotBroadcastCleanupEmit($actor,$message,Rich\document($blocks),$rows);
}
/** Navigation state is actor-private and contains only the list filter,
 * cursor and a typed return target. No permission is derived from it. */
function achbotBroadcastDispatchBack(mysqli $db,int $actor,int $id): string {
    $origin=achbotBroadcastNavigationFor($db,$actor);
    if ($origin!==null && ($draftBack=achbotBroadcastDraftReturn($origin,'dispatch',$id))!==null) return $draftBack;
    $nav=$origin['dispatch']??null;
    if (is_array($nav) && ($nav['id']??null)===$id && isset($nav['back']))
        return $nav['back'];
    $job=achbotBroadcastDispatchRead($db,$id);
    return $job && in_array((int)$job['state'],[1,2],true)?'broadcastCurrent_0':'broadcastHistory_0';
}
function achbotBroadcastDispatchList(mysqli $db,int $actor,?int $message,string $scope,int $page,?string $notice=null): void {
    $origin=achbotBroadcastNavigationFor($db,$actor);
    $query=($origin['list']['kind']??null)===$scope?($origin['list']['query']??''):'';
    $prefix=$scope==='current'?'broadcastCurrent_':'broadcastHistory_';
    [$filter,$params]=achbotBroadcastListFilter($query,'s.title','s.id');
    $where="s.state IN ".($scope==='current'?'(1,2)':'(3,4)').' AND NOT '.achbotBroadcastDiscardedDraftSql('s.').$filter;
    $count=(int)achbotBroadcastQuery($db,'SELECT COUNT(*) AS n FROM send_list s WHERE '.$where,$params)->fetch_assoc()['n'];
    $page=min($page,max(0,intdiv(max(0,$count-1),10)));
    $q=achbotBroadcastQuery($db,'SELECT * FROM send_list s WHERE '.$where.' ORDER BY s.id DESC LIMIT 10 OFFSET ?',array_merge($params,[$page*10]));
    $items=$q->fetch_all(MYSQLI_ASSOC);$q->free();
    $blocks=[Rich\heading(achbotMessage($scope==='current'?'broadcast.manage.current':'broadcast.manage.history'),1)];
    if ($notice!==null) $blocks[]=Rich\paragraph($notice);
    $blocks[]=Rich\facts([[achbotMessage('broadcast.manage.list_count'),number_format($count)]],'right');
    if ($query!=='') $blocks[]=Rich\paragraph(achbotMessage('payment.promotions.search_results',['query'=>$query]));
    $rows=[];$facts=[];
    foreach ($items as $job) {
        $name='#'.$job['id'].' — '.($job['title']?:achbotMessage('payment.promotions.draft_untitled'));
        $facts[]=[stateFa((int)$job['state']),achbotBroadcastDispatchPurpose($job)."\n".achbotBroadcastDispatchMode($job),$name];
        $rows[]=achbotBroadcastCleanupButton(mb_strimwidth($name,0,64,'…','UTF-8'),'broadcastDispatch_'.$job['id'].'_'.($scope==='current'?'c':'h').$page);
    }
    if ($facts) $blocks[]=Rich\table([Rich\label('status'),Rich\label('type'),Rich\label('title')],$facts,['center','right','right']);
    else $blocks[]=Rich\paragraph(achbotMessage($query===''?'broadcast.auto.empty':'broadcast.manage.no_match'));
    if ($page>0) $rows[]=achbotBroadcastCleanupButton(achbotMessage('purchase.catalogue.previous_page'),$prefix.($page-1));
    if (($page+1)*10<$count) $rows[]=achbotBroadcastCleanupButton(achbotMessage('purchase.catalogue.next_page'),$prefix.($page+1));
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('payment.customer_groups.search'),'broadcastListSearch_'.$scope);
    if ($query!=='') $rows[]=achbotBroadcastCleanupButton(achbotMessage('payment.promotions.search_reset'),'broadcastListReset_'.$scope);
    if ($scope==='history') $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.pin_manage_all.button.adbdd32809'),'jobsStatus_0');
    $rows[]=achbotBroadcastCleanupButton(achbotMessage($scope==='current'?'broadcast.manage.history':'broadcast.manage.current'),($scope==='current'?'broadcastHistory_':'broadcastCurrent_').'0');
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),achbotBroadcastRootAction($db,$actor));
    achbotBroadcastCleanupEmit($actor,$message,Rich\document($blocks),$rows);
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
function achbotBroadcastManagementHandle(mysqli $db,int $actor,int $primary,array $cached,$update): bool {
    $cb=isset($update->callback_query);$action=$update->callback_query->data??null;
    if (is_string($action) && preg_match('/^cancelBroadcast([1-9][0-9]*)$/D',$action,$legacy)) $action='broadcastAutoStopAsk_'.$legacy[1];
    $dispatchAction=$cb&&is_string($action)&&preg_match('/^(?:broadcastAutoStop(?:Ask)?_|broadcastAdReport_)/D',$action);
    $input=!$cb && ($cached['step']??null)==='broadcastListSearch' && isset($update->message->text);
    $route=$cb&&is_string($action)&&preg_match('/^(?:broadcastHistory_|broadcastCurrent_|broadcastDispatch_|broadcastOutcome_|broadcastList(?:Search|Reset)_|broadcastViewContent_|broadcastRuleContent_)/D',$action);
    if (!$input&&!$route&&!$dispatchAction) return false;
    $frame=\AchBot\Telegram\Conversation\source($update,$actor,$cb);
    if (!$frame || ($cb&&!\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id)) ||
        !achbotAdminCanFor($db,$actor,$primary,'operations')) return true;
    if (!\AchBot\Telegram\Conversation\editorAcceptsUpdate($cached,$actor,$update)) return true;
    $message=$cb?$frame->message_id:null;$origin=achbotBroadcastListOrigin($cached);
    try {
        if ($input) {
            $scope=$origin['list']['kind']??null;
            if (!in_array($scope,['current','history','rule','archived','preference_stats','preference_restore'],true)) throw new DomainException('broadcast_draft_stale');
            if ($frame->text!==achbotMessage('legacy_buttons.cancel')) {
                $origin['list']['query']=trim($frame->text);$origin['list']['page']=0;
            }
            $page=(int)($origin['list']['page']??0);
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db):void{},$origin);
            if (str_starts_with($scope,'preference_')) achbotBroadcastPreferenceList($db,$actor,null,substr($scope,11),$page);
            elseif (in_array($scope,['rule','archived'],true)) achbotAutomationListView($db,$actor,null,$scope,$page);
            else achbotBroadcastDispatchList($db,$actor,null,$scope,$page);
        } elseif (preg_match('/^broadcast(History|Current)_([0-9]+)$/D',$action,$m)) {
            $scope=$m[1]==='Current'?'current':'history';
            if (($origin['list']['kind']??null)!==$scope) $origin['list']=['kind'=>$scope,'query'=>''];
            $origin['list']['page']=(int)$m[2];unset($origin['dispatch'],$origin['draft_return'],$origin['rule']);
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db):void{},$origin);
            achbotBroadcastDispatchList($db,$actor,$message,$scope,(int)$m[2]);
        } elseif (preg_match('/^broadcastList(Search|Reset)_(current|history|rule|archived|preference_stats|preference_restore)$/D',$action,$m)) {
            $scope=$m[2];
            if ($m[1]==='Reset' || ($origin['list']['kind']??null)!==$scope)
                $origin['list']=['kind'=>$scope,'query'=>'','page'=>0];
            unset($origin['dispatch'],$origin['draft_return'],$origin['rule']);
            if ($m[1]==='Search') {
                $temp=achbotBroadcastNavigationTemp($origin,$update->update_id,time());
                if (\AchBot\Telegram\Conversation\transitionEditor($db,$actor,$cached,'broadcastListSearch',$temp,
                    static fn(mysqli $db)=>achbotBroadcastRequireOperationsLocked($db,$actor,$primary),$update)===null)
                    throw new DomainException('broadcast_draft_stale');
                $back=match($scope){'rule'=>'broadcastAutoList_','archived'=>'broadcastAutoArchived_','current'=>'broadcastCurrent_','preference_stats'=>'broadcastMarketingList_stats_','preference_restore'=>'broadcastMarketingList_restore_',default=>'broadcastHistory_'}.
                    (int)($origin['list']['page']??0);
                achbotBroadcastCleanupEmit($actor,$message,achbotMessage('broadcast.composer.search_prompt'),[
                    achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$back)]);
            } else {
                achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db):void{},$origin);
                if (str_starts_with($scope,'preference_')) achbotBroadcastPreferenceList($db,$actor,$message,substr($scope,11),0);
                elseif (in_array($scope,['rule','archived'],true)) achbotAutomationListView($db,$actor,$message,$scope,0);
                else achbotBroadcastDispatchList($db,$actor,$message,$scope,0);
            }
        } elseif (preg_match('/^broadcastDispatch_([1-9][0-9]*)(?:_([ch][0-9]+|r[1-9][0-9]*(?:_[0-9]+)?))?$/D',$action,$m) ||
            preg_match('/^broadcastOutcome_([1-9][0-9]*)_([0-9]+)$/D',$action,$m)) {
            $id=(int)$m[1];$j=achbotBroadcastDispatchRead($db,$id);
            if (!$j) throw new DomainException('broadcast_report_missing');
            $back=achbotBroadcastDispatchBack($db,$actor,$id);
            if (isset($m[2])) {
                $target=$m[2];
                if ($target[0]==='r') {
                    $rule=(int)explode('_',substr($target,1))[0];
                    if ((int)$j['automation_id']!==$rule) throw new DomainException('broadcast_report_missing');
                    $back='broadcastAutoRule_'.substr($target,1);
                } else $back=$target[0]==='c'?'broadcastCurrent_'.substr($target,1):
                    'broadcastHistory_'.($target[0]==='h'?substr($target,1):$target);
            }
            $origin['dispatch']=['id'=>$id,'back'=>$back];
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db):void{},$origin);
            achbotBroadcastDispatchDetail($db,$actor,$message,$id,$back);
        } elseif (preg_match('/^broadcast(ViewContent|RuleContent)_([1-9][0-9]*)(?:_([0-9]+))?$/D',$action,$m)) {
            $id=(int)$m[2];$rule=$m[1]==='RuleContent';
            if (!$rule && isset($m[3])) throw new DomainException('broadcast_draft_stale');
            $job=$rule?achbotProviderRow($db,'SELECT s.*,a.state AS rule_state FROM broadcast_automations a JOIN send_list s ON s.id=a.template_job_id WHERE a.id=? AND s.state=5','i',[$id]):
                achbotBroadcastDispatchRead($db,$id,true);
            if (!$job||!achbotBroadcastDispatchContentAvailable($job)) throw new DomainException('broadcast_preview_content_unconfirmed');
            if ($rule) {
                $before=(int)($m[3]??0);
                $origin=achbotAutomationRuleOrigin($origin,$id,$before,$job['rule_state']);
                $back=achbotAutomationRuleAction($id,$before);
            } else $back='broadcastDispatch_'.$id;
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db):void{},$origin);
            $blocks=$rule?[Rich\paragraph(achbotMessage('broadcast.manage.rule_content_note'))]:achbotBroadcastDispatchContentBlocks($job);
            achbotBroadcastEmitPrivateContent($job,$actor,Rich\document($blocks),[
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$back)
            ],$message);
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
        } elseif (preg_match('/^broadcastAdReport_([1-9][0-9]*)_(h[0-9]+|r[1-9][0-9]*(?:_[0-9]+)?)$/D',$action,$m)) {
            if (!achbotBroadcastDispatchRead($db,(int)$m[1])) throw new DomainException('broadcast_report_missing');
            achbotAdReportView($db,$actor,$message,(int)$m[1],'broadcastDispatch_'.$m[1]);
        } elseif ($dispatchAction) throw new DomainException('broadcast_draft_stale');
    } catch (Throwable $e) {
        if ($dispatchAction) {
            achbotBroadcastActionRouteError($actor,$message,achbotBroadcastRootAction($db,$actor),$e);
            return true;
        }
        if (!$e instanceof DomainException) error_log('achbot_broadcast_management_unconfirmed actor='.$actor.' class='.get_class($e));
        if ($cb) alert(achbotMessage('broadcast.auto.invalid_or_stale'),true);
        else sendMessage(achbotMessage('broadcast.auto.invalid_or_stale'),null,'HTML',$actor);
    }
    return true;
}
