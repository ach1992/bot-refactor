<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/ManagementRoutes.php';
require_once __DIR__.'/../Finance/PromotionGuidedEditor.php';
use AchBot\Presentation\AdminRich as Rich;

function achbotBroadcastPreferenceBlocks(?array $p,int $scope): array {
    if ($p===null) return [Rich\paragraph(achbotMessage('broadcast.preference.unavailable'))];
    return [Rich\heading($scope===0?achbotMessage('labels.all_users_button'):
        \AchBot\Presentation\Text\namedReference($scope,$p['title']??'')),
        Rich\facts([
            [achbotMessage('broadcast.preference.enabled_effective'),number_format($p['enabled'])],
            [achbotMessage('broadcast.preference.disabled_effective'),number_format($p['disabled'])],
            [achbotMessage('broadcast.preference.excluded_effective'),number_format($p['excluded'])]
        ],'right'),Rich\paragraph(achbotMessage('broadcast.preference.stats_note'))];
}
function achbotBroadcastPreferenceList(mysqli $db,int $actor,?int $message,string $kind,int $after): void {
    $nav=achbotBroadcastNavigationFor($db,$actor);$scope='preference_'.$kind;
    $query=($nav['list']['kind']??null)===$scope?($nav['list']['query']??''):'';
    $prefix=$kind==='stats'?'broadcastMarketingStat_':'broadcastMarketingPreview_';
    $listPrefix='broadcastMarketingList_'.$kind.'_';
    $items=achbotPromoGuideList($db,'segments',$after,$query,null);
    $more=count($items)>20;if ($more) array_pop($items);
    $rows=[];
    if ($after===0 && $query==='') $rows[]=achbotBroadcastCleanupButton(achbotMessage('labels.all_users_button'),$prefix.'0');
    foreach ($items as $item) $rows[]=achbotBroadcastCleanupButton($item['label'],$prefix.$item['id']);
    if ($more) $rows[]=achbotBroadcastCleanupButton(achbotMessage('payment.promotions.next'),$listPrefix.end($items)['id']);
    if ($after>0) $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.first_segments'),$listPrefix.'0');
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('payment.customer_groups.search'),'broadcastListSearch_'.$scope);
    if ($query!=='') $rows[]=achbotBroadcastCleanupButton(achbotMessage('payment.promotions.search_reset'),'broadcastListReset_'.$scope);
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastMarketing');
    $blocks=[Rich\heading(achbotMessage($kind==='stats'?'broadcast.preference.stats':'broadcast.preference.restore_menu'))];
    if ($query!=='') $blocks[]=Rich\paragraph(achbotMessage('payment.promotions.search_results',['query'=>$query]));
    if (!$items) $blocks[]=Rich\paragraph(achbotMessage('broadcast.auto.empty'));
    achbotBroadcastCleanupEmit($actor,$message,Rich\document($blocks),$rows);
}
function achbotBroadcastPreferenceHandle(mysqli $db,int $actor,int $primary,$update): bool {
    $action=$update->callback_query->data??null;
    if (!is_string($action) || !str_starts_with($action,'broadcastMarketing')) return false;
    if (!achbotAdminCanFor($db,$actor,$primary,'operations')) return true;
    $frame=\AchBot\Telegram\Conversation\source($update,$actor,true);
    if (!$frame || !\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id)) return true;
    $rows=[];$blocks=[Rich\heading(achbotMessage('broadcast.preference.menu'),1)];
    if ($action==='broadcastMarketing') {
        array_push($blocks,...achbotBroadcastPreferenceBlocks(achbotMarketingGroupPreview($db,$actor,$primary,0),0));
        $rows=[
            achbotBroadcastCleanupButton(achbotMessage('broadcast.preference.stats'),'broadcastMarketingList_stats_0'),
            achbotBroadcastCleanupButton(achbotMessage('broadcast.preference.restore_menu'),'broadcastMarketingList_restore_0'),
            achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),achbotBroadcastRootAction($db,$actor))];
    } elseif (preg_match('/^broadcastMarketingList_(stats|restore)_([0-9]+)$/D',$action,$m) ||
        preg_match('/^broadcastMarketing(Groups)_([0-9]+)$/D',$action,$m)) {
        $after=filter_var($m[2],FILTER_VALIDATE_INT,['options'=>['min_range'=>0,'max_range'=>2147483647]]);
        if ($after===false) return true;
        $kind=$m[1]==='stats'?'stats':'restore';
        $cached=$GLOBALS['userInfo']??null;
        if (is_array($cached)) {
            $origin=achbotBroadcastListOrigin($cached);$scope='preference_'.$kind;
            if (($origin['list']['kind']??null)!==$scope) $origin['list']=['kind'=>$scope,'query'=>''];
            $origin['list']['page']=$after;
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db):void{},$origin);
        }
        achbotBroadcastPreferenceList($db,$actor,$frame->message_id,$kind,$after);return true;
    } elseif ($action==='broadcastMarketingStats' || preg_match('/^broadcastMarketing(Preview|Stat)_([0-9]+)$/D',$action,$m)) {
        $stats=$action==='broadcastMarketingStats'||$m[1]==='Stat';
        $scope=$action==='broadcastMarketingStats'?0:filter_var($m[2],FILTER_VALIDATE_INT,['options'=>['min_range'=>0,'max_range'=>2147483647]]);
        if ($scope===false) return true;
        $p=achbotMarketingGroupPreview($db,$actor,$primary,$scope);
        array_push($blocks,...achbotBroadcastPreferenceBlocks($p,$scope));
        if (!$stats && $p!==null) {
            if ($p['disabled']) {
                $blocks[]=Rich\paragraph(achbotMessage('broadcast.preference.warning'));
                $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.preference.confirm'),'broadcastMarketingGo_'.$scope.'_'.$p['token']);
            } else $blocks[]=Rich\paragraph(achbotMessage('broadcast.preference.empty'));
        }
        $kind=$stats?'stats':'restore';$nav=achbotBroadcastNavigationFor($db,$actor);
        $after=($nav['list']['kind']??null)==='preference_'.$kind?(int)($nav['list']['page']??0):0;
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastMarketingList_'.$kind.'_'.$after);
    } elseif (preg_match('/^broadcastMarketingGo_([0-9]+)_([a-f0-9]{24})$/D',$action,$m)) {
        $scope=filter_var($m[1],FILTER_VALIDATE_INT,['options'=>['min_range'=>0,'max_range'=>2147483647]]);
        if ($scope===false) return true;
        $r=achbotMarketingGroupRestore($db,$actor,$primary,$scope,$m[2]);
        $blocks[]=Rich\paragraph($r['status']==='restored'?achbotMessage('broadcast.preference.done',['count'=>number_format($r['count'])]):
            achbotMessage($r['status']==='stale'?'broadcast.preference.stale':'broadcast.preference.unavailable'));
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.routes.refresh_preview'),'broadcastMarketingPreview_'.$scope);
        $nav=achbotBroadcastNavigationFor($db,$actor);
        $after=($nav['list']['kind']??null)==='preference_restore'?(int)($nav['list']['page']??0):0;
        $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastMarketingList_restore_'.$after);
    } else return true;
    achbotBroadcastCleanupEmit($actor,$frame->message_id,Rich\document($blocks),$rows);
    return true;
}
