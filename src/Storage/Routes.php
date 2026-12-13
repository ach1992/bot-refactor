<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Maintenance.php';
require_once __DIR__.'/../Telegram/Conversation.php';
require_once __DIR__.'/../Broadcast/HistoryCleanupRoutes.php';
require_once __DIR__.'/../Presentation/AdminRich.php';
use AchBot\Presentation\AdminRich as Rich;

function achbotStorageFields(): array {
    return ['a'=>['abandoned_checkout',achbotMessage('storage.category_abandoned')],'d'=>['advertising',achbotMessage('storage.category_advertising')],
        's'=>['service',achbotMessage('storage.category_service')],'v'=>['delivery',achbotMessage('storage.category_delivery')]];
}
function achbotStorageCategoryLabel(string $category): string {
    foreach (achbotStorageFields() as [$key,$label]) if ($key===$category) return $label;
    return $category==='broadcast_history'?achbotMessage('storage.history_auto_title'):$category;
}
function achbotStorageHistoryModeLabel(string $mode): string {
    return match($mode) {
        'off'=>achbotMessage('storage.history_mode_off'),
        'smart'=>achbotMessage('storage.history_mode_smart'),
        'deep'=>achbotMessage('storage.history_mode_deep')
    };
}
function achbotStorageButton(string $text,string $callback): array {
    return [['text'=>$text,'callback_data'=>$callback]];
}
function achbotStorageEmit(int $actor,?int $message,string|array $body,array $rows): void {
    achbotBroadcastCleanupEmit($actor,$message,$body,$rows);
}
function achbotStorageBack(string $callback='st|home'): array {
    return achbotStorageButton(achbotMessage('legacy_buttons.back_button'),$callback);
}
function achbotStorageDate(?string $value): string {
    if (!$value) return '-';
    return (new DateTimeImmutable($value,new DateTimeZone('UTC')))->setTimezone(new DateTimeZone('Asia/Tehran'))->format('Y-m-d H:i');
}
function achbotStorageBytes(int|float $bytes): string {
    return $bytes<1048576?number_format($bytes).' B':number_format($bytes/1048576,2).' MiB';
}
function achbotStorageState(string $state): string {
    return match($state) {
        'previewing'=>achbotMessage('storage.state_previewing'),'ready'=>achbotMessage('storage.state_ready'),
        'queued'=>achbotMessage('storage.state_queued'),'paused_preview','paused_cleanup'=>achbotMessage('storage.state_paused'),
        'done'=>achbotMessage('storage.state_done'),'cancelled'=>achbotMessage('storage.state_cancelled'),
        'revoked'=>achbotMessage('storage.state_revoked'),default=>$state
    };
}
function achbotStorageStatusMessage(string $status): string {
    return match($status) {
        'saved'=>achbotMessage('storage.saved'),'busy'=>achbotMessage('storage.busy'),
        'denied'=>achbotMessage('storage.denied'),default=>achbotMessage('storage.stale')
    };
}
function achbotStorageReadAuthorized(mysqli $db,int $actor,int $primary,string $token): ?array {
    $row=achbotStorageRequest($db,$token);
    return $row && achbotStorageCategoryAllowed(achbotStorageRole($db,$actor,$primary,false),$row['category'])?$row:null;
}
function achbotStorageHome(mysqli $db,int $actor,int $primary,int $message): void {
    try {
        $p=achbotStoragePolicyRead($db);
        $auto=achbotMessage((in_array(true,$p['automatic'],true) || $p['history']['mode']!=='off')?'legacy_buttons.on':'legacy_buttons.off');
    } catch (Throwable $e) {
        error_log('achbot_storage_policy_unavailable actor='.$actor.' class='.get_class($e));
        $auto=achbotMessage('storage.policy_unknown');
    }
    $body=achbotMessageHtml('storage.home',['automatic'=>$auto]);
    $last=achbotProviderRow($db,"SELECT category,state,requested_at,processed_count,payload_bytes FROM storage_maintenance
        WHERE policy_revision IS NOT NULL ORDER BY id DESC LIMIT 1");
    $body.="\n\n".($last?achbotMessageHtml('storage.last_auto',['category'=>achbotStorageCategoryLabel($last['category']),
        'state'=>achbotStorageState($last['state']),'date'=>achbotStorageDate($last['requested_at']),
        'count'=>number_format((int)$last['processed_count']),'size'=>$last['category']==='broadcast_history'?achbotMessage('storage.history_size_not_measured'):achbotStorageBytes((int)$last['payload_bytes'])]):
        achbotMessage('storage.no_auto'));
    achbotStorageEmit($actor,$message,$body,[
        achbotStorageButton(achbotMessage('storage.inventory'),'st|i|0'),achbotStorageButton(achbotMessage('storage.manual'),'st|manual'),
        achbotStorageButton(achbotMessage('storage.policy'),'st|policy'),achbotStorageButton(achbotMessage('storage.history'),'st|h|0'),
        achbotStorageButton(achbotMessage('storage.broadcast_history'),'broadcastCleanup'),
        achbotStorageButton(achbotMessage('storage.physical'),'st|physical'),achbotStorageBack('botSettings')]);
}
function achbotStorageShowPolicy(mysqli $db,int $actor,int $primary,?int $message,string $notice=''): void {
    if (!achbotStorageAllowed(achbotStorageRole($db,$actor,$primary,false))) return;
    $p=achbotStoragePolicyRead($db);
    $revision=$p['revision']??'-';$rows=[];
    [, $guidance]=explode("\n",Rich\catalogLiteral(achbotMessage('storage.policy_intro')),2);
    $blocks=[Rich\heading(Rich\label('storage_policy'),1),Rich\paragraph($guidance)];
    $facts=[];
    foreach (achbotStorageFields() as $code=>[$key,$label]) {
        $name=$label;$state=achbotMessage($p['automatic'][$key]?'legacy_buttons.on':'legacy_buttons.off');
        $facts[]=[$state,(string)$p['days'][$key],$name];
        $rows[]=[
            ['text'=>achbotMessage('storage.edit_age',['category'=>$name]),'callback_data'=>'st|e|'.$code.'|'.$revision],
            ['text'=>($p['automatic'][$key]?achbotMessage('storage.disable_auto'):achbotMessage('storage.enable_auto')),'callback_data'=>'st|t|'.$code.'|'.$revision]
        ];
    }
    $facts[]=[achbotStorageHistoryModeLabel($p['history']['mode']),(string)$p['history']['days'],achbotMessage('storage.history_auto_title')];
    $blocks[]=Rich\table([Rich\label('automatic'),Rich\label('days'),Rich\label('category')],$facts);
    $modes=[];
    foreach (['off','smart','deep'] as $mode)
        $modes[]=['text'=>($p['history']['mode']===$mode?'✅ ':'').achbotStorageHistoryModeLabel($mode),
            'callback_data'=>'st|m|'.$mode.'|'.$revision];
    $rows[]=$modes;
    $rows[]=achbotStorageButton(achbotMessage('storage.edit_age',['category'=>achbotMessage('storage.history_auto_title')]),'st|e|b|'.$revision);
    $blocks[]=Rich\paragraph(achbotMessage('storage.interval_value',['seconds'=>$p['interval_seconds']]));
    $rows[]=achbotStorageButton(achbotMessage('storage.interval'),'st|e|i|'.$revision);
    $rows[]=achbotStorageBack();
    $body=Rich\document($blocks);
    achbotStorageEmit($actor,$message,$notice?Rich\notice($body,$notice):$body,$rows);
}
function achbotStorageShowInventory(mysqli $db,int $actor,int $primary,int $message,int $page): void {
    $inv=achbotStorageInventory($db,$actor,$primary);
    if (!$inv) return;
    $all=$inv['tables'];$size=0;
    foreach ($all as $row) $size+=(int)$row['data_bytes']+(int)$row['index_bytes'];
    $per=10;$last=max(0,(int)ceil(count($all)/$per)-1);$page=min($page,$last);
    $intro=Rich\catalogLiteral(achbotMessageHtml('storage.inventory_intro',[
        'tables'=>count($all),'size'=>achbotStorageBytes($size),'page'=>$page+1,'pages'=>$last+1]));
    [, $intro]=explode("\n",$intro,2);
    $facts=[];
    foreach (array_slice($all,$page*$per,$per) as $row) $facts[]=[
        achbotStorageBytes((int)$row['data_bytes']+(int)$row['index_bytes']),
        $row['estimated_rows']===null?'-':number_format((int)$row['estimated_rows']),$row['name']];
    $blocks=[Rich\heading(Rich\label('storage_inventory'),1),Rich\paragraph(trim($intro))];
    if ($facts) $blocks[]=Rich\table([Rich\label('size'),Rich\label('estimated_rows'),Rich\label('table')],$facts);
    $body=Rich\document($blocks);
    $rows=[];
    if ($page>0) $rows[]=achbotStorageButton(achbotMessage('broadcast.routes.broadcast_start.button.4210cf7432'),'st|i|'.($page-1));
    if ($page<$last) $rows[]=achbotStorageButton(achbotMessage('broadcast.routes.broadcast_start.button.876ba507e6'),'st|i|'.($page+1));
    $rows[]=achbotStorageBack();achbotStorageEmit($actor,$message,$body,$rows);
}
function achbotStorageShowRequest(mysqli $db,int $actor,int $primary,int $message,array $r,string $notice='',int $page=0): void {
    $role=achbotStorageRole($db,$actor,$primary,false);
    if (!achbotStorageCategoryAllowed($role,$r['category'])) return;
    $token=$r['token'];$version=$r['control_version'];$state=$r['state'];$rows=[];
    $label=static fn(string $key)=>Rich\label($key);
    $blocks=[Rich\heading(Rich\label('storage_request').' #'.$r['id'],1),Rich\facts([
        [$label('category'),achbotStorageCategoryLabel($r['category'])],
        [$label('status'),achbotStorageState($state)],[$label('days'),$r['retention_days']],
        [$label('registered_tehran'),Rich\dateTime(achbotStorageDate($r['requested_at']))],
        [$label('cutoff'),Rich\dateTime(achbotStorageDate(gmdate('Y-m-d H:i:s',(int)$r['cutoff'])))]
    ])];
    if ($r['policy_revision']===null) {
        $blocks[]=Rich\heading($label('preview'));
        $blocks[]=Rich\facts([
            [$label('eligible'),number_format((int)$r['preview_eligible'])],
            [$label('excluded'),number_format((int)$r['preview_excluded'])],
            [$label('blocked'),number_format((int)$r['preview_blocked'])],
            [$label('estimated_logical_bytes'),achbotStorageBytes((int)$r['preview_payload_bytes'])]
        ],'right');
    }
    if ($r['category']==='broadcast_history') {
        $source=achbotStorageSource($r);
        $blocks[]=Rich\heading($label('result'));
        $blocks[]=Rich\facts([
            [$label('mode'),achbotStorageHistoryModeLabel($source['mode']===2?'deep':'smart')],
            [$label('removed_records'),number_format((int)$r['processed_count'])],
            [$label('excluded_broadcasts'),number_format((int)$r['excluded_count'])],
            [$label('blocked_broadcasts'),number_format((int)$r['blocked_targets'])]
        ],'right');
        $blocks[]=Rich\paragraph($label('logical_size_note'));
    } elseif (!in_array($state,['previewing','ready','paused_preview'],true)) {
        $blocks[]=Rich\heading($label('result'));
        $blocks[]=Rich\facts([
            [$label('processed'),number_format((int)$r['processed_count'])],
            [$label('excluded'),number_format((int)$r['excluded_count'])],
            [$label('blocked'),number_format((int)$r['blocked_targets'])],
            [$label('logical_bytes'),achbotStorageBytes((int)$r['payload_bytes'])]
        ],'right');
    }
    if (in_array($state,['previewing','queued','paused_preview','paused_cleanup'],true)) {
        try {$plan=achbotStorageReadPlan($r);
            $blocks[]=Rich\paragraph(achbotMessage('storage.phase',['current'=>(int)$r['source_index']+1,'total'=>count($plan)]));
        } catch (RuntimeException $e) {/* An unsupported plan keeps its diagnostic and controls. */}
    }
    if ($r['last_reason']!==null) $blocks[]=Rich\paragraph(Rich\catalogLiteral(achbotMessageHtml('storage.reason',['code'=>$r['last_reason']])));
    if ($state==='ready') {
        $advisory=achbotBroadcastCleanupDependencyPage(achbotStorageAdvertisingCleanupDependencies($db,$r),
            $page,'st|r|'.$token.'|');
        array_push($blocks,...$advisory['blocks']);array_push($rows,...$advisory['rows']);
        $blocks[]=Rich\paragraph(achbotMessage('storage.confirm_note'));
    }
    elseif (in_array($state,['previewing','queued'],true)) $blocks[]=Rich\paragraph(achbotMessage('storage.running_note'));
    $own=$actor===(int)$r['actor'];$stop=$own||achbotStorageAllowed($role);
    $actions=[];
    if ($own && $state==='ready') $actions['c']=achbotMessage('storage.confirm');
    if ($stop && in_array($state,['previewing','queued'],true)) $actions['p']=achbotMessage('storage.pause');
    if ($own && in_array($state,['paused_preview','paused_cleanup'],true)) $actions['r']=achbotMessage('storage.resume');
    if ($stop && in_array($state,['previewing','ready','queued','paused_preview','paused_cleanup'],true)) $actions['x']=achbotMessage('storage.cancel');
    foreach ($actions as $code=>$label) $rows[]=achbotStorageButton($label,'st|x|'.$token.'|'.$version.'|'.$code);
    $rows[]=achbotStorageButton(achbotMessage('broadcast.routes.cleanup_refresh'),'st|r|'.$token);
    $rows[]=achbotStorageBack('st|h|0');
    $body=Rich\document($blocks);
    achbotStorageEmit($actor,$message,$notice?Rich\notice($body,$notice):$body,$rows);
}
function achbotStorageShowHistory(mysqli $db,int $actor,int $primary,int $message,int $before): void {
    $all=achbotStorageHistory($db,$actor,$primary,$before?:null,11);
    if ($all===null) return;
    $more=count($all)>10;if ($more) array_pop($all);
    $blocks=[Rich\heading(Rich\label('storage_history'),1)];$rows=[];$facts=[];
    if (!$all) $blocks[]=Rich\paragraph(achbotMessage('storage.history_empty'));
    foreach ($all as $r) {
        $facts[]=[Rich\dateTime(achbotStorageDate($r['requested_at'])),achbotStorageState($r['state']),
            achbotStorageCategoryLabel($r['category']),'#'.$r['id']];
        $rows[]=achbotStorageButton(achbotMessage('storage.request_button',['id'=>$r['id'],'category'=>achbotStorageCategoryLabel($r['category'])]),'st|r|'.$r['token']);
    }
    if ($facts) $blocks[]=Rich\table([Rich\label('date'),Rich\label('status'),Rich\label('category'),Rich\label('id')],$facts);
    $body=Rich\document($blocks);
    if ($more) $rows[]=achbotStorageButton(achbotMessage('broadcast.routes.broadcast_start.button.876ba507e6'),'st|h|'.$all[array_key_last($all)]['id']);
    if ($before) $rows[]=achbotStorageButton(achbotMessage('storage.newest'),'st|h|0');
    $rows[]=achbotStorageBack();achbotStorageEmit($actor,$message,$body,$rows);
}

/** Existing private callback and editor generation gates, no transport
 * inside maintenance transactions. Exact revision is bound to every edit. */
function achbotStorageHandle(mysqli $db,int $actor,int $primary,array $cached,$update): bool {
    $action=$update->callback_query->data??null;
    $callback=is_string($action) && str_starts_with($action,'st|');
    $pending=preg_match('/^storageInput_([adsvib])_(-|[a-f0-9]{32})$/D',(string)($cached['step']??''),$editor)===1;
    if (!$callback && (!$pending || isset($update->callback_query))) return false;
    try {
        $role=achbotStorageRole($db,$actor,$primary,false);
        if (!achbotStorageAllowed($role)) return true;
        $frame=\AchBot\Telegram\Conversation\source($update,$actor,$callback);
        if (!$frame || ($callback && !\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id)) ||
            ($pending && !\AchBot\Telegram\Conversation\editorAcceptsUpdate($cached,$actor,$update))) return true;
        $message=$callback?$frame->message_id:\AchBot\Telegram\Conversation\broadcastEditorPrompt($cached);
        $fields=achbotStorageFields();
        if (!$callback) {
            if (!achbotStorageAllowed($role) || !($generation=\AchBot\Telegram\Conversation\editorOpeningGeneration($cached)) ||
                ($generation['prompt']??null)!==$message || $message===null ||
                !\AchBot\Telegram\Conversation\ownsBroadcastProjection($db,$actor)) return true;
            $input=$frame->text??null;
            if (!is_string($input)) return true;
            if (trim($input)==='/cancel') {
                if (\AchBot\Telegram\Conversation\transitionEditor($db,$actor,$cached,update:$update))
                    achbotStorageShowPolicy($db,$actor,$primary,$message);
                return true;
            }
            $code=$editor[1];$expected=$editor[2]==='-'?null:$editor[2];
            $digits=\AchBot\Presentation\Text\decimalDigits(trim($input));
            $value=preg_match('/^[0-9]+$/D',$digits)?filter_var(ltrim($digits,'0')?:'0',FILTER_VALIDATE_INT):false;
            if ($value===false || ($code==='i'?$value<=0:$value>intdiv(PHP_INT_MAX,86400))) {
                achbotBroadcastEmitBoundPrompt($db,$actor,(int)$cached['id'],$cached['step'],$generation['update'],$message,
                    achbotMessage('storage.invalid_number'),[achbotStorageBack('st|policy')]);return true;
            }
            $result=achbotStorageLease($db,static function() use($db,$actor,$primary,$cached,$update,$code,$expected,$value,$fields):array {
                $r=['status'=>'stale'];
                $old=\AchBot\Telegram\Conversation\transitionEditor($db,$actor,$cached,'none',null,
                    static function(mysqli $db) use($actor,$primary,$code,$expected,$value,$fields,&$r):void {
                        $p=achbotStoragePolicyRead($db);
                        if ($code==='i') $p['interval_seconds']=$value;
                        elseif ($code==='b') $p['history']['days']=$value;
                        else $p['days'][$fields[$code][0]]=$value;
                        $r=achbotStoragePolicySaveLocked($db,$actor,$primary,$expected,$p);
                    },$update);
                return $old?$r:['status'=>'stale'];
            },['status'=>'busy']);
            if ($result['status']==='busy') {
                achbotBroadcastEmitBoundPrompt($db,$actor,(int)$cached['id'],$cached['step'],$generation['update'],$message,
                    achbotMessage('storage.busy'),[achbotStorageBack('st|policy')]);return true;
            }
            achbotStorageShowPolicy($db,$actor,$primary,$message,achbotStorageStatusMessage($result['status']));return true;
        }
        // Any storage navigation consumes only this editor's previous generation.
        if ($pending && !str_starts_with($action,'st|e|') &&
            !\AchBot\Telegram\Conversation\transitionEditor($db,$actor,$cached,update:$update)) return true;
        if ($action==='st|home') achbotStorageHome($db,$actor,$primary,$message);
        elseif ($action==='st|policy') achbotStorageShowPolicy($db,$actor,$primary,$message);
        elseif ($action==='st|physical') achbotStorageEmit($actor,$message,achbotMessage('storage.physical_note'),[achbotStorageBack()]);
        elseif ($action==='st|manual') {
            $p=achbotStoragePolicyRead($db);$rows=[];
            foreach ($fields as $code=>[$key,$label]) if (achbotStorageCategoryAllowed($role,$key))
                $rows[]=achbotStorageButton(achbotMessage('storage.manual_category',['category'=>$label,'days'=>$p['days'][$key]]),'st|p|'.$code);
            $rows[]=achbotStorageBack();achbotStorageEmit($actor,$message,achbotMessage('storage.manual_intro'),$rows);
        } elseif (preg_match('/^st\|p\|([adsv])$/D',$action,$m)) {
            $r=achbotStorageBeginPreview($db,$actor,$primary,$fields[$m[1]][0]);
            if (isset($r['request'])) achbotStorageShowRequest($db,$actor,$primary,$message,$r['request']);
            else achbotStorageEmit($actor,$message,achbotMessage('storage.busy'),[achbotStorageBack('st|manual')]);
        } elseif (preg_match('/^st\|([ih])\|([0-9]+)$/D',$action,$m)) {
            $n=filter_var($m[2],FILTER_VALIDATE_INT,['options'=>['min_range'=>0]]);
            if ($n!==false) {
                if ($m[1]==='i') achbotStorageShowInventory($db,$actor,$primary,$message,$n);
                else achbotStorageShowHistory($db,$actor,$primary,$message,$n);
            }
        } elseif (preg_match('/^st\|r\|([a-f0-9]{32})(?:\|([0-9]+))?$/D',$action,$m)) {
            $r=achbotStorageReadAuthorized($db,$actor,$primary,$m[1]);
            $page=filter_var($m[2]??'0',FILTER_VALIDATE_INT,['options'=>['min_range'=>0]]);
            if ($r && $page!==false) achbotStorageShowRequest($db,$actor,$primary,$message,$r,'',$page);
        } elseif (preg_match('/^st\|x\|([a-f0-9]{32})\|([0-9]+)\|([cprx])$/D',$action,$m)) {
            $version=filter_var($m[2],FILTER_VALIDATE_INT,['options'=>['min_range'=>0]]);
            if ($version!==false) {
                $result=achbotStorageControl($db,$actor,$primary,$m[1],$version,['c'=>'confirm','p'=>'pause','r'=>'resume','x'=>'cancel'][$m[3]]);
                $r=achbotStorageReadAuthorized($db,$actor,$primary,$m[1]);
                if ($r) achbotStorageShowRequest($db,$actor,$primary,$message,$r,
                    in_array($result['status'],['stale','busy','denied'],true)?achbotStorageStatusMessage($result['status']):'');
            }
        } elseif (preg_match('/^st\|m\|(off|smart|deep|confirmdeep)\|(-|[a-f0-9]{32})$/D',$action,$m)) {
            if (!achbotStorageAllowed($role)) return true;
            $p=achbotStoragePolicyRead($db);$expected=$m[2]==='-'?null:$m[2];$choice=$m[1];
            if ($p['revision']!==$expected) {achbotStorageShowPolicy($db,$actor,$primary,$message,achbotMessage('storage.stale'));return true;}
            if ($choice===$p['history']['mode']) {achbotStorageShowPolicy($db,$actor,$primary,$message);return true;}
            if ($choice==='deep') {
                achbotStorageEmit($actor,$message,achbotMessageHtml('storage.history_deep_confirm',['days'=>$p['history']['days']]),[
                    achbotStorageButton(achbotMessage('storage.history_confirm_deep'),'st|m|confirmdeep|'.$m[2]),achbotStorageBack('st|policy')]);
                return true;
            }
            $p['history']['mode']=$choice==='confirmdeep'?'deep':$choice;
            $r=achbotStoragePolicySave($db,$actor,$primary,$expected,$p['days'],$p['automatic'],$p['interval_seconds'],$p['history']);
            achbotStorageShowPolicy($db,$actor,$primary,$message,achbotStorageStatusMessage($r['status']));
        } elseif (preg_match('/^st\|([et])\|([adsvib])\|(-|[a-f0-9]{32})$/D',$action,$m)) {
            if (!achbotStorageAllowed($role)) return true;
            $p=achbotStoragePolicyRead($db);$expected=$m[3]==='-'?null:$m[3];$code=$m[2];
            if ($p['revision']!==$expected) {achbotStorageShowPolicy($db,$actor,$primary,$message,achbotMessage('storage.stale'));return true;}
            if ($m[1]==='t' && isset($fields[$code])) {
                $key=$fields[$code][0];$p['automatic'][$key]=!$p['automatic'][$key];
                $r=achbotStoragePolicySave($db,$actor,$primary,$expected,$p['days'],$p['automatic'],$p['interval_seconds']);
                achbotStorageShowPolicy($db,$actor,$primary,$message,achbotStorageStatusMessage($r['status']));
            } elseif ($m[1]==='e') {
                $step='storageInput_'.$code.'_'.$m[3];$event=$update->update_id??null;
                if (!is_int($event) || $event<=0 || !\AchBot\Telegram\Conversation\ownsBroadcastProjection($db,$actor)) return true;
                $old=\AchBot\Telegram\Conversation\transitionEditor($db,$actor,$cached,$step,$event.':'.time().':'.$message,
                    static function(mysqli $db)use($actor,$primary):void {
                        if (!achbotStorageAllowed(achbotStorageRole($db,$actor,$primary,true))) throw new DomainException('storage_policy_denied');
                    },$update);
                if (!$old) return true;
                $body=$code==='i'?achbotMessage('storage.interval_prompt'):achbotMessageHtml('storage.age_prompt',['category'=>$code==='b'?achbotMessage('storage.history_auto_title'):$fields[$code][1]]);
                achbotBroadcastEmitBoundPrompt($db,$actor,(int)$cached['id'],$step,$event,$message,$body,[achbotStorageBack('st|policy')]);
            }
        }
    } catch (Throwable $e) {
        error_log('achbot_storage_route_failed actor='.$actor.' class='.get_class($e));
        if (isset($frame) && $frame && isset($message))
            achbotStorageEmit($actor,$message,achbotMessage('storage.unavailable'),[achbotStorageBack()]);
    }
    return true;
}
