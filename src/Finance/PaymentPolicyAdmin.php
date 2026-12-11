<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PaymentPolicyEditor.php';
require_once __DIR__.'/../Telegram/Conversation.php';
require_once __DIR__.'/GatewayRuleAdmin.php';
use AchBot\Presentation\AdminRich as Rich;

/** Reuse the existing administrator gateway mutation owner and watermark.
 * Authorization, verified callback, current actor row and BOT_STATES
 * transaction are mandatory at the caller's write boundary. */
function achbotMethodPolicyAdminEditor(array $row): ?array {
    if (($row['step']??null)!=='paymentPolicyEdit' || !\AchBot\Telegram\Conversation\editorOpeningGeneration($row)) return null;
    $e=json_decode((string)($row['temp']??''),true);
    if (!is_array($e) || !is_string($e['method']??null) || achbotCheckoutMethodDefinition($e['method'])===null ||
        !is_string($e['token']??null) || !preg_match('/\A[a-f0-9]{16}\z/D',$e['token']) ||
        !is_string($e['screen']??null)) return null;
    if (($e['mode']??null)==='saved_test') {
        if (!in_array($e['screen'],['test_input','test_route','test_result'],true) ||
            isset($e['draft']) || isset($e['baseline'])) return null;
    } elseif (!is_array($e['baseline']??null) || !is_array($e['draft']??null)) return null;
    return $e;
}
function achbotMethodPolicyAdminSaveLocked(mysqli $db,array $state,string $key,array $row,$update): array {
    if (!preg_match('/\Agr\|p\|([a-f0-9]{16})_save\z/D',$key,$m))
        throw new DomainException('payment_policy_save_action');
    $e=achbotMethodPolicyAdminEditor($row);
    if (!$e || ($e['mode']??null)==='saved_test' || !hash_equals($e['token'],$m[1]) || $e['screen']!=='preview' || ($e['ready']??false)!==true ||
        !achbotMethodPolicyAdminPromptBound($e) ||
        ($e['prompt']??null)!==($update->callback_query->message->message_id??null) ||
        !\AchBot\Telegram\Conversation\verifiedCallback($update,(int)$row['userid'],(int)$e['prompt']) ||
        !\AchBot\Telegram\Conversation\editorAcceptsUpdate($row,(int)$row['userid'],$update))
        throw new DomainException('payment_policy_editor_stale');
    $now=time();
    $doc=achbotMethodPolicyCurrent($state,$now);
    if (achbotMethodPolicyEditorHashes($doc['methods'][$e['method']])!==$e['baseline'])
        throw new DomainException('payment_policy_editor_conflict');
    $doc['methods'][$e['method']]=achbotMethodPolicyMethod($e['draft'],achbotMethodPolicyDefinitions($now));
    $state['gatewayPaymentPolicies']=$doc;
    \AchBot\Telegram\Conversation\writeEditorLocked($db,$row,'none',null,$update);
    return $state;
}
function achbotMethodPolicyAdminTransition(mysqli $db,int $actor,int $primary,array $row,$update,?array $e): bool {
    if (!is_int($update->update_id??null) || $update->update_id<=0) return false;
    if ($e!==null) {
        $e['update']=$update->update_id;$e['opened_at']=time();
        $e['token']=bin2hex(random_bytes(8));
        $encoded=json_encode($e,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
        if (strlen($encoded)>achbotSettingsDocumentCapacity($db,'users','temp'))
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
    $raw=(string)$rows[0]['value'];
    $value=json_decode($raw,true,512,JSON_THROW_ON_ERROR);
    if (!is_array($value)) return null;
    if (str_starts_with(ltrim($raw),'{')) {
        $ambiguities=achbotMethodPolicyAmbiguities(achbotSettingsInspectMembers($raw));
        // Keep cancellation/Home available to an already-open editor.
        // The projection remains invalid for listing, testing or Save.
        $value=achbotMethodPolicyProjectState($value,$ambiguities);
    }
    return $value;
}
function achbotMethodPolicyAdminList(array $state,int $now): array {
    $doc=achbotMethodPolicyCurrent($state,$now);
    $title=achbotMessage('method_policy.title');
    $rows=[];$facts=[];
    foreach (achbotPayUxAudienceMethods() as $method=>$label) {
        $paths=$doc['methods'][$method]['access'];
        $count=count(array_filter($paths,static fn($path)=>$path['enabled']));
        $facts[]=[(string)$count,achbotGatewayAdminMethodFlags($method,$state),$label];
        $rows[]=[achbotPromotionButton($label,'gr|p|open_'.$method)];
    }
    $rows[]=[achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'userAccess')];
    return [Rich\document([Rich\heading($title,1),Rich\paragraph(achbotMessage('method_policy.intro')),
        Rich\table([Rich\label('active_paths'),Rich\label('availability'),Rich\label('method')],$facts)]),
        achbotGatewayAdminMarkup($rows)];
}
/** Read-only projection of the current saved method. Opening it does not
 * allocate an editor draft. Every editing entry reads the current policy. */
function achbotMethodPolicyAdminDetail(mysqli $db,array $state,string $method,int $now,int $page=0): array {
    $policy=achbotMethodPolicyCurrent($state,$now)['methods'][$method]??null;
    if ($policy===null) throw new DomainException('payment_policy_unknown_method');
    $editors=achbotMethodPolicyEditors(achbotMethodPolicyDefinitions($now));
    $frame=[Rich\heading(achbotPayUxAudienceMethods()[$method],1),
        Rich\paragraph(achbotMessage('method_policy.test_current')),
        Rich\facts([[Rich\label('availability'),achbotGatewayAdminMethodFlags($method,$state)]])];
    $pages=achbotMethodPolicyEditorPreview($db,$policy,$editors,$frame,false);
    $page=min($page,count($pages)-1);$rows=[];
    $add=static function(string $label,string $action) use(&$rows,$method): void {
        $rows[]=[achbotPromotionButton($label,'gr|p|'.$action.'_'.$method)];
    };
    if ($page>0) $rows[]=[achbotPromotionButton('‹ '.achbotMessage('payment.promotions.first'),'gr|p|detail_'.$method.'_'.($page-1))];
    if ($page+1<count($pages)) $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.next').' ›','gr|p|detail_'.$method.'_'.($page+1))];
    $add(achbotMessage('method_policy.exempt_add'),'exempt');
    $add(achbotMessage('method_policy.exempt_users'),'users');
    $add(achbotMessage('method_policy.edit'),'edit');
    $add(achbotMessage('method_policy.test'),'test');
    $rows[]=[achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'gatewayAudienceSettings')];
    return [Rich\document([...$frame,Rich\paragraph(achbotMessage('phone_admin.page',['page'=>$page+1,'pages'=>count($pages)])),
        ...$pages[$page]]),achbotGatewayAdminMarkup($rows)];
}
function achbotMethodPolicyAdminEmit(array $view,int $actor,int $message): void {
    \AchBot\Telegram\Conversation\replaceTransient($actor,$message,$view[0],$view[1]);
}
/** A stored current draft is not evidence that its screen was delivered. */
function achbotMethodPolicyAdminPromptBound(array $e): bool {
    return is_int($e['prompt']??null) && $e['prompt']>0 &&
        is_string($e['prompt_token']??null) && hash_equals($e['token'],$e['prompt_token']);
}
/** Exact CAS for both acknowledged delivery and positive source readback.
 * Only callers owning the actor projection and delivery/source evidence
 * can bind a prompt. No lock is held across Telegram I/O. */
function achbotMethodPolicyAdminBindPrompt(mysqli $db,int $actor,array $row,array $e,int $id,?int $recoveryUpdate=null): ?array {
    if ($id<=0 || !\AchBot\Telegram\Conversation\ownsBroadcastProjection($db,$actor)) return null;
    $next=$e;$next['prompt']=$id;$next['prompt_token']=$e['token'];
    // A refresh consumes its triggering event without interpreting its
    // input. Fence delayed events from before that recovered screen too.
    if ($recoveryUpdate!==null) {
        $next['update']=$recoveryUpdate;$next['opened_at']=time();
    }
    $temp=json_encode($next,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
    if (strlen($temp)>achbotSettingsDocumentCapacity($db,'users','temp')) return null;
    $q=achbotProviderStatement($db,'UPDATE users SET temp=? WHERE id=? AND userid=? AND BINARY step=BINARY ? AND BINARY temp=BINARY ?',
        'siiss',[$temp,(int)$row['id'],$actor,$row['step'],$row['temp']]);
    $ok=$q->affected_rows===1;$q->close();
    if (!$ok) return null;
    $row['temp']=$temp;return $row;
}
/** Bind an acknowledged replacement only to the exact actor draft that
 * generated it. Recovery is an explicit later operator interaction: edit
 * the known target only, never send a second copy of an uncertain replacement. */
function achbotMethodPolicyAdminRender(mysqli $db,int $actor,array $row,array $state,int $now,array $editors,?int $message=null,?int $recoveryUpdate=null): bool {
    $fresh=achbotProviderRow($db,'SELECT id,userid,step,temp FROM users WHERE id=? AND userid=?','ii',[(int)$row['id'],$actor]);
    $e=$fresh?achbotMethodPolicyAdminEditor($fresh):null;
    if (!$e || !\AchBot\Telegram\Conversation\ownsBroadcastProjection($db,$actor)) return false;
    if ($recoveryUpdate!==null && ($fresh['step']!==$row['step'] || $fresh['temp']!==$row['temp']))
        return false;
    [$body,$keys]=achbotMethodPolicyEditorView($db,$state,$e,$now,$editors);
    $message??=$e['prompt']??null;
    $bind=static fn(int $id):bool=>achbotMethodPolicyAdminBindPrompt($db,$actor,$fresh,$e,$id,$recoveryUpdate)!==null;
    if ($recoveryUpdate!==null) {
        if ($message===null) return false;
        $body=Rich\notice($body,achbotMessage('method_policy.prompt_refreshed'),false);
        try {$result=editText($message,$body,$keys,'HTML',$actor);} catch (Throwable $ignored) {$result=null;}
        $outcome=\AchBot\Telegram\Response\messageDeliveryOutcome($result,(string)$actor,$message);
        return $outcome['result']==='acknowledged' && $bind($message);
    }
    if ($message!==null)
        return \AchBot\Telegram\Conversation\replaceTransientResult($actor,$message,$body,$keys,bind:$bind)['message_id']!==null;
    $id=\AchBot\Telegram\Conversation\acknowledgedMessage(sendMessage($body,$keys,'HTML',$actor),$actor);
    return $id!==null && $bind($id);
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
        if ($cb && preg_match('/\Agr\|p\|(open|edit|test|exempt|users)_([a-z][a-z0-9_]{0,31})\z/D',$data,$m)) {
            if ($active) {
                if ($e && !achbotMethodPolicyAdminPromptBound($e) && ($e['prompt']??null)===$message &&
                    !achbotMethodPolicyAdminRender($db,$actor,$row,$state,$now,$editors,$message,$update->update_id))
                    answerCallbackQuery((string)($GLOBALS['callbackId']??''),achbotMessage('method_policy.prompt_unconfirmed'),true);
                return true;
            }
            $method=$m[2];
            $policy=achbotMethodPolicyCurrent($state,$now)['methods'][$method]??null;
            if ($policy===null) throw new DomainException('payment_policy_unknown_method');
            if ($m[1]==='open') {
                achbotMethodPolicyAdminEmit(achbotMethodPolicyAdminDetail($db,$state,$method,$now),$actor,$message);
                return true;
            }
            $next=match($m[1]) {
                'test'=>['method'=>$method,'mode'=>'saved_test','screen'=>'test_input','page'=>0],
                'exempt','users'=>achbotMethodPolicyExemptionNew($method,$policy,$m[1]==='exempt'?'add':'list'),
                'edit'=>achbotMethodPolicyEditorNew($method,$policy)
            };
            $next['prompt']=$message;
            if (achbotMethodPolicyAdminTransition($db,$actor,$primary,$row,$update,$next))
                achbotMethodPolicyAdminRender($db,$actor,$row,$state,$now,$editors,$message);
            return true;
        }
        if ($cb && preg_match('/\Agr\|p\|detail_([a-z][a-z0-9_]{0,31})_([0-9]+)\z/D',$data,$detail)) {
            if (!$active) achbotMethodPolicyAdminEmit(achbotMethodPolicyAdminDetail($db,$state,$detail[1],$now,
                achbotPromotionInputInt($detail[2])),$actor,$message);
            return true;
        }
        if ($cb && $reserved && !preg_match('/\Agr\|p\|([a-f0-9]{16})_([a-z0-9_]+)\z/D',$data,$m)) {
            // Old buttons are navigation only; never revive a legacy writer.
            if ($active) return true;
            achbotMethodPolicyAdminEmit(achbotMethodPolicyAdminList($state,$now),$actor,$message);return true;
        }
        if (!$e) return true;
        if ($cb && $reserved) {
            $currentToken=hash_equals($e['token'],$m[1]);
            if (!achbotMethodPolicyAdminPromptBound($e)) {
                if (!$currentToken) {
                    // A verified old button on the known card is a refresh
                    // request, not authority to execute the stale action.
                    if (($e['prompt']??null)===$message &&
                        !achbotMethodPolicyAdminRender($db,$actor,$row,$state,$now,$editors,$message,$update->update_id))
                        answerCallbackQuery((string)($GLOBALS['callbackId']??''),achbotMessage('method_policy.prompt_unconfirmed'),true);
                    return true;
                }
                // The authenticated bot-owned keyboard contains the exact
                // fresh token/action (verified above). This positively
                // proves delivery even if its ACK or replacement ID was lost.
                $bound=achbotMethodPolicyAdminBindPrompt($db,$actor,$row,$e,$message);
                if ($bound===null) return true;
                $row=$bound;$e=achbotMethodPolicyAdminEditor($row);
            }
            if (!$currentToken || ($e['prompt']??null)!==$message) return true;
            $action=$m[2];
            if ($action==='save') {
                if ($e['screen']!=='preview' || !($e['ready']??false)) return true;
                $current=achbotMethodPolicyCurrent($state,$now)['methods'][$e['method']];
                if (achbotMethodPolicyEditorRebase($e,$current)) {
                    if (achbotMethodPolicyAdminTransition($db,$actor,$primary,$row,$update,$e)) {
                        $notice=(($e['mode']??null)==='exemption' && !achbotMethodPolicyEditorDirty($e))
                            ?achbotMessage('payment.promotions.no_changes'):achbotMessage('method_policy.rebased');
                        answerCallbackQuery((string)($GLOBALS['callbackId']??''),$notice,true);
                        achbotMethodPolicyAdminRender($db,$actor,$row,$state,$now,$editors,$message);
                    }
                    return true;
                }
                if (!achbotAdminGatewayChange($update,$actor,$actor,$message,$primary,'policy',$data))
                    throw new DomainException('payment_policy_save_unconfirmed');
                $state=achbotMethodPolicyAdminCurrent($db);
                if ($state!==null) {
                    $view=achbotMethodPolicyAdminDetail($db,$state,$e['method'],$now);
                    $view[0]=Rich\notice($view[0],achbotMessage('method_policy.saved'));
                    achbotMethodPolicyAdminEmit($view,$actor,$message);
                }
                return true;
            }
            if (($action==='discard' && ($e['mode']??null)==='exemption') ||
                ($action==='discard_confirm' && $e['screen']==='discard_confirm') ||
                ($action==='back' && achbotMethodPolicyEditorReturnsToDetail($e))) {
                if (achbotMethodPolicyAdminTransition($db,$actor,$primary,$row,$update,null))
                    achbotMethodPolicyAdminEmit(achbotMethodPolicyAdminDetail($db,$state,$e['method'],$now),$actor,$message);
                return true;
            }
            achbotMethodPolicyEditorAction($db,$e,$action,$now,$editors);
        } elseif (!$cb && is_string($frame->text??null)) {
            if ($frame->text===achbotMessage('legacy_buttons.cancel')) {
                if (achbotMethodPolicyAdminTransition($db,$actor,$primary,$row,$update,null) && isset($e['prompt']))
                    achbotMethodPolicyAdminEmit(achbotMethodPolicyAdminDetail($db,$state,$e['method'],$now),$actor,$e['prompt']);
                return true;
            }
            if (\AchBot\Telegram\Conversation\homeRequested($update,$actor)) return false;
            if (!achbotMethodPolicyAdminPromptBound($e)) {
                // Do not interpret this text as an unseen form field.
                // Attempt only a user-triggered edit of the known card.
                if (!achbotMethodPolicyAdminRender($db,$actor,$row,$state,$now,$editors,null,$update->update_id))
                    sendMessage(achbotMessage('method_policy.prompt_unconfirmed'),null,'HTML',$actor);
                return true;
            }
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
            'audience_empty_group','payment_policy_empty_group'=>achbotMessage('payment.promotions.empty_group_error'),
            'promotion_user_ids'=>achbotMessage('payment.promotions.ids_invalid'),
            'audience_ids'=>achbotMessage('payment.promotions.selection_not_empty'),
            'promotion_integer','audience_integer'=>achbotMessage('payment.promotions.input_number_error'),
            'settings_document_capacity','payment_policy_settings_capacity','payment_policy_editor_capacity'=>achbotMessage('method_policy.capacity'),
            'payment_policy_settings_unavailable','payment_policy_migration_required'=>achbotMessage('method_policy.unavailable'),
            default=>achbotMessage('method_policy.invalid')
        };
        if ($cb) answerCallbackQuery((string)($GLOBALS['callbackId']??''),$label,true);
        else sendMessage($label,null,'HTML',$actor);
        return true;
    }
}
