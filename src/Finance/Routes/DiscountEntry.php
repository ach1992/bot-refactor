<?php
/** One current discount flow for the original owned checkout draft. */
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../../Purchase/CheckoutPresentation.php';
require_once __DIR__.'/../Discounts.php';
require_once __DIR__.'/../../Telegram/Conversation.php';

if (preg_match('/\A(dsc|dsr)_([A-Za-z0-9_-]{1,50})\z/D',(string)$data,$match)) {
    $actor=(int)$from_id;
    if (!\AchBot\Telegram\Conversation\source($update,$actor,true)) return null;
    $pay=achbotPayUxOwnedReference($connection,$match[2],$actor);
    $view=$pay?achbotCheckoutDraftView($connection,(int)$pay['id'],$actor,$botState):null;
    if ($view===null || $view['pay']['hash_id']!==$match[2] ||
        (int)($view['context']['discounts'][0]['base']??$view['pay']['price'])<=0) {
        alert(achbotMessage('payment.discounts.quote_changed'),true);
        return null;
    }
    $id=(int)$pay['id'];
    if ($match[1]==='dsr') {
        $fresh=achbotDiscountRemove($connection,$id,$actor,$botState,$match[2]);
        if (!$fresh) {alert(achbotMessage('payment.discounts.quote_changed'),true);return null;}
        achbotRenderCheckoutDraft($connection,$fresh,$botUrl,true);
        return null;
    }
    $event=$update->update_id??null;
    if (!is_int($event) || $event<=0) return null;
    $token=achbotServiceJson(['hash'=>$match[2],'update'=>$event,'opened_at'=>time()]);
    if (!\AchBot\Telegram\Conversation\transitionEditor($connection,$actor,$userInfo,
        'discountCheckout_'.$id,$token,update:$update)) return null;
    $prompt=sendMessage(achbotMessage('legacy_messages.insert_discount_code'),$cancelKey,'HTML');
    if (\AchBot\Telegram\Conversation\acknowledgedMessage($prompt,$actor)!==null)
        try {delMessage();}catch(Throwable $ignored) {}
    return null;
}
if (preg_match('/\AdiscountCheckout_([1-9][0-9]*)\z/D',(string)($userInfo['step']??''),$match) &&
    isset($update->message->text) && !isset($update->callback_query) &&
    $text!==achbotMessage('legacy_buttons.cancel')) {
    $id=(int)$match[1];$actor=(int)$from_id;
    if (!\AchBot\Telegram\Conversation\source($update,$actor,false)) return null;
    $token=json_decode((string)($userInfo['temp']??''),true);
    $hash=$token['hash']??null;
    if (\AchBot\Telegram\Conversation\editorOpeningGeneration($userInfo)===null) return null;
    if (!is_string($hash) || !preg_match('/\A[A-Za-z0-9_-]{1,50}\z/D',$hash)) return null;
    $result=achbotDiscountApplyCode($connection,$id,$text,$actor,$botState,$userInfo,$hash,$update);
    $reason=$result['reason'];
    if ($reason==='stale_editor') return null;
    if ($reason==='unconfirmed') {
        sendMessage(achbotMessage('bot.bootstrap.unavailable'),null,'HTML');
        return null;
    }
    $unit=achbotMessage('labels.currency_toman_suffix');
    $discountText=$result['success']?number_format($result['discount_value']).$unit:'';
    $notice=match($reason) {
        'applied'=>strtr(achbotMessage('legacy_messages.valid_discount_code'),['AMOUNT'=>$discountText]),
        'discount_not_found'=>achbotMessage('legacy_messages.discount_not_found'),
        'discount_not_for_user'=>achbotMessage('legacy_messages.discount_not_for_user'),
        'discount_not_for_service'=>achbotMessage('legacy_messages.discount_not_for_service'),
        'discount_min_price'=>strtr(achbotMessage('legacy_messages.discount_min_price'),
            ['MINPRICE'=>number_format($result['minimum']).$unit]),
        'discount_user_limit'=>achbotMessage('legacy_messages.discount_user_limit'),
        'discount_no_monetary_method'=>achbotMessage('payment.discounts.no_monetary_method'),
        default=>achbotMessage('legacy_messages.not_valid_discount_code'),
    };
    \AchBot\Telegram\Conversation\removeReplyKeyboard($notice);
    if ($result['view']!==null)
        achbotRenderCheckoutDraft($connection,$result['view'],$botUrl,true,$reason==='discount_no_monetary_method');
    return null;
}
