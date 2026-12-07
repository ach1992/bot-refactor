<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/HistoryCleanupRoutes.php';

function achbotBroadcastPreferenceHandle(mysqli $db,int $actor,int $primary,$update): bool {
    $action=$update->callback_query->data??null;
    if (!is_string($action) || !str_starts_with($action,'broadcastMarketing')) return false;
    if (!achbotAdminCanFor($db,$actor,$primary,'operations')) return true;
    $frame=\AchBot\Telegram\Conversation\source($update,$actor,true);
    if (!$frame || !\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id)) return true;
    $back=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastMarketing');
    $rows=[];$body=achbotMessage('broadcast.preference.unavailable');
    if ($action==='broadcastMarketing') {
        $body=achbotMessage('broadcast.preference.menu');
        $rows=[
            achbotBroadcastCleanupButton(achbotMessage('broadcast.preference.all'),'broadcastMarketingPreview_0'),
            achbotBroadcastCleanupButton(achbotMessage('broadcast.preference.groups'),'broadcastMarketingGroups_0'),
            achbotBroadcastCleanupButton(achbotMessage('broadcast.preference.stats'),'broadcastMarketingStats'),
            achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),achbotBroadcastRootAction($db,$actor))];
    } elseif (preg_match('/^broadcastMarketingGroups_([0-9]+)$/D',$action,$m)) {
        $after=filter_var($m[1],FILTER_VALIDATE_INT,['options'=>['min_range'=>0,'max_range'=>2147483647]]);
        if ($after===false) return true;
        $r=achbotBroadcastQuery($db,'SELECT id,title FROM customer_segments WHERE archived_at IS NULL AND id>? ORDER BY id LIMIT 21',[$after]);
        $last=0;$more=false;
        foreach ($r as $row) {
            if (count($rows)===20) {$more=true;break;}
            $last=(int)$row['id'];$rows[]=achbotBroadcastCleanupButton(\AchBot\Presentation\Text\namedReference($last,$row['title'],64),'broadcastMarketingPreview_'.$last);
        }
        $r->free();
        if ($more) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.next_segments'),'broadcastMarketingGroups_'.$last);
        if ($after>0) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.first_segments'),'broadcastMarketingGroups_0');
        $body=achbotMessage('broadcast.routes.saved_segments');$rows[]=$back;
    } elseif ($action==='broadcastMarketingStats' || preg_match('/^broadcastMarketingPreview_([0-9]+)$/D',$action,$m)) {
        $stats=$action==='broadcastMarketingStats';
        $scope=$stats?0:filter_var($m[1],FILTER_VALIDATE_INT,['options'=>['min_range'=>0,'max_range'=>2147483647]]);
        if ($scope===false) return true;
        $p=achbotMarketingGroupPreview($db,$actor,$primary,$scope);
        if ($p!==null) {
            $body=achbotMessageHtml('broadcast.preference.summary',[
                'group'=>$scope===0?achbotMessage('labels.all_users_button'):\AchBot\Presentation\Text\namedReference($scope,$p['title']??''),
                'enabled'=>number_format($p['enabled']),'disabled'=>number_format($p['disabled']),
                'excluded'=>number_format($p['excluded'])]);
            if (!$stats) {
                if ($p['disabled']) {
                    $body.="\n\n".achbotMessage('broadcast.preference.warning');
                    $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.preference.confirm'),'broadcastMarketingGo_'.$scope.'_'.$p['token']);
                } else $body.="\n\n".achbotMessage('broadcast.preference.empty');
            }
        }
        $rows[]=$back;
    } elseif (preg_match('/^broadcastMarketingGo_([0-9]+)_([a-f0-9]{24})$/D',$action,$m)) {
        $scope=filter_var($m[1],FILTER_VALIDATE_INT,['options'=>['min_range'=>0,'max_range'=>2147483647]]);
        if ($scope===false) return true;
        $r=achbotMarketingGroupRestore($db,$actor,$primary,$scope,$m[2]);
        $body=$r['status']==='restored'?achbotMessageHtml('broadcast.preference.done',['count'=>number_format($r['count'])]):
            achbotMessage($r['status']==='stale'?'broadcast.preference.stale':'broadcast.preference.unavailable');
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.refresh_preview'),'broadcastMarketingPreview_'.$scope);
        $rows[]=$back;
    } else return true;
    achbotBroadcastCleanupEmit($actor,$frame->message_id,$body,$rows);
    return true;
}
