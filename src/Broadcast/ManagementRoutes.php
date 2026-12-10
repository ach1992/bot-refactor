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
function achbotBroadcastDispatchPurpose(array $job): string {
    return $job['delivery_purpose']===null?achbotMessage('broadcast.auto.unavailable'):
        achbotMessage($job['delivery_purpose']==='marketing'?'broadcast.auto.purpose_marketing_label':'broadcast.auto.purpose_service_label');
}
function achbotBroadcastDispatchRead(mysqli $db,int $id): ?array {
    return achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? AND state IN (1,2,3,4) AND NOT '.achbotBroadcastDiscardedDraftSql(),'i',[$id]);
}
function achbotBroadcastDispatchContentAvailable(array $job): bool {
    if ($job['type']==='forwardall'||achbotBroadcastIsCopy($job))
        return (int)$job['chat_id']!==0 && (int)$job['message_id']>0;
    return is_string($job['text_html']??null) && ($job['type']==='text'||is_string($job['file_id']??null));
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
    $messages=achbotProviderRow($db,'SELECT COALESCE(SUM(pinned=1 AND deleted=0),0) AS pinned,
        COALESCE(SUM(deleted=1),0) AS deleted,COALESCE(SUM(pin_uncertain=1 AND deleted=0),0) AS uncertain
        FROM bc_messages WHERE broadcast_id=?','i',[$id]);
    $blocks[]=Rich\facts([[Rich\label('pin_count'),number_format((int)$messages['pinned'])],
        [Rich\label('deleted_count'),number_format((int)$messages['deleted'])],
        [Rich\label('pin_unknown'),number_format((int)$messages['uncertain'])]],'right');
    $cleanup=achbotBroadcastCleanupStatus($db,$id);
    if ($cleanup!==null) $blocks[]=Rich\paragraph(Rich\catalogLiteral(achbotBroadcastCleanupStatusText($cleanup)));
    $rows=[achbotBroadcastCleanupButton(achbotMessage('broadcast.auto.refresh_status'),'broadcastDispatch_'.$id)];
    if (achbotBroadcastDispatchContentAvailable($job)) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.manage.view_content'),'broadcastViewContent_'.$id);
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
function achbotBroadcastListFilter(string $query,string $title,string $id): array {
    if ($query==='') return ['',[]];
    $pattern='%'.strtr($query,['!'=>'!!','%'=>'!%','_'=>'!_']).'%';
    $digits=\AchBot\Presentation\Text\decimalDigits(trim($query));
    if (preg_match('/^#?([1-9][0-9]{0,9})$/D',$digits,$m) && (int)$m[1]<=2147483647)
        return [" AND ($title LIKE ? ESCAPE '!' OR $id=?)",[$pattern,(int)$m[1]]];
    return [" AND $title LIKE ? ESCAPE '!'",[$pattern]];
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
function achbotBroadcastListOrigin(array $cached): array {
    return achbotBroadcastNavigation($cached)??['kind'=>'admin'];
}
function achbotBroadcastManagementHandle(mysqli $db,int $actor,int $primary,array $cached,$update): bool {
    $cb=isset($update->callback_query);$action=$update->callback_query->data??null;
    $input=!$cb && ($cached['step']??null)==='broadcastListSearch' && isset($update->message->text);
    $route=$cb&&is_string($action)&&preg_match('/^(?:broadcastHistory_|broadcastCurrent_|broadcastDispatch_|broadcastOutcome_|broadcastList(?:Search|Reset)_|broadcastViewContent_|broadcastRuleContent_)/D',$action);
    if (!$input&&!$route) return false;
    $frame=\AchBot\Telegram\Conversation\source($update,$actor,$cb);
    if (!$frame || ($cb&&!\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id)) ||
        !achbotAdminCanFor($db,$actor,$primary,'operations')) return true;
    $message=$cb?$frame->message_id:null;$origin=achbotBroadcastListOrigin($cached);
    try {
        if ($input) {
            if (!\AchBot\Telegram\Conversation\editorAcceptsUpdate($cached,$actor,$update)) return true;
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
            $origin['list']['page']=(int)$m[2];unset($origin['dispatch'],$origin['draft_return']);
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db):void{},$origin);
            achbotBroadcastDispatchList($db,$actor,$message,$scope,(int)$m[2]);
        } elseif (preg_match('/^broadcastList(Search|Reset)_(current|history|rule|archived|preference_stats|preference_restore)$/D',$action,$m)) {
            $scope=$m[2];
            if ($m[1]==='Reset' || ($origin['list']['kind']??null)!==$scope)
                $origin['list']=['kind'=>$scope,'query'=>'','page'=>0];
            unset($origin['dispatch'],$origin['draft_return']);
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
        } elseif (preg_match('/^broadcast(ViewContent|RuleContent)_([1-9][0-9]*)$/D',$action,$m)) {
            $id=(int)$m[2];$rule=$m[1]==='RuleContent';
            $job=$rule?achbotProviderRow($db,'SELECT s.* FROM broadcast_automations a JOIN send_list s ON s.id=a.template_job_id WHERE a.id=? AND s.state=5','i',[$id]):
                achbotBroadcastDispatchRead($db,$id);
            if (!$job||!achbotBroadcastDispatchContentAvailable($job)) throw new DomainException('broadcast_preview_content_unconfirmed');
            $identity=achbotBroadcastPresentContent($job,$actor);
            if ($identity===null) throw new DomainException('broadcast_preview_content_unconfirmed');
            $note=achbotMessage($rule?'broadcast.manage.rule_content_note':'broadcast.manage.dispatch_content_note');
            if (($identity['fidelity']??null)!==null) $note.="\n".achbotMessage($identity['fidelity']==='emoji'?'broadcast.cta.preview_emoji':'broadcast.cta.preview_plain');
            achbotBroadcastCleanupEmit($actor,null,Rich\document([Rich\paragraph($note)]),[
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),($rule?'broadcastAutoRule_':'broadcastDispatch_').$id)
            ],$identity['message_id']);
        }
    } catch (Throwable $e) {
        if (!$e instanceof DomainException) error_log('achbot_broadcast_management_unconfirmed actor='.$actor.' class='.get_class($e));
        if ($cb) alert(achbotMessage('broadcast.auto.invalid_or_stale'),true);
        else sendMessage(achbotMessage('broadcast.auto.invalid_or_stale'),null,'HTML',$actor);
    }
    return true;
}

