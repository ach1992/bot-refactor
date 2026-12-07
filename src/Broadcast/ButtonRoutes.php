<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Buttons.php';

/** Single editor for immediate sends and staged future definitions. Each
 * authored action starts on a full-width row; no guessed label/count cap.
 * Pagination bounds the admin screen, not the authored keyboard. */
function achbotBroadcastButtonKinds(): array {
    return ['buy'=>achbotMessage('legacy_buttons.buy_subscriptions'),
        'subs'=>achbotMessage('legacy_buttons.my_subscriptions'),
        'wallet'=>achbotMessage('legacy_buttons.sharj'),
        'referral'=>achbotMessage('legacy_buttons.invite_friends'),
        'url'=>achbotMessage('broadcast.cta.url')];
}
function achbotBroadcastButtonFlat(array $job): array {
    $flat=[];
    foreach (achbotBroadcastButtonRows($job) as $row) foreach ($row as $button) $flat[]=$button;
    return $flat;
}
function achbotBroadcastButtonView(mysqli $db,int $actor,?int $message,int $id,int $page=0): void {
    $job=achbotBroadcastReadDraft($db,$id);
    if (!$job || in_array($job['type'],['draft','forwardall'],true)) throw new DomainException('broadcast_buttons_unavailable');
    $rev=achbotBroadcastDraftRevision($job);$p=$id.'_'.$rev.'_';$buttons=achbotBroadcastButtonFlat($job);
    $body=achbotMessageHtml('broadcast.cta.summary',['summary'=>achbotBroadcastButtonSummary($job)]);
    if (achbotAdWindows($job)!==null && !achbotBroadcastHasPurchaseButton($job)) $body.="\n".achbotMessage('broadcast.cta.tracking_without_buy');
    $rows=[];
    $perPage=6;$page=min(max(0,$page),max(0,intdiv(count($buttons)-1,$perPage)));
    // The label is authored content; only the list preview is shortened.
    // Identical visible labels need a position to select the right action.
    $labels=array_map(static fn(array $b):string=>mb_strimwidth($b['text'],0,70,'…','UTF-8'),$buttons);
    $frequency=array_count_values($labels);
    foreach (array_slice($buttons,$page*$perPage,$perPage,true) as $i=>$b) {
        $label=$labels[$i];
        $body.="\n\n".(count($buttons)>1?achbotMessageHtml('broadcast.cta.position',['n'=>$i+1])."\n":'').
            achbotMessageHtml('broadcast.cta.item',['label'=>$label,'kind'=>achbotBroadcastButtonKinds()[$b['kind']]]);
        $edit=$frequency[$label]>1?achbotMessage('broadcast.cta.edit_duplicate',['label'=>$label,'n'=>$i+1]):
            achbotMessage('broadcast.cta.edit_label',['label'=>$label]);
        $rows[]=achbotBroadcastCleanupButton($edit,'broadcastCtaItem_'.$p.$i);
    }
    $nav=[];
    if ($page>0) $nav[]=['text'=>achbotMessage('purchase.catalogue.previous_page'),'callback_data'=>'broadcastCta_'.$p.($page-1)];
    if (($page+1)*$perPage<count($buttons)) $nav[]=['text'=>achbotMessage('purchase.catalogue.next_page'),'callback_data'=>'broadcastCta_'.$p.($page+1)];
    if ($nav) $rows[]=$nav;
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.cta.add'),'broadcastCtaChoose_'.$p.count($buttons));
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.cta.default'),'broadcastCtaMode_'.$p.'default');
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.cta.remove_all'),'broadcastCtaMode_'.$p.'none');
    $origin=achbotBroadcastNavigationFor($db,$actor);
    $back=($origin['cta_review']??null)===$id?'broadcastCtaReturn_'.$p.'0':'broadcastAutoDraft_'.$id;
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$back);
    achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
}
function achbotBroadcastButtonChoose(int $actor,?int $message,int $id,string $rev,int $index): void {
    $rows=[];
    foreach (achbotBroadcastButtonKinds() as $kind=>$label)
        $rows[]=achbotBroadcastCleanupButton($label,'broadcastCtaInput_'.$id.'_'.$rev.'_'.$index.'_'.$kind);
    $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastCta_'.$id.'_'.$rev.'_'.intdiv($index,6));
    achbotBroadcastCleanupEmit($actor,$message,achbotMessage('broadcast.cta.choose'),$rows);
}
function achbotBroadcastButtonHandle(mysqli $db,int $actor,int $primary,array $cached,$update): bool {
    $action=$update->callback_query->data??null;$text=$update->message->text??null;
    $cb=is_string($action) && str_starts_with($action,'broadcastCta');
    $inputPattern='/\\AbroadcastCtaInput_([1-9][0-9]*)_([a-f0-9]{16})_([0-9]+)_(buy|subs|wallet|referral|url|label|link)\\z/D';
    $input=!$cb && !isset($update->callback_query) && is_string($text) &&
        preg_match($inputPattern,(string)($cached['step']??''),$m);
    if (!$cb&&!$input) return false;
    if ($input && $text===achbotMessage('legacy_buttons.cancel')) return false;
    $frame=\AchBot\Telegram\Conversation\source($update,$actor,$cb);
    if (!$frame || ($cb&&!\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id)) ||
        !achbotAdminCanFor($db,$actor,$primary,'operations')) return true;
    if (!$cb && !\AchBot\Telegram\Conversation\editorAcceptsUpdate($cached,$actor,$update)) return true;
    $message=$cb?$frame->message_id:\AchBot\Telegram\Conversation\broadcastEditorPrompt($cached);$id=null;$back='broadcastAutoDrafts_0';
    try {
        if ($input) {
            $id=(int)$m[1];$rev=$m[2];$index=(int)$m[3];$kind=$m[4];
        } elseif (preg_match('/\\AbroadcastCta(Open|Return|Input|Item|Choose|Move|Mode|Remove)?_([1-9][0-9]*)_([a-f0-9]{16})_([A-Za-z0-9_]+)\\z/D',$action,$parts)) {
            $id=(int)$parts[2];$rev=$parts[3];$operation=$parts[1];$value=$parts[4];
        } else throw new DomainException('broadcast_buttons_invalid');
        $back='broadcastAutoDraft_'.$id;
        $job=achbotBroadcastReadDraft($db,$id);
        if (!$job || in_array($job['type'],['draft','forwardall'],true) || !hash_equals(achbotBroadcastDraftRevision($job),$rev))
            throw new DomainException('broadcast_draft_stale');
        $back='broadcastCta_'.$id.'_'.$rev.'_0';
        $layout=achbotBroadcastButtonRows($job);$buttons=[];$positions=[];
        foreach ($layout as $row=>$cells) foreach ($cells as $col=>$b) {
            $positions[]=[$row,$col];$buttons[]=$b;
        }
        $save=static function(?array $layout) use($db,$actor,$primary,$cached,$update,$id,$rev):void {
            achbotBroadcastButtonDefinition($layout===null?null:achbotBroadcastSnapshotJson($layout));
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static fn(mysqli $db)=>
                achbotBroadcastSaveButtonsLocked($db,$actor,$primary,$id,$rev,$layout));
        };
        if ($input) {
            $back='broadcastCta_'.$id.'_'.$rev.'_'.intdiv($index,6);
            if (\AchBot\Telegram\Conversation\editorOpeningGeneration($cached)===null || $index>count($buttons))
                throw new DomainException('broadcast_draft_stale');
            $lines=explode("\n",str_replace("\r\n","\n",$text),2);
            if (in_array($kind,['label','link'],true)) {
                if (!isset($buttons[$index]) || ($kind==='link' && $buttons[$index]['kind']!=='url'))
                    throw new DomainException('broadcast_draft_stale');
                if (isset($lines[1])) throw new DomainException($kind==='link'?'broadcast_button_url':'broadcast_buttons_invalid');
                $button=$buttons[$index];$button[$kind==='label'?'text':'url']=trim($lines[0]);
            } else {
                $label=trim($lines[0]);$button=['kind'=>$kind,'text'=>$label];
                if ($kind==='url') $button['url']=trim($lines[1]??'');
                elseif (isset($lines[1])) throw new DomainException('broadcast_buttons_invalid');
            }
            if ($index===count($buttons)) $layout[]=[$button];
            else {[$row,$col]=$positions[$index];$layout[$row][$col]=$button;}
            $save($layout);achbotBroadcastButtonView($db,$actor,$message,$id,intdiv($index,6));
        } elseif ($operation==='Open' && in_array($value,['draft','review'],true)) {
            $origin=achbotBroadcastNavigation($cached)??['kind'=>'admin'];
            unset($origin['cta_review']);
            if ($value==='review') $origin['cta_review']=$id;
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db):void{},$origin);
            achbotBroadcastButtonView($db,$actor,$message,$id);
        } elseif ($operation==='Return' && $value==='0') {
            $origin=achbotBroadcastNavigation($cached);
            if (($origin['cta_review']??null)!==$id) throw new DomainException('broadcast_draft_stale');
            unset($origin['cta_review']);
            achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db):void{},$origin);
            achbotBroadcastReviewView($db,$actor,$message,$id);
        } elseif ($operation==='') {
            if (preg_match($inputPattern,(string)($cached['step']??'')))
                achbotAutomationTransition($db,$actor,$primary,$cached,$update,static function(mysqli $db):void{});
            achbotBroadcastButtonView($db,$actor,$message,$id,(int)$value);
        } elseif ($operation==='Mode' && in_array($value,['default','none'],true)) {
            $save($value==='default'?null:[]);achbotBroadcastButtonView($db,$actor,$message,$id);
        } elseif ($operation==='Choose' && ctype_digit($value) && (int)$value<=count($buttons)) {
            achbotBroadcastButtonChoose($actor,$message,$id,$rev,(int)$value);
        } elseif ($operation==='Input' && preg_match($inputPattern,$action,$p) && (int)$p[3]<=count($buttons)) {
            $index=(int)$p[3];$kind=$p[4];$existing=$buttons[$index]??null;
            $back='broadcastCta_'.$id.'_'.$rev.'_'.intdiv($index,6);
            if (in_array($kind,['label','link'],true) &&
                (!$existing || ($kind==='link' && $existing['kind']!=='url'))) throw new DomainException('broadcast_draft_stale');
            $prompt=achbotMessage(match($kind){'url'=>'broadcast.cta.url_prompt','link'=>'broadcast.cta.link_prompt',default=>'broadcast.cta.label_prompt'});
            if ($existing!==null && in_array($kind,['label','link'],true))
                $prompt.="\n".achbotMessageHtml('payment.promotions.current_value',[
                    'value'=>mb_strimwidth($existing[$kind==='label'?'text':'url'],0,700,'…','UTF-8')]);
            if (!achbotBroadcastOpenInlinePrompt($db,$actor,$primary,$cached,$update,$action,$message,$prompt,[
                    achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$back)]))
                throw new DomainException('broadcast_draft_stale');
        } elseif ($operation==='Item' && ctype_digit($value) && isset($buttons[(int)$value])) {
            $i=(int)$value;$b=$buttons[$i];$p=$id.'_'.$rev.'_';$rows=[];
            $body=achbotMessageHtml('broadcast.cta.position',['n'=>$i+1])."\n".achbotMessageHtml('broadcast.cta.item',['label'=>mb_strimwidth($b['text'],0,700,'…','UTF-8'),'kind'=>achbotBroadcastButtonKinds()[$b['kind']]]);
            if ($b['kind']==='url') $body.="\n".htmlspecialchars(mb_strimwidth($b['url'],0,700,'…','UTF-8'),ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');
            $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.cta.edit_text'),'broadcastCtaInput_'.$p.$i.'_label');
            if ($b['kind']==='url') $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.cta.edit_link'),'broadcastCtaInput_'.$p.$i.'_link');
            $rows[]=achbotBroadcastCleanupButton(achbotMessage('broadcast.cta.edit_action'),'broadcastCtaChoose_'.$p.$i);
            $move=[];
            if ($i>0) $move[]=['text'=>achbotMessage('broadcast.cta.up'),'callback_data'=>'broadcastCtaMove_'.$p.$i.'_up'];
            if ($i+1<count($buttons)) $move[]=['text'=>achbotMessage('broadcast.cta.down'),'callback_data'=>'broadcastCtaMove_'.$p.$i.'_down'];
            if ($move) $rows[]=$move;
            $rows[]=achbotBroadcastCleanupButton(achbotMessage('labels.delete'),'broadcastCtaRemove_'.$p.$i);
            $rows[]=achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),'broadcastCta_'.$p.intdiv($i,6));
            achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
        } elseif ($operation==='Move' && preg_match('/\\A([0-9]+)_(up|down)\\z/D',$value,$p)) {
            $i=(int)$p[1];$other=$i+($p[2]==='up'?-1:1);
            if (!isset($buttons[$i],$buttons[$other])) throw new DomainException('broadcast_draft_stale');
            [$r1,$c1]=$positions[$i];[$r2,$c2]=$positions[$other];
            [$layout[$r1][$c1],$layout[$r2][$c2]]=[$layout[$r2][$c2],$layout[$r1][$c1]];
            $save($layout);achbotBroadcastButtonView($db,$actor,$message,$id,intdiv($other,6));
        } elseif ($operation==='Remove' && ctype_digit($value) && isset($buttons[(int)$value])) {
            [$row,$col]=$positions[(int)$value];
            array_splice($layout[$row],$col,1);
            if (!$layout[$row]) array_splice($layout,$row,1);
            $save($layout);achbotBroadcastButtonView($db,$actor,$message,$id,intdiv((int)$value,6));
        } else throw new DomainException('broadcast_buttons_invalid');
    } catch (Throwable $e) {
        if (!$e instanceof DomainException && !$e instanceof JsonException)
            error_log('achbot_broadcast_buttons_unconfirmed actor='.$actor.' class='.get_class($e));
        achbotBroadcastCleanupEmit($actor,$message,achbotMessage(match($e->getMessage()){
            'broadcast_button_url'=>($kind??null)==='link'?'broadcast.cta.invalid_link':'broadcast.cta.invalid_url',
            'broadcast_buttons_invalid'=>'broadcast.cta.invalid_label',
            default=>'broadcast.auto.invalid_or_stale'
        }),[achbotBroadcastCleanupButton(achbotMessage('legacy_buttons.back_button'),$back)]);
    }
    return true;
}
