<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../../messages/loader.php';
require_once __DIR__.'/../Purchase/PlanDestination.php';

/** Each supported action declares its authoring parameters and rendering.
 * A new action must explicitly implement its destination, never accept a
 * caller-supplied callback. Purchase attribution is shared by buy actions. */
function achbotBroadcastButtonRegistry(): array {
    return [
        'buy'=>['label'=>'legacy_buttons.buy_subscriptions','fields'=>[],'purchase'=>true],
        'subs'=>['label'=>'legacy_buttons.my_subscriptions','fields'=>[]],
        'wallet'=>['label'=>'legacy_buttons.sharj','fields'=>[]],
        'referral'=>['label'=>'legacy_buttons.invite_friends','fields'=>[]],
        'url'=>['label'=>'broadcast.cta.url','fields'=>['url']],
        'plan'=>['label'=>'broadcast.cta.plan','fields'=>['plan','category'],'purchase'=>true]
    ];
}


/** null inherits the original purchase CTA; [] explicitly means no CTA.
 * Ordered rows belong to the immutable dispatch/template revision. Never
 * add a second implicit purchase button to a custom layout. */
function achbotBroadcastButtonDefinition(?string $json): ?array {
    if ($json===null) return null;
    $shape=json_decode($json,false,32,JSON_THROW_ON_ERROR);
    if (!is_array($shape)) throw new DomainException('broadcast_buttons_invalid');
    foreach ($shape as $row) if (!is_array($row)) throw new DomainException('broadcast_buttons_invalid');
    $rows=json_decode($json,true,32,JSON_THROW_ON_ERROR);
    if (!is_array($rows) || !array_is_list($rows)) throw new DomainException('broadcast_buttons_invalid');
    foreach ($rows as $row) {
        if (!is_array($row) || !array_is_list($row) || !$row) throw new DomainException('broadcast_buttons_invalid');
        foreach ($row as $button) {
            if (!is_array($button) || !is_string($button['text']??null) ||
                trim($button['text'])==='' || !mb_check_encoding($button['text'],'UTF-8') ||
                !is_string($button['kind']??null) || !isset(achbotBroadcastButtonRegistry()[$button['kind']]))
                throw new DomainException('broadcast_buttons_invalid');
            if ($button['kind']==='url' && !achbotBroadcastButtonUrl($button['url']??null))
                throw new DomainException('broadcast_button_url');
            if ($button['kind']==='plan' && (!is_int($button['plan']??null) || !is_int($button['category']??null) ||
                achbotPlanDestinationId($button['plan'])===null || achbotPlanDestinationId($button['category'])===null))
                throw new DomainException('broadcast_button_plan');

        }
    }
    return $rows;
}
function achbotBroadcastButtonUrl($url): bool {
    if (!is_string($url) || preg_match('/[\\x00-\\x20\\x7f]/',$url)) return false;
    $parts=parse_url($url);
    return $parts!==false && !empty($parts['host']) && !isset($parts['user']) && !isset($parts['pass']) &&
        (in_array(strtolower($parts['scheme']??''),['http','https'],true) && filter_var($url,FILTER_VALIDATE_URL)!==false ||
         strtolower($parts['scheme']??'')==='tg');
}
function achbotBroadcastButtonRows(array $job): array {
    if ($job['type']==='forwardall') return [];
    return achbotBroadcastButtonDefinition($job['button_definition']??null) ??
        [[['kind'=>'buy','text'=>achbotMessage(($job['tracking_seconds']??null)===null?
            'legacy_buttons.start_bot':'customer_marketing.ad_cta')]]];
}
/** Describe the actual recipient keyboard, including inherited and empty modes. */
function achbotBroadcastButtonSummary(array $job): string {
    $count=array_sum(array_map('count',achbotBroadcastButtonRows($job)));
    if ($count===0) return achbotMessage('broadcast.cta.none');
    if (($job['button_definition']??null)===null) return achbotMessage('broadcast.cta.count_default');
    return achbotMessage('broadcast.cta.count_custom',['count'=>number_format($count)]);
}
function achbotBroadcastHasPurchaseButton(array $job): bool {
    foreach (achbotBroadcastButtonRows($job) as $row)
        foreach ($row as $b) if (achbotBroadcastButtonRegistry()[$b['kind']]['purchase']??false) return true;
    return false;
}
/** Preview uses the same real layout/actions, without minting an attribution
 * token for the operator. Multiple explicitly authored buy buttons share
 * the recipient's one attribution identity. */
function achbotBroadcastButtonMarkup(array $job,string $username,?string $token=null): string {
    $base='https://t.me/'.ltrim($username,'@').'?start=';
    $rows=[];
    foreach (achbotBroadcastButtonRows($job) as $row) {
        $buttons=[];
        foreach ($row as $b) {
            $buttons[]=['text'=>$b['text']]+match($b['kind']) {
                'buy'=>['url'=>$base.($token===null?'buy':'buy_ad_'.$token)],
                'plan'=>['url'=>$base.achbotPlanDestinationPayload($b['plan'],$b['category'],$token)],
                'subs'=>['url'=>$base.'mysubs'],
                'wallet'=>['callback_data'=>'increaseMyWallet'],
                'referral'=>['callback_data'=>'inviteFriendsEvidence'],
                'url'=>['url'=>$b['url']],
            };
        }
        $rows[]=$buttons;
    }
    return json_encode(['inline_keyboard'=>$rows],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES);
}
/** Record the actual response keyboard, not a guessed reconstruction of
 * sent markup (Telegram presentation decoration may have changed it).
 * Absent evidence on a nonempty request is unknown; empty is explicit. */
function achbotBroadcastAcknowledgedMarkup($res,string $sent): ?string {
    $markup=$res->result->reply_markup??null;
    if ($markup===null) return json_decode($sent,true,32,JSON_THROW_ON_ERROR)['inline_keyboard']===[]?$sent:null;
    $saved=json_encode($markup,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES);
    return achbotBroadcastKnownMarkup($saved);
}
function achbotBroadcastKnownMarkup(?string $saved): ?string {
    if ($saved===null) return null;
    try {
        $m=json_decode($saved,false,32,JSON_THROW_ON_ERROR);
        if (!is_object($m) || !is_array($m->inline_keyboard??null)) return null;
        foreach ($m->inline_keyboard as $row) {
            if (!is_array($row) || !$row) return null;
            foreach ($row as $b) if (!is_object($b) || !is_string($b->text??null)) return null;
        }
        return $saved;
    } catch (Throwable $e) {return null;}
}

/** Shared write boundary for both immediate and future-template drafts. */
function achbotBroadcastSaveButtonsLocked(mysqli $db,int $actor,int $primary,int $id,string $revision,?array $rows): void {
    $job=achbotBroadcastExpectedDraftLocked($db,$actor,$primary,$id,$revision);
    if (in_array($job['type'],['draft','forwardall'],true)) throw new DomainException('broadcast_buttons_unavailable');
    $json=$rows===null?null:achbotBroadcastSnapshotJson($rows);
    achbotBroadcastButtonDefinition($json);
    achbotBroadcastQuery($db,'UPDATE send_list SET button_definition=?,draft_revision=? WHERE id=? AND state=0',
        [$json,bin2hex(random_bytes(16)),$id]);
    if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_buttons_write');
}
