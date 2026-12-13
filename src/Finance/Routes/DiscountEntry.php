<?php
/** One current discount flow for the original owned checkout draft. */
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../../Purchase/CheckoutPresentation.php';
require_once __DIR__.'/../Discounts.php';
require_once __DIR__.'/../../Telegram/Conversation.php';

if (preg_match('/\A(dsc|dsr)_([A-Za-z0-9_-]{1,50})\z/D',(string)$data,$match)) {
    $actor=(int)$from_id;
    $frame=\AchBot\Telegram\Conversation\source($update,$actor,true);
    if (!$frame) return null;
    $message=$frame->message_id;
    $pay=achbotPayUxOwnedReference($connection,$match[2],$actor);
    if (!$pay || $pay['hash_id']!==$match[2]) {
        // A prior edit may have been lost after the new quote committed.
        // Refresh a known owned selector on an explicit click, without
        // interpreting the stale action as a monetary/discount mutation.
        alert(achbotMessage('payment.discounts.quote_changed'),true);
        $ref=achbotProviderRow($connection,"SELECT pay_row_id FROM payment_message_refs
            WHERE chat_id=? AND message_id=? AND purpose IN ('selector','replace_wait') AND retired_reason IS NULL",'ii',[$actor,$message]);
        if ($ref && \AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$message)) {
            $fresh=achbotCheckoutDraftView($connection,(int)$ref['pay_row_id'],$actor,$botState);
            if ($fresh) achbotRenderCheckoutDraft($connection,$fresh,$botUrl,true);
            else achbotPayUxSyncMessages($connection,(int)$ref['pay_row_id']);
        }
        return null;
    }
    $id=(int)$pay['id'];
    $handled=achbotPayUxWithLease($connection,$id,static function() use (
        $connection,$id,$actor,$message,$match,$botState,$botUrl,$update,$userInfo,$cancelKey): bool {
        if (achbotPayUxCancelledDraftCallback($connection,$id,$actor,$message,$match[2],$update)) {
            alert(achbotMessage('payment.checkout.draft_cancelled'),true);return true;
        }
        $view=achbotCheckoutDraftView($connection,$id,$actor,$botState);
        if ($view===null) {
            // A browser may have admitted the exact current quote before
            // this callback took the common lease. Recover its projection,
            // never reopen the coupon editor or delete any admitted target.
            $current=achbotProviderRow($connection,'SELECT hash_id FROM pays WHERE id=? AND user_id=?','ii',[$id,$actor]);
            if ($current && hash_equals($current['hash_id'],$match[2]) &&
                !achbotPayUxDraftWithoutEvidence($connection,$id,$actor)) {
                achbotPayUxSelectorRef($connection,$id,$actor,$message,$update);
                achbotPayUxSyncMessages($connection,$id);
            }
            return false;
        }
        if ($view['pay']['hash_id']!==$match[2]) return false;
        $ref=achbotPayUxSelectorRef($connection,$id,$actor,$message,$update);
        if (!$ref) return false;
        if ($match[1]==='dsr') {
            $fresh=achbotDiscountRemove($connection,$id,$actor,$botState,$match[2]);
            if (!$fresh) return false;
            return achbotRenderCheckoutDraft($connection,$fresh,$botUrl,true,false,$message);
        }
        $event=$update->update_id??null;
        if (!is_int($event) || $event<=0) return false;
        $token=achbotServiceJson(['hash'=>$match[2],'update'=>$event,'opened_at'=>time()]);
        if (!\AchBot\Telegram\Conversation\transitionEditor($connection,$actor,$userInfo,
            'discountCheckout_'.$id,$token,update:$update)) return false;
        // Opening an editor does not rotate or close this quote. Its
        // original selector is still the payment projection owner, not
        // disposable history. Keep it until the typed result preserves
        // or definitively retires/replaces it;
        // a saved browser link can otherwise admit a payment with no
        // editable target. The reply-keyboard prompt/notice is unchanged.
        sendMessage(achbotMessage('legacy_messages.insert_discount_code'),$cancelKey,'HTML');
        return true;
    },false);
    if (!$handled) alert(achbotMessage('payment.discounts.quote_changed'),true);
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
    $handled=achbotPayUxWithLease($connection,$id,static function() use (
        $connection,$id,$text,$actor,$botState,$userInfo,$hash,$update,$botUrl): bool {
        $result=achbotDiscountApplyCode($connection,$id,$text,$actor,$botState,$userInfo,$hash,$update);
        $reason=$result['reason'];
        if ($reason==='stale_editor') return true;
        if ($reason==='unconfirmed') return false;
        $unit=achbotMessage('labels.currency_toman_suffix');
        $discountText=$result['success']?number_format($result['discount_value']).$unit:'';
        $notice=match($reason) {
            'applied'=>!empty($result['conditional'])?achbotMessage('payment.discounts.code_method_offers_applied'):
                (($result['bonus_days']>0 || $result['bonus_volume']>0)?
                achbotMessage('payment.discounts.benefit_code_applied'):
                strtr(achbotMessage('legacy_messages.valid_discount_code'),['AMOUNT'=>$discountText])),
            'discount_not_found'=>achbotMessage('legacy_messages.discount_not_found'),
            'discount_not_for_user'=>achbotMessage('legacy_messages.discount_not_for_user'),
            'discount_not_for_service'=>achbotMessage('legacy_messages.discount_not_for_service'),
            'discount_min_price'=>strtr(achbotMessage('legacy_messages.discount_min_price'),
                ['MINPRICE'=>number_format($result['minimum']).$unit]),
            'discount_user_limit'=>achbotMessage('legacy_messages.discount_user_limit'),
            'discount_no_monetary_method'=>achbotMessage('payment.discounts.no_monetary_method'),
            'discount_campaign_incompatible'=>achbotMessage('payment.discounts.campaign_incompatible'),
            default=>achbotMessage('legacy_messages.not_valid_discount_code'),
        };
        \AchBot\Telegram\Conversation\removeReplyKeyboard($notice);
        if ($result['view']!==null && !achbotRenderCheckoutDraft($connection,$result['view'],$botUrl,true,
            $reason==='discount_no_monetary_method',appendAfterInput:$result['success']))
            achbotDiagnosticEvent('achbot.finance.checkout_selector_deferred',['pay_id'=>$id,'actor_id'=>$actor,'reason'=>'checkout_selector_unconfirmed'],'warning');
        return true;
    },false);
    if (!$handled) sendMessage(achbotMessage('bot.bootstrap.unavailable'),null,'HTML');
    return null;
}
