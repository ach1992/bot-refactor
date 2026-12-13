<?php
declare(strict_types=1);
require_once __DIR__.'/../Presentation/Text.php';
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/HistoryCleanup.php';
require_once __DIR__.'/../../messages/loader.php';
require_once __DIR__.'/../Presentation/AdminRich.php';
use AchBot\Presentation\AdminRich as Rich;

function achbotBroadcastCleanupModeLabel(int $mode): string {
    return achbotMessage($mode===1?'broadcast.routes.cleanup_smart':'broadcast.routes.cleanup_deep');
}
function achbotBroadcastCleanupStatusText(array $row): string {
    $state=match($row['state']) {
        'queued'=>achbotMessage('broadcast.routes.cleanup_state_queued'),
        'done'=>achbotMessage('broadcast.routes.cleanup_state_done'),
        'revoked'=>achbotMessage('broadcast.routes.cleanup_state_revoked'),
        'reconfirm'=>achbotMessage('broadcast.routes.cleanup_state_reconfirm'),
        default=>throw new RuntimeException('broadcast_cleanup_state_invalid')
    };
    return achbotMessageHtml('broadcast.routes.cleanup_status',[
        'mode'=>achbotBroadcastCleanupModeLabel((int)$row['mode']),'state'=>$state,
        'removed_r'=>number_format((int)$row['removed_recipients']),'planned_r'=>number_format((int)$row['planned_recipients']),
        'removed_m'=>number_format((int)$row['removed_messages']),'planned_m'=>number_format((int)$row['planned_messages'])]);
}
function achbotBroadcastCleanupButton(string $text,string $action): array {
    return [['text'=>$text,'callback_data'=>$action]];
}
function achbotBroadcastCleanupEmit(int $actor,?int $message,string|array $body,array $rows,?int $replyTo=null): ?int {
    $keys=json_encode(['inline_keyboard'=>$rows],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
    if ($message!==null) return \AchBot\Telegram\Conversation\replaceTransient($actor,$message,$body,$keys);
    return \AchBot\Telegram\Conversation\acknowledgedMessage(sendMessage($body,$keys,'HTML',$actor,$replyTo),$actor);
}
/**
 * Render only the committed, still-current editor generation. An exact
 * replacement ACK can move its prompt binding; never reopen a consumed editor.
 */
function achbotBroadcastEmitBoundPrompt(mysqli $db,int $actor,int $rowId,string $step,int $event,?int $message,string $body,array $rows): ?int {
    try {
        if (!\AchBot\Telegram\Conversation\ownsBroadcastProjection($db,$actor))
            throw new LogicException('broadcast_projection_lease_missing');
        $row=achbotProviderRow($db,'SELECT step,temp FROM users WHERE id=? AND userid=?','ii',[$rowId,$actor]);
        $generation=$row?\AchBot\Telegram\Conversation\editorOpeningGeneration($row):null;
        if (!$row || $row['step']!==$step || ($generation['update']??null)!==$event ||
            ($generation['prompt']??null)!==$message) return null;
        $bind=static function(int $new) use($db,$actor,$rowId,$step,$row,$generation,$message):bool {
            if (!\AchBot\Telegram\Conversation\ownsBroadcastProjection($db,$actor)) return false;
            if ($new===$message) {
                $current=achbotProviderRow($db,'SELECT step,temp FROM users WHERE id=? AND userid=?','ii',[$rowId,$actor]);
                return $current===$row;
            }
            $temp=achbotBroadcastNavigationTemp(achbotBroadcastNavigation($row),$generation['update'],$generation['opened_at'],$new);
            $q=achbotProviderStatement($db,'UPDATE users SET temp=? WHERE id=? AND userid=? AND BINARY step=BINARY ? AND BINARY temp=BINARY ?',
                'siiss',[$temp,$rowId,$actor,$step,$row['temp']]);
            $changed=$q->affected_rows;$q->close();
            if ($changed!==1) {
                error_log('achbot_broadcast_prompt_binding_lost actor='.$actor.' message_id='.$new);
                return false;
            }
            return true;
        };
        $keys=json_encode(['inline_keyboard'=>$rows],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
        if ($message!==null)
            return \AchBot\Telegram\Conversation\replaceTransientResult($actor,$message,$body,$keys,bind:$bind)['message_id'];
        $new=\AchBot\Telegram\Conversation\acknowledgedMessage(sendMessage($body,$keys,'HTML',$actor),$actor);
        return $new!==null && $bind($new)?$new:null;
    } catch (Throwable $e) {
        error_log('achbot_broadcast_prompt_binding_unconfirmed actor='.$actor.' class='.get_class($e));
        return null;
    }
}
function achbotBroadcastOpenInlinePrompt(mysqli $db,int $actor,int $primary,array $cached,$update,string $step,?int $message,string $body,array $rows): bool {
    if (!achbotBroadcastOpenEditor($db,$actor,$primary,$cached,$step,$update,$message)) return false;
    $new=achbotBroadcastEmitBoundPrompt($db,$actor,(int)$cached['id'],$step,$update->update_id,$message,$body,$rows);
    $previous=\AchBot\Telegram\Conversation\broadcastEditorPrompt($cached);
    if ($new!==null && $previous!==null && $previous!==$message && $previous!==$new)
        \AchBot\Telegram\Conversation\retireTransientControls($actor,$previous);
    return true;
}
/** Shared advisory presentation; cleanup eligibility and authorization remain
 * with the calling domain. Paging is not a limit on affected definitions. */
function achbotBroadcastCleanupDependencyPage(array $dependent,int $page,string $prefix): array {
    $blocks=[];$rows=[];
    if ($dependent) {
        $blocks[]=Rich\paragraph(achbotMessage('payment.campaigns.stage_cleanup_warning',['count'=>number_format(count($dependent))]));
        $pairs=[];
        foreach ($dependent as $stage) foreach ($stage['occurrences'] as $occurrence)
            $pairs[]=[$stage['id'],$stage['title'],$occurrence];
        $page=min($page,intdiv(count($pairs)-1,10));
        foreach (array_slice($pairs,$page*10,10) as [$stage,$title,$occurrence])
            $blocks[]=Rich\paragraph(achbotMessage('payment.campaigns.stage_cleanup_pair',
                ['stage'=>$stage,'title'=>mb_strimwidth($title,0,64,'…','UTF-8'),'occurrence'=>$occurrence]));
        if ($page>0) $rows[]=achbotBroadcastCleanupButton('‹ '.$page,$prefix.($page-1));
        if (($page+1)*10<count($pairs)) $rows[]=achbotBroadcastCleanupButton(($page+2).' ›',$prefix.($page+1));
    }
    return ['blocks'=>$blocks,'rows'=>$rows];
}
function achbotBroadcastCleanupShowPreview(mysqli $db,int $actor,int $primary,?int $message,int $mode,string $scope,int $page=0): void {
    $p=achbotBroadcastCleanupPreview($db,$actor,$primary,$mode,$scope);
    $rows=[];$label=achbotBroadcastCleanupModeLabel($mode);
    $scopeText=$scope[0]==='j'?
        achbotMessage('broadcast.routes.cleanup_scope_job',['id'=>substr($scope,1)]):
        achbotMessage('broadcast.routes.cleanup_scope_date',['date'=>substr($scope,1,4).'-'.substr($scope,5,2).'-'.substr($scope,7,2)]);
    if ($p===null) $body=achbotMessage('broadcast.routes.cleanup_unavailable');
    else {
        $size=$p['estimated_bytes']===null?achbotMessage('broadcast.routes.cleanup_unknown_size'):
            achbotMessage('broadcast.routes.cleanup_size',['mib'=>number_format($p['estimated_bytes']/1048576,2)]);
        if ($scope[0]==='j' && $p['jobs']) $scopeText.=' | '.mb_strimwidth((string)$p['jobs'][0]['title'],0,100,'…','UTF-8');
        $labelKey=static fn(string $key)=>Rich\label($key);
        $blocks=[Rich\heading($label,1),Rich\facts([
            [$labelKey('scope'),$scopeText],
            [$labelKey('jobs'),number_format(count($p['jobs']))],
            [$labelKey('recipients'),number_format($p['recipients'])],
            [$labelKey('messages'),number_format($p['messages'])],
            [$labelKey('blocked_jobs'),number_format($p['blocked'])],
            [$labelKey('empty_jobs'),number_format($p['empty'])],
            [$labelKey('estimated_size'),$size]
        ],'right'),Rich\paragraph($labelKey('cleanup_note'))];
        if ($p['tracked_entries'] || $p['automated']) $blocks[]=Rich\paragraph(achbotMessage('broadcast.auto.cleanup_preserved',[
            'tracked'=>number_format($p['tracked_entries']),'automated'=>number_format($p['automated'])]));
        require_once __DIR__.'/CampaignStages.php';
        $dependent=achbotCampaignStageCleanupDependencies($db,array_column($p['jobs'],'id'));
        $advisory=achbotBroadcastCleanupDependencyPage($dependent,$page,'broadcastCleanPreview_'.$mode.'_'.$scope.'_p');
        array_push($blocks,...$advisory['blocks']);array_push($rows,...$advisory['rows']);
        if ($mode===2) {
            $blocks[]=Rich\paragraph(achbotMessage('broadcast.routes.cleanup_deep_warning'));
            $blocks[]=Rich\facts([
                [$labelKey('pinned'),number_format($p['retained_pinned'])],
                [$labelKey('pin_unknown'),number_format($p['retained_uncertain'])]
            ]);
        }
        if ($p['jobs']) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.cleanup_confirm'),
            'broadcastCleanGo_'.$mode.'_'.$scope.'_'.$p['token']);
        else $blocks[]=Rich\paragraph(achbotMessage('broadcast.routes.cleanup_no_data'));
        $body=Rich\document($blocks);
    }
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.cleanup_refresh'),'broadcastCleanPreview_'.$mode.'_'.$scope);
    $back=$scope[0]==='j'?'broadcastDispatch_'.substr($scope,1):'broadcastCleanup';
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$back);
    achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
}

/** Current bot/private callback source and editor generation are transport
 * checks; all writes/approval semantics belong to the shared domain. */
function achbotBroadcastCleanupHandle(mysqli $db,int $actor,int $primary,array $cached,$update): bool {
    $action=$update->callback_query->data??null;
    $input=$update->message->text??null;
    $step=(string)($cached['step']??'');
    $callback=is_string($action) && (str_starts_with($action,'broadcastClean'));
    $dateInput=is_string($input) && !isset($update->callback_query) && preg_match('/^broadcastCleanupDate_([12])$/D',$step,$d);
    if (!$callback && !$dateInput) return false;
    if (!achbotAdminCanFor($db,$actor,$primary,achbotAdminRequestCapability($callback?$action:$step)??'bot_settings')) return true;
    $frame=\AchBot\Telegram\Conversation\source($update,$actor,$callback);
    if (!$frame || ($callback && !\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id))) return true;
    if (!$callback && !\AchBot\Telegram\Conversation\editorAcceptsUpdate($cached,$actor,$update)) return true;
    $message=$callback?$frame->message_id:\AchBot\Telegram\Conversation\broadcastEditorPrompt($cached);
    $back=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'st|home');
    if ($callback && $action==='broadcastCleanup') {
        if (preg_match('/\AbroadcastCleanupDate_[12]\z/D',$step) &&
            \AchBot\Telegram\Conversation\transitionEditor($db,$actor,$cached,update:$update)===null) return true;
        $guide=explode("\n\n",Rich\catalogLiteral(achbotMessage('broadcast.routes.cleanup_intro')),2);
        $blocks=[Rich\heading($guide[0],1)];
        foreach (explode("\n",$guide[1]) as $line) $blocks[]=Rich\paragraph($line);
        achbotBroadcastCleanupEmit($actor,$message,Rich\document($blocks),[
            achbotBroadcastCleanupButton(achbotBroadcastCleanupModeLabel(1),'broadcastCleanupDate_1'),
            achbotBroadcastCleanupButton(achbotBroadcastCleanupModeLabel(2),'broadcastCleanupDate_2'),
            achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.cleanup_requests'),'broadcastCleanupRequests_0'),$back]);
    } elseif ($callback && preg_match('/^broadcastCleanupDate_([12])$/D',$action,$m)) {
        if (!achbotBroadcastOpenInlinePrompt($db,$actor,$primary,$cached,$update,$action,$message,
            achbotMessage('broadcast.routes.cleanup_date_prompt'),[
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastCleanup')])) return true;
    } elseif ($dateInput) {
        if ($input===achbotMessage('legacy_buttons.cancel')) return false;
        $digits=\AchBot\Presentation\Text\decimalDigits(trim($input));
        $scope=preg_match('/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/D',$digits)?'d'.str_replace('-','',$digits):'';
        if (achbotBroadcastCleanupScope($scope)===null) {
            achbotBroadcastCleanupEmit($actor,$message,achbotMessage('broadcast.routes.cleanup_invalid_date'),[
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastCleanup')]);return true;
        }
        if (\AchBot\Telegram\Conversation\editorOpeningGeneration($cached)===null ||
            \AchBot\Telegram\Conversation\transitionEditor($db,$actor,$cached,'none',null,
                static function(mysqli $db) use($actor,$primary): void {
                    if (!achbotAdminCanLocked($db,$actor,$primary,'bot_settings')) throw new DomainException('broadcast_cleanup_denied');
                },$update)===null) return true;
        achbotBroadcastCleanupShowPreview($db,$actor,$primary,$message,(int)$d[1],$scope);
    } elseif ($callback && preg_match('/^broadcastCleanPreview_([12])_(j[1-9][0-9]*|d[0-9]{8})(?:_p([0-9]+))?$/D',$action,$m)) {
        achbotBroadcastCleanupShowPreview($db,$actor,$primary,$message,(int)$m[1],$m[2],(int)($m[3]??0));
    } elseif ($callback && preg_match('/^broadcastCleanGo_([12])_(j[1-9][0-9]*|d[0-9]{8})_([a-f0-9]{24})$/D',$action,$m)) {
        $result=achbotBroadcastCleanupConfirm($db,$actor,$primary,(int)$m[1],$m[2],$m[3]);
        $body=$result['status']==='queued'?achbotMessageHtml('broadcast.routes.cleanup_queued',['count'=>$result['jobs']]):
            achbotMessage($result['status']==='stale'?'broadcast.routes.cleanup_stale':'broadcast.routes.cleanup_unavailable');
        $rows=[achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.cleanup_refresh'),'broadcastCleanPreview_'.$m[1].'_'.$m[2])];
        if ($m[2][0]==='j') $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastDispatch_'.substr($m[2],1));
        elseif (achbotAdminCanFor($db,$actor,$primary,'bot_settings')) {
            $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.cleanup_requests'),'broadcastCleanupRequests_0');
            $rows[]=$back;
        }
        achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
    } elseif ($callback && preg_match('/^broadcastCleanupRequests_([0-9]+)$/D',$action,$m)) {
        $page=filter_var($m[1],FILTER_VALIDATE_INT,['options'=>['min_range'=>0,'max_range'=>intdiv(PHP_INT_MAX,10)]]);
        if ($page===false) return true;
        $r=achbotBroadcastQuery($db,"SELECT c.*,s.title FROM broadcast_history_cleanup c JOIN send_list s ON s.id=c.broadcast_id
            ORDER BY c.id DESC LIMIT 11 OFFSET ?",[$page*10]);
        $all=$r->fetch_all(MYSQLI_ASSOC);$r->free();$more=count($all)>10;if ($more) array_pop($all);
        $body=achbotMessage('broadcast.routes.cleanup_requests_title');$rows=[];
        foreach ($all as $row) {
            $body.="\n\n".achbotMessageHtml('broadcast.routes.cleanup_requests_row',[
                'id'=>$row['broadcast_id'],'title'=>mb_strimwidth((string)$row['title'],0,48,'…','UTF-8')])."\n".achbotBroadcastCleanupStatusText($row);
        }
        if (!$all) $body.="\n\n".achbotMessage('broadcast.routes.cleanup_requests_empty');
        if ($page>0) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.broadcast_start.button.4210cf7432'),'broadcastCleanupRequests_'.($page-1));
        if ($more) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.broadcast_start.button.876ba507e6'),'broadcastCleanupRequests_'.($page+1));
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastCleanup');
        achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
    }
    return true;
}
