<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PaymentPolicyEditor.php';
require_once __DIR__.'/../Telegram/Conversation.php';
require_once __DIR__.'/GatewayRuleAdmin.php';

/** Reuse the existing administrator gateway mutation owner and watermark.
 * Authorization, verified callback, current actor row and BOT_STATES
 * transaction are mandatory at the caller's write boundary. */
function achbotMethodPolicyAdminEditor(array $row): ?array {
    if (($row['step']??null)!=='paymentPolicyEdit' || !\AchBot\Telegram\Conversation\editorOpeningGeneration($row)) return null;
    $e=json_decode((string)($row['temp']??''),true);
    if (!is_array($e) || !is_string($e['method']??null) || achbotCheckoutMethodDefinition($e['method'])===null ||
        !is_string($e['token']??null) || !preg_match('/\A[a-f0-9]{16}\z/D',$e['token']) ||
        !is_array($e['baseline']??null) || !is_array($e['draft']??null) ||
        !is_string($e['screen']??null)) return null;
    return $e;
}
function achbotMethodPolicyAdminSaveLocked(mysqli $db,array $state,string $key,array $row,$update): array {
    if (!preg_match('/\Agr\|p\|([a-f0-9]{16})_save\z/D',$key,$m))
        throw new DomainException('payment_policy_save_action');
    $e=achbotMethodPolicyAdminEditor($row);
    if (!$e || !hash_equals($e['token'],$m[1]) || $e['screen']!=='preview' || ($e['ready']??false)!==true ||
        !\AchBot\Telegram\Conversation\editorAcceptsUpdate($row,(int)$row['userid'],$update))
        throw new DomainException('payment_policy_editor_stale');
    $now=time();
    $doc=achbotMethodPolicyCurrent($state,$now);
    if (achbotMethodPolicyEditorHashes($doc['methods'][$e['method']])!==$e['baseline'])
        throw new DomainException('payment_policy_editor_conflict');
    $doc['methods'][$e['method']]=achbotMethodPolicyMethod($e['draft'],achbotMethodPolicyDefinitions($now));
    // Development only: conversion is part of the eventual cutover, not
    // a side effect of opening an admin menu. Until cutover use the
    // canonical document only when the legacy fields were absent.
    if (array_intersect(achbotMethodPolicyLegacyKeys(),array_keys($state)))
        throw new DomainException('payment_policy_migration_required');
    $state['gatewayPaymentPolicies']=$doc;
    if (strlen(json_encode($state,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR))>achbotMethodPolicySettingCapacity($db))
        throw new DomainException('payment_policy_settings_capacity');
    \AchBot\Telegram\Conversation\writeEditorLocked($db,$row,'none',null,$update);
    return $state;
}
function achbotMethodPolicyAdminTransition(mysqli $db,int $actor,int $primary,array $row,$update,?array $e): bool {
    if (!is_int($update->update_id??null) || $update->update_id<=0) return false;
    if ($e!==null) {
        $e['update']=$update->update_id;$e['opened_at']=time();
        $e['token']=bin2hex(random_bytes(8));
        $encoded=json_encode($e,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
        if (strlen($encoded)>achbotMethodPolicySettingCapacity($db,'users','temp'))
            throw new DomainException('payment_policy_editor_capacity');
    } else $encoded=null;
    return \AchBot\Telegram\Conversation\transitionEditor($db,$actor,$row,$e===null?'none':'paymentPolicyEdit',$encoded,
        static function(mysqli $db) use($actor,$primary): void {
            if (!achbotAdminCanLocked($db,$actor,$primary,'gateway_rules')) throw new DomainException('payment_policy_forbidden');
        },$update)!==null;
}
function achbotMethodPolicyAdminCurrent(mysqli $db): ?array {
    $q=achbotProviderStatement($db,"SELECT value FROM setting WHERE type='BOT_STATES' ORDER BY id LIMIT 2");
    $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    if (count($rows)!==1) return null;
    $value=json_decode((string)$rows[0]['value'],true,512,JSON_THROW_ON_ERROR);
    return is_array($value)?$value:null;
}
function achbotMethodPolicyAdminList(array $state,int $now): array {
    $doc=achbotMethodPolicyCurrent($state,$now);
    $title=achbotMessage('method_policy.title')."\n\n".achbotMessage('method_policy.intro');
    $rows=[];
    foreach (achbotPayUxAudienceMethods() as $method=>$label) {
        $paths=$doc['methods'][$method]['access'];
        $count=count(array_filter($paths,static fn($path)=>$path['enabled']));
        $rows[]=[achbotPromotionButton($label.' | '.$count,'gr|p|open_'.$method)];
    }
    $rows[]=[achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'userAccess')];
    return [$title,achbotGatewayAdminMarkup($rows)];
}
function achbotMethodPolicyAdminEmit(array $view,int $actor,int $message): void {
    \AchBot\Telegram\Conversation\replaceTransient($actor,$message,$view[0],$view[1]);
}
/** Bind an acknowledged replacement only to the exact actor draft that
 * generated it. The shared actor projection lease serializes Home and
 * another input; no row lock spans Telegram I/O. */
function achbotMethodPolicyAdminRender(mysqli $db,int $actor,array $row,array $state,int $now,array $editors,?int $message=null): void {
    $fresh=achbotProviderRow($db,'SELECT id,userid,step,temp FROM users WHERE id=? AND userid=?','ii',[(int)$row['id'],$actor]);
    $e=$fresh?achbotMethodPolicyAdminEditor($fresh):null;
    if (!$e || !\AchBot\Telegram\Conversation\ownsBroadcastProjection($db,$actor)) return;
    [$body,$keys]=achbotMethodPolicyEditorView($db,$state,$e,$now,$editors);
    $message??=$e['prompt']??null;
    $bind=static function(int $id) use($db,$actor,$fresh,$e):bool {
        $next=$e;$next['prompt']=$id;
        if (($e['prompt']??null)===$id) return true;
        $temp=json_encode($next,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
        if (strlen($temp)>achbotMethodPolicySettingCapacity($db,'users','temp')) return false;
        $q=achbotProviderStatement($db,'UPDATE users SET temp=? WHERE id=? AND userid=? AND BINARY step=BINARY ? AND BINARY temp=BINARY ?',
            'siiss',[$temp,(int)$fresh['id'],$actor,$fresh['step'],$fresh['temp']]);
        $ok=$q->affected_rows===1;$q->close();return $ok;
    };
    if ($message!==null) {
        \AchBot\Telegram\Conversation\replaceTransientResult($actor,$message,$body,$keys,bind:$bind);
    } else {
        $id=\AchBot\Telegram\Conversation\acknowledgedMessage(sendMessage($body,$keys,'HTML',$actor),$actor);
        if ($id!==null) $bind($id);
    }
}
/** One owner-bound Telegram draft, with revision-specific controls and
 * actual policy preview. No policy mutation occurs before explicit Save. */
function achbotMethodPolicyAdminRoute(mysqli $db,int $actor,int $primary,array $row,$update,string $data): bool {
    $active=($row['step']??null)==='paymentPolicyEdit';
    $reserved=$data==='gatewayAudienceSettings' || str_starts_with($data,'gr|') || str_starts_with($data,'cycleGatewayAudience_');
    if (!$active && !$reserved) return false;
    $cb=isset($update->callback_query);$frame=\AchBot\Telegram\Conversation\source($update,$actor,$cb);
    if (!$frame || !function_exists('achbotWebhookIngressAuthenticated') || !achbotWebhookIngressAuthenticated()) return true;
    if (!achbotAdminCan('gateway_rules',$actor)) return $reserved;
    if ($cb && !\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id)) return true;
    if ($active && !\AchBot\Telegram\Conversation\editorAcceptsUpdate($row,$actor,$update)) return true;
    $message=$cb?$frame->message_id:null;
    try {
        $state=achbotMethodPolicyAdminCurrent($db);
        if ($state===null) throw new DomainException('payment_policy_settings_unavailable');
        $now=time();$editors=achbotMethodPolicyEditors(achbotMethodPolicyDefinitions($now));
        $e=$active?achbotMethodPolicyAdminEditor($row):null;
        if ($cb && preg_match('/\Agr\|p\|open_([a-z_]+)\z/D',$data,$m)) {
            if ($active) return true;
            $doc=achbotMethodPolicyCurrent($state,$now);
            $policy=$doc['methods'][$m[1]]??null;
            if ($policy===null) throw new DomainException('payment_policy_unknown_method');
            $next=achbotMethodPolicyEditorNew($m[1],$policy);$next['prompt']=$message;
            if (achbotMethodPolicyAdminTransition($db,$actor,$primary,$row,$update,$next))
                achbotMethodPolicyAdminRender($db,$actor,$row,$state,$now,$editors,$message);
            return true;
        }
        if ($cb && $reserved && !preg_match('/\Agr\|p\|([a-f0-9]{16})_([a-z0-9_]+)\z/D',$data,$m)) {
            // Old buttons are navigation only; never revive a legacy writer.
            if ($active) return true;
            achbotMethodPolicyAdminEmit(achbotMethodPolicyAdminList($state,$now),$actor,$message);return true;
        }
        if (!$e) return true;
        if ($cb && $reserved) {
            if (!hash_equals($e['token'],$m[1])) return true;
            $action=$m[2];
            if ($action==='save') {
                if ($e['screen']!=='preview' || !($e['ready']??false)) return true;
                $current=achbotMethodPolicyCurrent($state,$now)['methods'][$e['method']];
                if (achbotMethodPolicyEditorRebase($e,$current)) {
                    if (achbotMethodPolicyAdminTransition($db,$actor,$primary,$row,$update,$e)) {
                        answerCallbackQuery((string)($GLOBALS['callbackId']??''),achbotMessage('method_policy.rebased'),true);
                        achbotMethodPolicyAdminRender($db,$actor,$row,$state,$now,$editors,$message);
                    }
                    return true;
                }
                if (!achbotAdminGatewayChange($update,$actor,$actor,$message,$primary,'policy',$data))
                    throw new DomainException('payment_policy_save_unconfirmed');
                $state=achbotMethodPolicyAdminCurrent($db);
                if ($state!==null) {
                    $view=achbotMethodPolicyAdminList($state,$now);
                    $view[0]=achbotMessage('method_policy.saved')."\n\n".$view[0];
                    achbotMethodPolicyAdminEmit($view,$actor,$message);
                }
                return true;
            }
            if ($action==='discard') {
                if (achbotMethodPolicyAdminTransition($db,$actor,$primary,$row,$update,null))
                    achbotMethodPolicyAdminEmit(achbotMethodPolicyAdminList($state,$now),$actor,$message);
                return true;
            }
            achbotMethodPolicyEditorAction($db,$e,$action,$now,$editors);
        } elseif (!$cb && is_string($frame->text??null)) {
            if ($frame->text===achbotMessage('legacy_buttons.cancel')) {
                if (achbotMethodPolicyAdminTransition($db,$actor,$primary,$row,$update,null) && isset($e['prompt']))
                    achbotMethodPolicyAdminEmit(achbotMethodPolicyAdminList($state,$now),$actor,$e['prompt']);
                return true;
            }
            if (\AchBot\Telegram\Conversation\homeRequested($update,$actor)) return false;
            achbotMethodPolicyEditorInput($e,$frame->text,$now,$editors);
        } elseif ($cb && !$reserved) {
            if (!achbotMethodPolicyAdminTransition($db,$actor,$primary,$row,$update,null)) return true;
            if (isset($e['prompt']) && $e['prompt']!==$message)
                \AchBot\Telegram\Conversation\retireTransientControls($actor,$e['prompt']);
            return false;
        } else return true;
        if (achbotMethodPolicyAdminTransition($db,$actor,$primary,$row,$update,$e))
            achbotMethodPolicyAdminRender($db,$actor,$row,$state,$now,$editors,$message);
        return true;
    } catch (Throwable $error) {
        $label=match($error->getMessage()) {
            'payment_policy_editor_overlap'=>achbotMessage('method_policy.conflict'),
            'payment_policy_settings_capacity','payment_policy_editor_capacity'=>achbotMessage('method_policy.capacity'),
            'payment_policy_settings_unavailable','payment_policy_migration_required'=>achbotMessage('method_policy.unavailable'),
            default=>achbotMessage('method_policy.invalid')
        };
        if ($cb) answerCallbackQuery((string)($GLOBALS['callbackId']??''),$label,true);
        else sendMessage($label,null,'HTML',$actor);
        return true;
    }
}
