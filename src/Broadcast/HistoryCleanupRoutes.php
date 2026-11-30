<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/HistoryCleanup.php';
require_once __DIR__.'/../../messages/loader.php';

function achbotBroadcastCleanupModeLabel(int $mode): string {
    return achbotMessage($mode===1?'broadcast.routes.cleanup_smart':'broadcast.routes.cleanup_deep');
}
function achbotBroadcastCleanupStatusText(array $row): string {
    $state=match($row['state']) {
        'queued'=>achbotMessage('broadcast.routes.cleanup_state_queued'),
        'done'=>achbotMessage('broadcast.routes.cleanup_state_done'),
        'revoked'=>achbotMessage('broadcast.routes.cleanup_state_revoked'),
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
function achbotBroadcastCleanupEmit(int $actor,?int $message,string $body,array $rows,?int $replyTo=null): void {
    $keys=json_encode(['inline_keyboard'=>$rows],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
    if ($message!==null) \AchBot\Telegram\Conversation\replaceTransient($actor,$message,$body,$keys);
    else sendMessage($body,$keys,'HTML',$actor,$replyTo);
}
function achbotBroadcastCleanupShowPreview(mysqli $db,int $actor,int $primary,?int $message,int $mode,string $scope): void {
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
        $body=achbotMessageHtml('broadcast.routes.cleanup_preview',[
            'mode'=>$label,'scope'=>$scopeText,'jobs'=>number_format(count($p['jobs'])),
            'recipients'=>number_format($p['recipients']),'messages'=>number_format($p['messages']),
            'blocked'=>number_format($p['blocked']),'empty'=>number_format($p['empty']),'size'=>$size]);
        if ($p['tracked_entries'] || $p['automated']) $body.="\n\n".achbotMessageHtml('broadcast.auto.cleanup_preserved',[
            'tracked'=>number_format($p['tracked_entries']),'automated'=>number_format($p['automated'])]);
        if ($mode===2) $body.="\n\n".achbotMessage('broadcast.routes.cleanup_deep_warning');
        if ($p['jobs']) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.cleanup_confirm'),
            'broadcastCleanGo_'.$mode.'_'.$scope.'_'.$p['token']);
        else $body.="\n\n".achbotMessage('broadcast.routes.cleanup_no_data');
    }
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.cleanup_refresh'),'broadcastCleanPreview_'.$mode.'_'.$scope);
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastCleanup');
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
    if (!achbotAdminCanFor($db,$actor,$primary,'operations')) return true;
    $frame=\AchBot\Telegram\Conversation\source($update,$actor,$callback);
    if (!$frame || ($callback && !\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id))) return true;
    $message=$callback?$frame->message_id:null;
    $back=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastHistory_0');
    if ($callback && $action==='broadcastCleanup') {
        achbotBroadcastCleanupEmit($actor,$message,achbotMessage('broadcast.routes.cleanup_intro'),[
            achbotBroadcastCleanupButton(achbotBroadcastCleanupModeLabel(1),'broadcastCleanupDate_1'),
            achbotBroadcastCleanupButton(achbotBroadcastCleanupModeLabel(2),'broadcastCleanupDate_2'),
            achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.cleanup_requests'),'broadcastCleanupRequests_0'),$back]);
    } elseif ($callback && preg_match('/^broadcastCleanupDate_([12])$/D',$action,$m)) {
        if (!achbotBroadcastOpenEditor($db,$actor,$primary,$cached,$action,$update)) return true;
        achbotBroadcastCleanupEmit($actor,$message,achbotMessage('broadcast.routes.cleanup_date_prompt'),[
            achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'mainMenu')]);
    } elseif ($dateInput) {
        if ($input===achbotMessage('legacy_buttons.cancel')) return false;
        $digits=strtr(trim($input),array_combine(preg_split('//u',"\u{06F0}\u{06F1}\u{06F2}\u{06F3}\u{06F4}\u{06F5}\u{06F6}\u{06F7}\u{06F8}\u{06F9}\u{0660}\u{0661}\u{0662}\u{0663}\u{0664}\u{0665}\u{0666}\u{0667}\u{0668}\u{0669}",-1,PREG_SPLIT_NO_EMPTY),str_split('01234567890123456789')));
        $scope=preg_match('/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/D',$digits)?'d'.str_replace('-','',$digits):'';
        if (achbotBroadcastCleanupScope($scope)===null) {
            achbotBroadcastCleanupEmit($actor,null,achbotMessage('broadcast.routes.cleanup_invalid_date'),[
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'mainMenu')]);return true;
        }
        if (\AchBot\Telegram\Conversation\editorOpeningGeneration($cached)===null ||
            \AchBot\Telegram\Conversation\transitionEditor($db,$actor,$cached,'none',null,
                static function(mysqli $db) use($actor,$primary): void {
                    if (!achbotAdminCanLocked($db,$actor,$primary,'operations')) throw new DomainException('broadcast_cleanup_denied');
                },$update)===null) return true;
        achbotBroadcastCleanupShowPreview($db,$actor,$primary,null,(int)$d[1],$scope);
    } elseif ($callback && preg_match('/^broadcastCleanPreview_([12])_(j[1-9][0-9]*|d[0-9]{8})$/D',$action,$m)) {
        achbotBroadcastCleanupShowPreview($db,$actor,$primary,$message,(int)$m[1],$m[2]);
    } elseif ($callback && preg_match('/^broadcastCleanGo_([12])_(j[1-9][0-9]*|d[0-9]{8})_([a-f0-9]{24})$/D',$action,$m)) {
        $result=achbotBroadcastCleanupConfirm($db,$actor,$primary,(int)$m[1],$m[2],$m[3]);
        $body=$result['status']==='queued'?achbotMessageHtml('broadcast.routes.cleanup_queued',['count'=>$result['jobs']]):
            achbotMessage($result['status']==='stale'?'broadcast.routes.cleanup_stale':'broadcast.routes.cleanup_unavailable');
        achbotBroadcastCleanupEmit($actor,$message,$body,[
            achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.cleanup_refresh'),'broadcastCleanPreview_'.$m[1].'_'.$m[2]),
            achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.cleanup_requests'),'broadcastCleanupRequests_0'),$back]);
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
