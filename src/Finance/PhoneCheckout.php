<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Purchase/CheckoutPresentation.php';
require_once __DIR__.'/WalletStart.php';
require_once __DIR__.'/../Telegram/Conversation.php';

/** A pending purpose belongs to the current actor editor, not a contact
 * message or a user-controlled callback amount. */
function achbotPhoneEditor(array $row): ?array {
    $step=$row['step']??null;
    if (!in_array($step,['phoneCheckout','phoneProfile'],true)) return null;
    $e=json_decode((string)($row['temp']??''),true);
    if (!is_array($e) || !is_int($e['update']??null) || $e['update']<=0 ||
        !is_int($e['opened_at']??null) || $e['opened_at']<=0) return null;
    if ($step==='phoneCheckout' && (!is_int($e['pay']??null) || $e['pay']<=0 ||
        !is_int($e['selector']??null) || $e['selector']<=0 ||
        !is_string($e['tag']??null) || achbotPhoneCheckoutChoice($e['tag'])===null ||
        !is_string($e['quote']??null) || !preg_match('/\A[a-f0-9]{64}\z/D',$e['quote']) ||
        !is_string($e['policy']??null) || !preg_match('/\A[a-f0-9]{64}\z/D',$e['policy']))) return null;
    return $e;
}

function achbotPhoneReplyKeyboard(bool $checkout): string {
    return json_encode(['keyboard'=>[
        [['text'=>achbotMessage('phone_assurance.contact_button'),'request_contact'=>true]],
        [['text'=>achbotMessage($checkout?'phone_assurance.back_methods':'legacy_buttons.cancel')]]
    ],'resize_keyboard'=>true,'one_time_keyboard'=>true],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
}

/** Recheck the same eligible method, actual configured network, and
 * immutable quote under the current owner/pay/settings locks. No provider
 * calls or money movement. */
function achbotPhoneDraftStateLocked(mysqli $db,array $pay,int $actor,string $tag): array {
    $choice=achbotPhoneCheckoutChoice($tag);
    if (!$choice) throw new DomainException('phone_method_invalid');
    achbotCheckoutUnclaimedViewLocked($db,$pay,$actor);
    if (achbotPayUxReceiptCancelled($db,(int)$pay['id']))
        throw new DomainException('checkout_view_closed');
    $states=achbotPayUxCurrentStatesLocked($db)??[];
    $method=$choice['method'];
    $selected=achbotServicePaymentSelectLocked($db,$pay,$method,$choice['network']);
    $options=achbotCheckoutPaymentOptionsLocked($db,$actor,$pay['type'],(int)$selected['price']);
    if (!array_key_exists($method,$options) ||
        ($choice['network']!==null && !in_array($choice['network'],$options[$method],true)))
        throw new DomainException('checkout_method_unavailable');
    if ($pay['type']!=='INCREASE_WALLET') achbotCheckoutDraftViewLocked($db,$pay,$actor,$states);
    return achbotCheckoutPolicyPhoneState(achbotCheckoutPolicyDecisionLocked(
        $db,$actor,$pay['type'],(int)$selected['price'],$states,$method,time()));
}

/** Refresh only the original draft. If it was replaced in place by a
 * discount, show its CURRENT amount and buttons; if no longer unclaimed,
 * the original payment projector owns any issued/funded evidence. */
function achbotPhoneRefreshSelector(mysqli $db,int $actor,int $id,?int $preferred=null,?string $selected=null,bool $afterInput=false): bool {
    return achbotPayUxWithLease($db,$id,static function() use ($db,$actor,$id,$preferred,$selected,$afterInput): bool {
        $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=? AND user_id=?','ii',[$id,$actor]);
        if (!$pay) return false;
        $botUrl=(string)($GLOBALS['botUrl']??'');
        if ($pay['type']==='INCREASE_WALLET') {
            [$body,$keys]=achbotWalletTopupSelectorProjection($db,$pay,$botUrl,$selected);
            return achbotCheckoutPublishSelector($db,$pay,$body,json_encode(['inline_keyboard'=>$keys],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR),$preferred,$afterInput);
        }
        $view=achbotCheckoutDraftView($db,$id,$actor,(array)($GLOBALS['botState']??[]));
        if ($view===null) {achbotPayUxSyncMessages($db,$id);return false;}
        return achbotRenderCheckoutDraft($db,$view,$botUrl,true,false,$preferred,$afterInput,$selected);
    },false);
}

/** An ordinary button rendered before a policy change cannot be used as
 * step-up consent. Refresh with the current phone-specific action. */
function achbotPhoneRefreshByHash(mysqli $db,int $actor,string $hash,int $message,$update): void {
    $ref=achbotPayUxOwnedReference($db,$hash,$actor);
    if (!$ref) {alert(achbotMessage('phone_assurance.changed'),true);return;}
    $id=(int)$ref['id'];
    achbotPayUxWithLease($db,$id,static function() use($db,$actor,$message,$update,$id): void {
        if (!achbotPayUxSelectorRef($db,$id,$actor,$message,$update)) return;
        achbotPhoneRefreshSelector($db,$actor,$id,$message);
    });
    alert(achbotMessage('phone_assurance.changed'),true);
}

function achbotPhoneOpenCheckout(mysqli $db,int $actor,array $cached,$update,string $hash,string $tag): void {
    $frame=\AchBot\Telegram\Conversation\source($update,$actor,true);
    if (!$frame || !\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id) ||
        !is_int($update->update_id??null) || $update->update_id<=0) return;
    $locator=achbotPayUxOwnedReference($db,$hash,$actor);
    if (!$locator) {alert(achbotMessage('phone_assurance.changed'),true);return;}
    $id=(int)$locator['id'];$source=$frame->message_id;
    achbotPayUxWithLease($db,$id,static function() use($db,$actor,$cached,$update,$hash,$tag,$id,$source): void {
        if (!achbotPayUxSelectorRef($db,$id,$actor,$source,$update)) return;
        if ($tag==='back') {
            achbotPhoneRefreshSelector($db,$actor,$id,$source);
            answerCallbackQuery((string)($GLOBALS['callbackId']??''));
            return;
        }
        if (!$db->begin_transaction()) throw new RuntimeException('phone_checkout_begin');
        try {
            $row=\AchBot\Telegram\Conversation\lockEditor($db,$actor,$cached);
            if (!\AchBot\Telegram\Conversation\editorAcceptsUpdate($row,$actor,$update))
                throw new DomainException('conversation_editor_update_stale');
            $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=? AND user_id=? FOR UPDATE','ii',[$id,$actor]);
            if (!$pay || !hash_equals($hash,(string)$pay['hash_id'])) throw new DomainException('phone_quote_changed');
            $decision=achbotPhoneDraftStateLocked($db,$pay,$actor,$tag);
            if ($decision['status']!=='needed') {
                $db->rollback();
                achbotPhoneRefreshSelector($db,$actor,$id,$source);
                answerCallbackQuery((string)($GLOBALS['callbackId']??''));
                return;
            }
            $editor=['update'=>$update->update_id,'opened_at'=>time(),'pay'=>$id,'selector'=>$source,
                'tag'=>$tag,'quote'=>achbotCheckoutDraftFingerprint($pay),'policy'=>$decision['fingerprint']];
            \AchBot\Telegram\Conversation\writeEditorLocked($db,$row,'phoneCheckout',json_encode($editor,JSON_THROW_ON_ERROR),$update);
            if (!$db->commit()) throw new RuntimeException('phone_checkout_commit');
        } catch (Throwable $error) {$db->rollback();throw $error;}
        // The actor projection lease serializes prompt delivery with Home,
        // another opening and the consuming update. No row lock spans I/O.
        $method=achbotPhoneCheckoutChoice($tag)['method'];
        $label=achbotPayUxAudienceMethods()[$method];
        answerCallbackQuery((string)($GLOBALS['callbackId']??''));
        sendMessage(achbotMessageHtml($decision['mode']==='iran_mobile'?'phone_assurance.prompt_iran':'phone_assurance.prompt_any',['method'=>$label]),
            achbotPhoneReplyKeyboard(true),'HTML',$actor);
    });
}

/** Only the exact authenticated current-purpose transition can persist
 * provenance. Clear the editor on success/cancel or changed draft/policy,
 * not on a recoverable invalid contact. The contact NEVER invokes checkout. */
function achbotPhoneConsumeCheckout(mysqli $db,int $actor,array $cached,array $editor,$update,bool $cancel): void {
    $id=$editor['pay'];
    achbotPayUxWithLease($db,$id,static function()use($db,$actor,$cached,$editor,$update,$cancel,$id): void {
        if (!$db->begin_transaction()) throw new RuntimeException('phone_checkout_input_begin');
        $result='changed';
        try {
            $row=\AchBot\Telegram\Conversation\lockEditor($db,$actor,$cached);
            if (!\AchBot\Telegram\Conversation\editorAcceptsUpdate($row,$actor,$update))
                throw new DomainException('conversation_editor_update_stale');
            if ($cancel) $result='cancelled';
            else {
                $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=? AND user_id=? FOR UPDATE','ii',[$id,$actor]);
                if ($pay && hash_equals($editor['quote'],achbotCheckoutDraftFingerprint($pay))) {
                    try {$decision=achbotPhoneDraftStateLocked($db,$pay,$actor,$editor['tag']);}
                    catch (DomainException|InvalidArgumentException $changed) {$decision=null;}
                    if ($decision && $decision['status']==='needed' && hash_equals($editor['policy'],$decision['fingerprint'])) {
                        $raw=achbotPhoneOwnContact($update,$actor);
                        $phone=$raw===null?null:achbotPhoneInternational($raw);
                        if ($phone===null || !achbotPhoneSatisfiesMode($phone,$decision['mode'])) {
                            $result=$decision['mode']==='iran_mobile'?'retry_iran':'retry';
                            $db->rollback();
                            sendMessage(achbotMessage($result==='retry_iran'?'phone_assurance.retry_iran':'phone_assurance.retry'),achbotPhoneReplyKeyboard(true),'HTML',$actor);
                            return;
                        }
                        achbotPhoneStoreLocked($db,$row,$phone);
                        $result='confirmed';
                    }
                }
            }
            \AchBot\Telegram\Conversation\writeEditorLocked($db,$row,'none',null,$update);
            if (!$db->commit()) throw new RuntimeException('phone_checkout_input_commit');
        } catch (Throwable $error) {$db->rollback();throw $error;}
        $feedback=match($result) {
            'confirmed'=>achbotMessage('phone_assurance.confirmed'),
            'cancelled'=>achbotMessage('legacy_messages.operation_canceled'),
            default=>achbotMessage('phone_assurance.changed')
        };
        \AchBot\Telegram\Conversation\removeReplyKeyboard($feedback,$actor);
        // Prefer a newly acknowledged card after typed input, then retire
        // the old selector using the existing replacement protocol.
        $preferred=$editor['selector'];
        // A concurrently replaced selector is not a valid edit target. Reuse
        // the current owned selector rather than resurrecting an old card.
        $ref=achbotPayUxRef($db,$id,$actor,$preferred);
        if (!$ref || $ref['retired_reason']!==null || !in_array($ref['purpose'],['selector','replace_wait'],true)) $preferred=null;
        achbotPhoneRefreshSelector($db,$actor,$id,$preferred,$result==='confirmed'?$editor['tag']:null,$preferred!==null);
    });
}

function achbotPhoneProfileLine(array $row): string {
    $number=achbotPhoneMasked(is_string($row['phone']??null)?$row['phone']:null);
    if ($number===null) return achbotMessage('phone_assurance.status_none');
    return achbotMessageHtml('phone_assurance.profile_number',['number'=>$number,'status'=>
        achbotMessage(achbotPhoneIdentitySatisfies($row,'mobile')?'phone_assurance.status_verified':'phone_assurance.status_unknown')]);
}
