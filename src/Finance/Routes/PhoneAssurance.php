<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
$phoneAction=(string)($data??'');$phoneStep=(string)($userInfo['step']??'');
$phoneActive=in_array($phoneStep,['phoneCheckout','phoneProfile'],true);
$phoneReserved=str_starts_with($phoneAction,'pv_') || $phoneAction==='phone_profile';
if (!$phoneActive && !$phoneReserved) return 1;
require_once __DIR__.'/../PhoneCheckout.php';
$phoneActor=(int)$from_id;
$phoneCallback=isset($update->callback_query);
$phoneFrame=\AchBot\Telegram\Conversation\source($update,$phoneActor,$phoneCallback);
if (!$phoneFrame) return;
try {
    $phoneEditor=$phoneActive?achbotPhoneEditor($userInfo):null;
    if ($phoneActive && !\AchBot\Telegram\Conversation\editorAcceptsUpdate($userInfo,$phoneActor,$update)) return;
    if (!$phoneCallback && $phoneActive) {
        $phoneCancel=in_array($phoneFrame->text??null,[achbotMessage('phone_assurance.back_methods'),achbotMessage('legacy_buttons.cancel')],true);
        if (!$phoneEditor) {
            if (\AchBot\Telegram\Conversation\transitionEditor($connection,$phoneActor,$userInfo,update:$update))
                \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('phone_assurance.changed'),$phoneActor);
            return;
        }
        if ($phoneStep==='phoneCheckout') {
            achbotPhoneConsumeCheckout($connection,$phoneActor,$userInfo,$phoneEditor,$update,$phoneCancel);
            return;
        }
        $raw=achbotPhoneOwnContact($update,$phoneActor);
        $canonical=$raw===null?null:achbotPhoneInternational($raw);
        if (!$phoneCancel && $canonical===null) {
            sendMessage(achbotMessage('phone_assurance.retry'),achbotPhoneReplyKeyboard(false),'HTML',$phoneActor);return;
        }
        $mutate=$phoneCancel?null:static fn($db,$row)=>achbotPhoneStoreLocked($db,$row,$canonical);
        if (!\AchBot\Telegram\Conversation\transitionEditor($connection,$phoneActor,$userInfo,'none',null,$mutate,$update)) return;
        \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage($phoneCancel?'legacy_messages.operation_canceled':'phone_assurance.profile_saved'),$phoneActor);
        sendMessage(achbotMessage('phone_assurance.profile_button'),json_encode(['inline_keyboard'=>[[['text'=>achbotMessage('legacy_buttons.back_button'),'callback_data'=>'myInfo']]]]),'HTML',$phoneActor);
        return;
    }
    if ($phoneCallback && $phoneActive) {
        // A fresh alternative click abandons only the transient contact
        // request; the original selector or receipt keeps its own owner.
        if (!\AchBot\Telegram\Conversation\verifiedCallback($update,$phoneActor,$phoneFrame->message_id)) return;
        if (!\AchBot\Telegram\Conversation\transitionEditor($connection,$phoneActor,$userInfo,update:$update)) return;
        $userInfo['step']='none';$userInfo['temp']=null;
        \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('legacy_messages.operation_canceled'),$phoneActor);
    }
    if ($phoneAction==='phone_profile') {
        if (!$phoneCallback || !\AchBot\Telegram\Conversation\verifiedCallback($update,$phoneActor,$phoneFrame->message_id) ||
            !is_int($update->update_id??null) || $update->update_id<=0) return;
        $e=json_encode(['update'=>$update->update_id,'opened_at'=>time()],JSON_THROW_ON_ERROR);
        if (\AchBot\Telegram\Conversation\transitionEditor($connection,$phoneActor,$userInfo,'phoneProfile',$e,update:$update)) {
            answerCallbackQuery((string)($GLOBALS['callbackId']??''));
            sendMessage(achbotMessage('phone_assurance.profile_prompt'),achbotPhoneReplyKeyboard(false),'HTML',$phoneActor);
        }
        return;
    }
    if ($phoneReserved) {
        if (preg_match('/\Apv_([A-Za-z0-9]+)_([A-Za-z0-9_-]{1,50})\z/D',$phoneAction,$m) &&
            ($m[1]==='back' || achbotPhoneCheckoutChoice($m[1])!==null))
            achbotPhoneOpenCheckout($connection,$phoneActor,$userInfo,$update,$m[2],$m[1]);
        return;
    }
    return 1;
} catch (Throwable $error) {
    if (!($error instanceof DomainException))
        achbotDiagnosticEvent('achbot.finance.phone_checkout_deferred',['actor_id'=>$phoneActor]+achbotDiagnosticLocalFailure($error),'warning');
    if ($phoneCallback) alert(achbotMessage('phone_assurance.changed'),true);
    return;
}
