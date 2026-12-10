<?php
/** AChBot V5: broadcast administration and job lifecycle; legacy caller scope and side effects are intentional. */
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
require_once __DIR__ . '/../../messages/loader.php'; // ACHBOT_TEXT_CATALOG

require_once __DIR__.'/../Admin/Access.php';
require_once __DIR__.'/../Telegram/Presentation.php';
require_once __DIR__.'/../Presentation/Labels.php';
require_once __DIR__.'/../Telegram/Conversation.php';
require_once __DIR__.'/Storage.php';
require_once __DIR__.'/HistoryCleanupRoutes.php';
require_once __DIR__.'/AutomationRoutes.php';
require_once __DIR__.'/PreferenceRoutes.php';
require_once __DIR__.'/ManagementRoutes.php';
require_once __DIR__.'/ComposerRoutes.php';
if (!achbotAdminRequestAllowed(is_string($data??null)?$data:null,is_string($text??null)?$text:null,(string)($userInfo['step']??''))) {achbotAdminDeny();return;}


if (achbotBroadcastWorkingHandle($connection,(int)$from_id,(int)$admin,$userInfo,$update)) return;
if (achbotBroadcastManagementHandle($connection,(int)$from_id,(int)$admin,$userInfo,$update)) return;
if (achbotBroadcastPreferenceHandle($connection,(int)$from_id,(int)$admin,$update)) return;
if (achbotBroadcastCleanupHandle($connection,(int)$from_id,(int)$admin,$userInfo,$update)) return;
if (achbotAutomationHandle($connection,(int)$from_id,(int)$admin,$userInfo,$update)) return;

/** Common action-progress rows and navigation for both report scopes.
 * Keep the unsigned SQL cursor as decimal text; only the route owns scope. */
function achbotBroadcastActionProgressRows(mysqli_result $res,string $txt,int $page,int $maxPage,
    string $pagePrefix,string $back): array {
    $kb=[];
    while ($row=$res->fetch_assoc()) {
        $jid=(int)$row['id'];
        $act=$row['action'];
        $actFa=\AchBot\Presentation\Labels\broadcastAction($act);
        $st=(int)$row['state'];
        $stFa=($st==1?\achbotMessage('broadcast.routes.pm_noop.text.1ebfb10a5f'):($st==2?\achbotMessage('broadcast.routes.pm_noop.text.ba31fd7d85'):($st==3?\achbotMessage('broadcast.routes.pm_noop.text.98a2718667'):\achbotMessage('broadcast.routes.pm_noop.text.1704c602b4'))));
        $offx=(string)$row['offset'];
        $okc=(int)($row['ok_cnt']??0);
        $failc=(int)($row['fail_cnt']??0);
        $title=$row['title']?:\achbotMessage('broadcast.routes.broadcast_start.text.bddb5c40d4');
        $group=achbotBroadcastJobLabel($row);
        $txt.=\achbotMessage('broadcast.routes.pm_noop.txt.2fbdb8a0e8',['jid'=>$jid,'actFa'=>$actFa,'stFa'=>$stFa,'offx'=>$offx,'okc'=>$okc,'failc'=>$failc]);
        if ((int)($row['unknown_markup_cnt']??0)>0) $txt.=achbotMessage('broadcast.cta.skipped_unknown',['count'=>(int)$row['unknown_markup_cnt']])."\n";
        $txt.=\achbotMessage('broadcast.routes.pm_noop.title_group.1f33f97a14',['title'=>$title,'group'=>$group]);
        $txt.=\achbotMessage('broadcast.routes.pm_noop.txt.668fbd01f4');
        if ($st==1 || $st==2) {
            $kb[]=[['text'=>\achbotMessage('broadcast.routes.pm_noop.button.446d9430a8',['jid'=>$jid]),'callback_data'=>"jobCancel_$jid"]];
        }
    }
    $nav=[];
    if ($page>0) $nav[]=['text'=>\achbotMessage('broadcast.routes.broadcast_start.button.4210cf7432'),'callback_data'=>$pagePrefix.($page-1)];
    if ($page<$maxPage) $nav[]=['text'=>\achbotMessage('broadcast.routes.broadcast_start.button.876ba507e6'),'callback_data'=>$pagePrefix.($page+1)];
    if ($nav) $kb[]=$nav;
    $kb[]=[['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>$back]];
    return [$txt,$kb];
}

/** Enter an existing broadcast menu without accumulating transient cards.
 * Back consumes only a broadcast editor, not its saved draft or financial evidence.
 */
function achbotBroadcastEntryMenu(mysqli $db,int $actor,int $primary,array $cached,$update,string|array $body,array $rows,?string $root=null): void {
    $frame=\AchBot\Telegram\Conversation\source($update,$actor,true);
    if (!$frame || !achbotAdminCanFor($db,$actor,$primary,'operations')) return;
    $message=\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id)?$frame->message_id:null;
    $previous=null;
    $inline=\AchBot\Telegram\Conversation\isBroadcastInlineEditor((string)($cached['step']??''));
    $oldOrigin=achbotBroadcastNavigation($cached);
    $origin=match($root) {'marketing'=>['kind'=>'marketing'],'admin'=>null,default=>$oldOrigin};
    if ($inline || ($root!==null && ($origin!==null || $oldOrigin!==null || ($cached['step']??'')==='promoEdit'))) {
        [$next,$temp]=achbotBroadcastNavigationDestination($origin,$update);
        $closed=\AchBot\Telegram\Conversation\transitionEditor($db,$actor,$cached,$next,$temp,
            static fn(mysqli $db)=>achbotBroadcastRequireOperationsLocked($db,$actor,$primary),$update);
        if ($closed===null) return;
        $previous=\AchBot\Telegram\Conversation\broadcastEditorPrompt($closed);
        if ($inline && $previous===null)
            \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('legacy_messages.operation_canceled'),$actor);
    }
    $new=achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
    if ($new!==null && $previous!==null && $previous!==$message && $previous!==$new)
        \AchBot\Telegram\Conversation\retireTransientControls($actor,$previous);
}
// Canonical root and shared management navigation.
if (in_array($data,['message2All','broadcastRootMarketing'],true) &&
    achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')) {
    $broadcastRootKind=$data==='broadcastRootMarketing'?'marketing':'admin';
    $origin=$broadcastRootKind==='marketing'?['kind'=>'marketing']:null;
    [$body,$rows]=achbotBroadcastRootProjection($connection,(int)$from_id,(int)$admin,$origin);
    achbotBroadcastEntryMenu($connection,(int)$from_id,(int)$admin,$userInfo,$update,$body,$rows,$broadcastRootKind);
    return;
}

if($data == 'pmNoop' && isset($update->callback_query)){
    bot('answerCallbackQuery', [
        'callback_query_id' => $update->callback_query->id,
        'text' => ''
    ]);
}

if(preg_match('/^pinManageSelect_(\d+)(?:_p([0-9]+))?$/D', $data, $m) && ($from_id == $admin || $userInfo['isAdmin'] == true)){
    $bid = (int)$m[1]; $detailPage=(int)($m[2]??0);
 
    $stmt = $connection->prepare(" 
        SELECT `id`,`title`,`type`,`target_group`,`audience_snapshot`,`created_at`,`sample_userid`,`sample_message_id`, `text`,`history_summary`
        FROM `send_list` 
        WHERE `id`=? LIMIT 1 
    "); 
    $stmt->bind_param("i",$bid); 
    $stmt->execute(); 
    $r = $stmt->get_result(); 
    $stmt->close(); 
 
    if(!$r || $r->num_rows==0){ 
        sendMessage(\achbotMessage('broadcast.routes.pm_noop.message.dd6f985b6d'), json_encode(['inline_keyboard'=>[
            [['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>"broadcastHistory_0"]]
        ]]), 'HTML');
        return; 
    } 
 
    $info = $r->fetch_assoc(); 
 
    $title = $info['title'] ?: \achbotMessage('broadcast.routes.broadcast_start.text.bddb5c40d4');
    $tp = ($info['type']==='forwardall') ? \achbotMessage('broadcast.routes.broadcast_start.text.0dc38e658c') : \achbotMessage('broadcast.routes.broadcast_start.text.f910f3eee6');
    $g  = achbotBroadcastJobLabel($info);
    $dt = $info['created_at'] ?? ''; 
	 
	$previewText = trim((string)($info['text'] ?? '')); 
	if($previewText === ''){ 
		$previewText = \achbotMessage('broadcast.routes.pm_noop.preview_text.6c87d45576');
	} 
 
    $sampleU = (int)($info['sample_userid'] ?? 0); 
    $sampleM = (int)($info['sample_message_id'] ?? 0); 
 
    $st = $connection->prepare(" 
        SELECT 
          COUNT(*) AS total_cnt, 
          SUM(CASE WHEN pinned=1 THEN 1 ELSE 0 END) AS pinned_cnt, 
          SUM(CASE WHEN deleted=1 THEN 1 ELSE 0 END) AS deleted_cnt,
          SUM(CASE WHEN pinned=0 AND pin_uncertain<>0 THEN 1 ELSE 0 END) AS pin_uncertain_cnt
        FROM `bc_messages` 
        WHERE `broadcast_id`=? 
    "); 
    $st->bind_param("i",$bid); 
    $st->execute(); 
    $sr = $st->get_result()->fetch_assoc(); 
    $st->close(); 
 
    $retained = (int)($sr['total_cnt'] ?? 0);
    $management=achbotBroadcastHistoryManagementState($connection,$bid);
    $total=$management!=='available' && $info['history_summary']!==null?achbotBroadcastReadHistorySummary($info['history_summary'])['counts']['acknowledged']:$retained;
    $pinned = (int)($sr['pinned_cnt'] ?? 0); 
    $deleted = (int)($sr['deleted_cnt'] ?? 0); 
 
    $out = 
        \achbotMessage('broadcast.routes.pm_noop.out.94647cb3a5', ['bid' => $bid]).
        \achbotMessage('broadcast.routes.message2_all.text.b00aae4551', ['title' => $title]).
        \achbotMessage('broadcast.routes.pm_noop.text.b59e6ba611', ['tp' => $tp]).
        \achbotMessage('broadcast.routes.pm_noop.text.daf77714f9', ['g' => $g]).
        \achbotMessage('broadcast.routes.pm_noop.text.24129349bd', ['dt' => $dt]).
        \achbotMessage('broadcast.routes.pm_noop.text.bca58ca580', ['previewText' => $previewText]).
        \achbotMessage('broadcast.routes.pm_noop.text.d1e67bbdc2', ['total' => $total]).
        \achbotMessage('broadcast.routes.pm_noop.text.dfcfc0a515', ['pinned' => $pinned]).
        \achbotMessage('broadcast.routes.pm_noop.text.6a21ff47a8', ['deleted' => $deleted]).
        \achbotMessage('broadcast.routes.pm_noop.text.4926bd2ec3');
 
    $kb = [];
    $cleanupBlocked=$management!=='available';
    // A queued request can already have removed a prefix. Show original
    // send facts separately from remaining management identities.
    if ($retained!==$total || $management==='partial')
        $out.="\n".achbotMessage('broadcast.routes.cleanup_partial_counts',['retained'=>$retained]);
    if ((int)($sr['pin_uncertain_cnt']??0)>0)
        $out.="\n".achbotMessage('broadcast.routes.cleanup_pin_unknown',['count'=>(int)$sr['pin_uncertain_cnt']]);
    if ($management==='queued') $out.="\n".achbotMessage('broadcast.routes.cleanup_management_blocked');
    elseif ($management==='partial') $out.="\n".achbotMessage('broadcast.routes.cleanup_management_partial');

    if(!$cleanupBlocked && !($retained > 0 && $deleted >= $retained)){
        $kb[] = [
            ['text'=>\achbotMessage('broadcast.routes.pm_noop.button.83af8b08ef'), 'callback_data'=>"jobCreate_pin_$bid"],
            ['text'=>\achbotMessage('broadcast.routes.pm_noop.button.e0acd784b7'), 'callback_data'=>"jobCreate_unpin_$bid"]
        ];
        if(!in_array($info['type']??'',['forwardall','copyall'],true)){
            $kb[] = [['text'=>\achbotMessage('broadcast.routes.pm_noop.button.c79e563595'), 'callback_data'=>"editBroadcastAsk_$bid"]];
        }
    } elseif ($management==='partial' && !achbotBroadcastHistoryManagementBlocked($connection,$bid,'unpin')) {
        $kb[]=[['text'=>achbotMessage('broadcast.routes.pm_noop.button.e0acd784b7'),'callback_data'=>"jobCreate_unpin_$bid"]];
    }

    if (!$cleanupBlocked) $kb[] = [['text'=>\achbotMessage('broadcast.routes.pm_noop.button.4c694cc9a7'), 'callback_data'=>"jobCreate_delete_$bid"]];
    $kb[] = [['text'=>\achbotMessage('broadcast.routes.pin_manage_all.button.adbdd32809'), 'callback_data'=>"jobsStatusBid_{$bid}_0"]];
    $kb[] = [['text'=>\achbotMessage('legacy_buttons.back_button'), 'callback_data'=>"broadcastDispatch_$bid"]];

    require_once __DIR__.'/../Subscription/Presentation.php';
    $escaped=htmlspecialchars($out,ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');
    $identity=achbotMessage('broadcast.routes.pm_noop.out.94647cb3a5',['bid'=>$bid]);
    $room=4096-\AchBot\Subscription\Presentation\textLength($identity);
    $parts=\AchBot\Subscription\Presentation\messageParts($escaped,$room);
    $detailPage=min(max(0,$detailPage),count($parts)-1);
    $body=($detailPage>0?$identity:'').$parts[$detailPage];
    $nav=[];
    if ($detailPage>0) $nav[]=['text'=>achbotMessage('broadcast.routes.broadcast_start.button.4210cf7432'),'callback_data'=>'pinManageSelect_'.$bid.'_p'.($detailPage-1)];
    if ($detailPage+1<count($parts)) $nav[]=['text'=>achbotMessage('broadcast.routes.broadcast_start.button.876ba507e6'),'callback_data'=>'pinManageSelect_'.$bid.'_p'.($detailPage+1)];
    if ($nav) array_unshift($kb,$nav);
    $source=\AchBot\Telegram\Conversation\verifiedCallback($update??null,(int)$from_id,(int)($message_id??0))?(int)$message_id:null;
    achbotBroadcastCleanupEmit((int)$from_id,$source,$body,$kb);
    return;
}

if(preg_match('/^jobsStatusBid_(\d+)_(\d+)$/', $data, $m) && ($from_id == $admin || $userInfo['isAdmin'] == true)){ 
 
    $bid  = (int)$m[1]; 
    $page = max(0, (int)$m[2]); 
 
    $limit = 10; 
    $off = $page * $limit; 
 
    $c = $connection->prepare("SELECT COUNT(*) AS cnt FROM `bc_jobs` WHERE `broadcast_id`=?"); 
    $c->bind_param("i",$bid);
    $c->execute(); 
    $totalJobs = (int)$c->get_result()->fetch_assoc()['cnt']; 
    $c->close(); 
 
    $maxPage = ($totalJobs > 0) ? (int)floor(($totalJobs - 1) / $limit) : 0; 
 
    $stmt = $connection->prepare(" 
		SELECT j.`id`, j.`broadcast_id`, j.`action`, j.`offset`, j.`ok_cnt`, j.`fail_cnt`, j.`unknown_markup_cnt`, j.`state`, j.`created_at`,
               s.`title`, s.`target_group`, s.`audience_snapshot`
        FROM `bc_jobs` j 
        LEFT JOIN `send_list` s ON s.`id` = j.`broadcast_id` 
        WHERE j.`broadcast_id`=? 
        ORDER BY j.`id` DESC 
        LIMIT ? OFFSET ? 
    "); 
    $stmt->bind_param("iii",$bid,$limit,$off); 
    $stmt->execute(); 
    $res = $stmt->get_result(); 
    $stmt->close(); 
 
    if(!$res || $res->num_rows == 0){ 
        sendMessage(\achbotMessage('broadcast.routes.pm_noop.message.e3e2d204c0'), json_encode([
            'inline_keyboard'=>[ 
                [['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>"pinManageSelect_$bid"]],
            ] 
        ]), 'HTML');
        return; 
    } 
 
    $txt = \achbotMessage('broadcast.routes.pm_noop.txt.b846cf96a2', ['bid' => $bid]).($page+1).\achbotMessage('broadcast.routes.pin_manage_all.text.a624a1e41f').($maxPage+1)."\n\n";
    [$txt,$kb]=achbotBroadcastActionProgressRows($res,$txt,$page,$maxPage,"jobsStatusBid_{$bid}_","pinManageSelect_$bid");

    sendMessage(htmlspecialchars(trim($txt),ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8'), json_encode(['inline_keyboard'=>$kb]), 'HTML');
}

if(preg_match('/^editBroadcast(?:Ask|Policy)_(\d+)(?:_(keep|buy|none))?$/D', $data, $m) && ($from_id == $admin || $userInfo['isAdmin'] == true)){
    $bid = (int)$m[1];

    $st = $connection->prepare("SELECT `type`,`title` FROM `send_list` WHERE `id`=? AND `state`=3 LIMIT 1");
    $st->bind_param("i",$bid);
    $st->execute();
    $rr = $st->get_result();
    $st->close();

    if(!$rr || $rr->num_rows==0){
        editText($message_id, \achbotMessage('broadcast.routes.pm_noop.message.4a15268e86'), getMainKeys());
        return;
    }

    $row = $rr->fetch_assoc();
    if (achbotBroadcastHistoryManagementBlocked($connection,$bid)) {
        alert(achbotMessage('broadcast.routes.cleanup_management_blocked'),true);return;
    }
    if(in_array($row['type']??'',['forwardall','copyall'],true)){
        editText($message_id, \achbotMessage('broadcast.routes.pm_noop.message.48a8e21213'), json_encode([
            'inline_keyboard'=>[
                [['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>"pinManageSelect_$bid"]],
            ]
        ]));
        return;
    }

    if (!\AchBot\Telegram\Conversation\verifiedCallback($update,(int)$from_id,(int)$message_id)) return;
    $policy=$m[2]??null;
    if ($policy===null) {
        $counts=achbotProviderRow($connection,'SELECT COUNT(*) AS total,COALESCE(SUM(reply_markup IS NULL),0) AS unknown FROM bc_messages WHERE broadcast_id=? AND deleted=0','i',[$bid]);
        if ((int)$counts['unknown']>0) {
            achbotBroadcastCleanupEmit((int)$from_id,(int)$message_id,
                achbotMessageHtml('broadcast.cta.historical_choice',['known'=>(int)$counts['total']-(int)$counts['unknown'],'unknown'=>(int)$counts['unknown']]),[
                achbotBroadcastCleanupButton(achbotMessage('broadcast.cta.keep_known'),'editBroadcastPolicy_'.$bid.'_keep'),
                achbotBroadcastCleanupButton(achbotMessage('broadcast.cta.replace_buy'),'editBroadcastPolicy_'.$bid.'_buy'),
                achbotBroadcastCleanupButton(achbotMessage('broadcast.cta.replace_none'),'editBroadcastPolicy_'.$bid.'_none'),
                achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'pinManageSelect_'.$bid)]);
            return;
        }
    }
    $step='bc_edit_'.$bid.(in_array($policy,['buy','none'],true)?'_'.$policy:'');
    if (!achbotBroadcastOpenEditor($connection,(int)$from_id,(int)$admin,$userInfo,$step,$update)) return;
    sendMessage(\achbotMessage('broadcast.routes.pm_noop.message.656de1721c'), $cancelKey, null);
    return;
}

// Create Manage Job (pin/unpin/delete)
if(preg_match('/^jobCreate_(pin|unpin|delete)_(\d+)$/', $data, $m) && ($from_id == $admin || $userInfo['isAdmin'] == true)){ 
 
    $action = $m[1]; 
    $bid = (int)$m[2]; 
 
    $result=achbotBroadcastQueueAction($connection,(int)$from_id,(int)$admin,$bid,$action,
        update:$update??null);
    $status=$result['status']??null;
    $jobId=(int)($result['job']??0);
    if ($status==='missing') {
        editText($message_id, \achbotMessage('broadcast.routes.pm_noop.message.d433f90c40'), json_encode([
            'inline_keyboard'=>[
                [['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>"broadcastHistory_0"]],
            ]
        ]));
        return;
    }
    if ($status==='history_compacted') {alert(achbotMessage('broadcast.routes.cleanup_management_blocked'),true);return;}
    if ($status==='deleted') {
        editText($message_id, \achbotMessage('broadcast.routes.pm_noop.message.eeefb6dde3'), json_encode([
            'inline_keyboard'=>[
                [['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>"pinManageSelect_$bid"]],
            ]
        ]));
        return;
    }
    if ($status==='active') {
        editText($message_id, \achbotMessage('broadcast.routes.pm_noop.message.30bfbbe059'), json_encode([
            'inline_keyboard'=>[
                [['text'=>\achbotMessage('broadcast.routes.pin_manage_all.button.adbdd32809'),'callback_data'=>"jobsStatusBid_{$bid}_0"]],
                [['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>"pinManageSelect_$bid"]],
            ]
        ]));
        return;
    }
    if ($status!=='created' || $jobId<=0) {
        editText($message_id, \achbotMessage('broadcast.routes.pm_noop.message.55c6d689fd'), json_encode([
            'inline_keyboard'=>[
                [['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>"pinManageSelect_$bid"]],
            ]
        ]));
        return;
    }

    $actFa=\AchBot\Presentation\Labels\broadcastAction($action);
 
    editText($message_id, \achbotMessage('broadcast.routes.pm_noop.message.97dfcd54fa', ['jobId' => $jobId, 'actFa' => $actFa, 'bid' => $bid]), json_encode([
        'inline_keyboard'=>[ 
            [['text'=>\achbotMessage('broadcast.routes.pin_manage_all.button.adbdd32809'),'callback_data'=>"jobsStatusBid_{$bid}_0"]],
            [['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>"pinManageSelect_$bid"]],
        ] 
    ])); 
}

if(isset($update->message) && !isset($update->callback_query) && preg_match('/^bc_edit_(\d+)(?:_(buy|none))?$/D', $userInfo['step'], $m)
   && ($from_id == $admin || $userInfo['isAdmin'] == true)){

    $bid = (int)$m[1];
    $input = (string)($text ?? $caption ?? '');

    if($input === \achbotMessage('legacy_buttons.cancel')){
        if (!setUser()) return;
        sendMessage(\achbotMessage('broadcast.routes.pm_noop.message.3d8a2c45c2'), $removeKeyboard, null);
        return;
    }

    if(trim($input) === ''){
        if (\AchBot\Telegram\Conversation\transitionEditor($connection,(int)$from_id,$userInfo,
            $userInfo['step'],$userInfo['temp']??null,update:$update)===null) return;
        sendMessage(\achbotMessage('broadcast.routes.pm_noop.message.272345cd68'), $cancelKey, null);
        return;
    }

    // Render before admission, then atomically claim the editor and job.
    $entities = isset($text) ? ($update->message->entities??[]) : ($update->message->caption_entities??[]);
    $html = \AchBot\Telegram\Presentation\incomingHtml($input,(array)$entities);
    $result=achbotBroadcastQueueAction($connection,(int)$from_id,(int)$admin,$bid,'edit',
        $userInfo,$update,$input,$html);
    $status=$result['status']??null;
    $jid=(int)($result['job']??0);
    if ($status==='missing') {
        sendMessage(\achbotMessage('broadcast.routes.pm_noop.message.cc3858d5b2'), $removeKeyboard, null);
        return;
    }
    if ($status==='history_compacted') {sendMessage(achbotMessage('broadcast.routes.cleanup_management_blocked'),$removeKeyboard,null);return;}
    if ($status==='forwarded') {
        sendMessage(\achbotMessage('broadcast.routes.pm_noop.message.48a8e21213'), $removeKeyboard, null);
        return;
    }
    if ($status==='active') {
        sendMessage(\achbotMessage('broadcast.routes.pm_noop.message.ddd2c4a6c0'), $removeKeyboard, null);
        return;
    }
    if ($status==='too_long') {
        sendMessage(\achbotMessage('broadcast.routes.pm_noop.message.72fe3f7c5d'), $cancelKey, null);
        return;
    }
    if ($status!=='created' || $jid<=0) {
        sendMessage(\achbotMessage('broadcast.routes.pm_noop.message.42f2d7e7a7'), null, null);
        return;
    }

    sendMessage(\achbotMessage('broadcast.routes.pm_noop.message.b1578cca6d'), $removeKeyboard, null);

    sendMessage(
        \achbotMessage('broadcast.routes.pm_noop.message.e85dadc103', ['jid' => $jid]),
        json_encode([
            'inline_keyboard'=>[
                [['text'=>\achbotMessage('broadcast.routes.pin_manage_all.button.adbdd32809'),'callback_data'=>"jobsStatusBid_{$bid}_0"]],
                [['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>"pinManageSelect_$bid"]],
            ]
        ]),
        null
    );

    return;
}

if(preg_match('/^jobsStatus_(\d+)$/', $data, $m) && ($from_id == $admin || $userInfo['isAdmin'] == true)){

    $origin=achbotBroadcastNavigationFor($connection,(int)$from_id);
    $historyBack="broadcastHistory_".(($origin['list']['kind']??null)==='history'?(int)($origin['list']['page']??0):0);
    $page = max(0, (int)$m[1]);
    $limit = 10;
    $off = $page * $limit;

    // شمارش کل job ها
    $c = $connection->prepare("SELECT COUNT(*) AS cnt FROM `bc_jobs`");
    $c->execute();
    $totalJobs = (int)$c->get_result()->fetch_assoc()['cnt'];
    $c->close();

    $maxPage = ($totalJobs > 0) ? (int)floor(($totalJobs - 1) / $limit) : 0;

    $stmt = $connection->prepare("
		SELECT j.`id`, j.`broadcast_id`, j.`action`, j.`offset`, j.`ok_cnt`, j.`fail_cnt`, j.`unknown_markup_cnt`, j.`state`, j.`created_at`,
               s.`title`, s.`target_group`, s.`audience_snapshot`
        FROM `bc_jobs` j
        LEFT JOIN `send_list` s ON s.`id` = j.`broadcast_id`
        ORDER BY j.`id` DESC
        LIMIT ? OFFSET ?
    ");
    $stmt->bind_param("ii",$limit,$off);
    $stmt->execute();
    $res = $stmt->get_result();
    $stmt->close();

    if(!$res || $res->num_rows == 0){
        sendMessage(\achbotMessage('broadcast.routes.pm_noop.message.9bdefaee4b'), json_encode([
            'inline_keyboard'=>[
                [['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>$historyBack]],
            ]
        ]), 'HTML');
        return;
    }

    $txt = \achbotMessage('broadcast.routes.pm_noop.txt.c79ae91fbd').($page+1).\achbotMessage('broadcast.routes.pin_manage_all.text.a624a1e41f').($maxPage+1)."\n\n";
    [$txt,$kb]=achbotBroadcastActionProgressRows($res,$txt,$page,$maxPage,"jobsStatus_",$historyBack);

    sendMessage(htmlspecialchars(trim($txt),ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8'), json_encode(['inline_keyboard'=>$kb]), 'HTML');
}

if(preg_match('/^jobCancel_(\d+)$/', $data, $m) && ($from_id == $admin || $userInfo['isAdmin'] == true)){

    $jid = (int)$m[1];

    $stmt = $connection->prepare("
        UPDATE `bc_jobs`
        SET `state`=4, `updated_at`=NOW()
        WHERE `id`=? AND `state` IN (1,2)
    ");
    $stmt->bind_param("i",$jid);
    $stmt->execute();
    $aff = $stmt->affected_rows;
    $stmt->close();

    if($aff > 0){
        editText($message_id, \achbotMessage('broadcast.routes.pm_noop.message.85bd844d25', ['jid' => $jid]), json_encode([
            'inline_keyboard'=>[
                [['text'=>\achbotMessage('broadcast.routes.pin_manage_all.button.adbdd32809'),'callback_data'=>"jobsStatus_0"]],
                [['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>"broadcastHistory_0"]],
            ]
        ]));
    } else {
        editText($message_id, \achbotMessage('broadcast.routes.pm_noop.message.ad14040149'), json_encode([
            'inline_keyboard'=>[
                [['text'=>\achbotMessage('broadcast.routes.pin_manage_all.button.adbdd32809'),'callback_data'=>"jobsStatus_0"]],
                [['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>"broadcastHistory_0"]],
            ]
        ]));
    }
}
// END pin Manage
