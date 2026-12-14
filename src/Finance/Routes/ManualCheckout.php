<?php
/** Shared current manual checkout selection, receipt prompt and evidence route.
 * Runs after the same registration/membership/Home gates as purchase. */
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../ManualCheckoutPresentation.php';

$action=(string)($data??'');
$receiptStep=(string)($userInfo['step']??'');
$receipt=achbotReceiptStep($receiptStep);
$reserved=preg_match('/\A(?:pm_|mc_|mcm_|rs_|rv_|rcg_|rc_|dc_)/D',$action)===1;
if ($reserved) {
    $source=\AchBot\Telegram\Conversation\source($update??null,(int)$from_id,true);
    if (!$source || $source->message_id!==(int)$message_id ||
        ($update->callback_query->data??null)!==$action) return;
}
// Bind a newly sent prompt to its opening generation, including the
// uncertain send-ACK case. Legacy installed buttons below still require
// their exact acknowledged current message ID.
if (preg_match('/\Arcg_([a-f0-9]{16})\z/D',$action,$generation)) {
    if (!$receipt || !hash_equals($receipt['generation'],$generation[1])) return;
    $actor=(int)$from_id;$message=(int)$message_id;
    if ($receipt['prompt']>0 ? $receipt['prompt']!==$message :
        !\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$message)) return;
    try {
        $pay=achbotPayUxOwnedReference($connection,$receipt['hash'],$actor);
        if ($pay) achbotReceiptCancel($connection,(int)$pay['id'],$actor,$userInfo,$update,null,$message);
    } catch (Throwable $error) {
        error_log('achbot_receipt_cancel_generation_deferred actor='.$actor.' class='.get_class($error));
        alert(achbotMessage('payment.checkout.alert.1a885aaca4'),true);
    }
    return;
}
if (preg_match('/\A(pm_([bg])|rs|rv|rc|dc)_([A-Za-z0-9_-]{1,50})\z/D',$action,$manual)) {
    $actor=(int)$from_id;$hash=$manual[3];
    try {
        $recovery=$manual[1]==='rv';
        if ($recovery && !preg_match('/\A[1-9][0-9]{0,18}\z/D',$hash)) return;
        $pay=$recovery?achbotProviderRow($connection,"SELECT p.* FROM pays p JOIN payment_message_refs r ON r.pay_row_id=p.id
            WHERE r.id=? AND r.chat_id=? AND p.user_id=? AND r.purpose IN ('cancelled','cancel_keys')",
            'iii',[(int)$hash,$actor,$actor]):
            achbotProviderRow($connection,'SELECT * FROM pays WHERE hash_id=? AND user_id=?','si',[$hash,$actor]);
        if (!$pay) {alert(achbotMessage('payment.checkout.alert.d06bc731eb'),true);return;}
        if (!$recovery && achbotPayUxWithLease($connection,(int)$pay['id'],
            static fn()=>achbotPayUxCancelledDraftCallback($connection,(int)$pay['id'],$actor,(int)$message_id,$hash,$update),false)) {
            alert(achbotMessage('payment.checkout.draft_cancelled'),true);return;
        }
        if (in_array($manual[1],['rs','rv'],true)) {
            achbotPayUxWithLease($connection,(int)$pay['id'],static function() use ($connection,$pay,$actor,$message_id,$update,$receiptStep,$recovery,$hash): void {
                $marker=achbotPayUxReceiptCancellation($connection,(int)$pay['id']);
                $cancelled=$marker!==null;
                if ($cancelled!==$recovery || ($recovery && $marker!==(int)$hash)) {
                    // A previously issued button may still exist in Telegram
                    // after a refused/unknown cleanup; it can never reopen.
                    if ($cancelled && !$recovery) {
                        $old=achbotPayUxRef($connection,(int)$pay['id'],$actor,(int)$message_id);
                        if (!$old && \AchBot\Telegram\Conversation\verifiedCallback($update,$actor,(int)$message_id))
                            bot('editMessageReplyMarkup',['chat_id'=>$actor,'message_id'=>(int)$message_id,'reply_markup'=>inlineKeyboard([])]);
                        else achbotPayUxSyncMessages($connection,(int)$pay['id']);
                    }
                    answerCallbackQuery((string)($GLOBALS['callbackId']??''));
                    return;
                }
                $ref=$recovery?achbotPayUxRef($connection,(int)$pay['id'],$actor,(int)$message_id):
                    achbotPayUxRecoveryRef($connection,(int)$pay['id'],$actor,(int)$message_id,$update);
                // A lost recovery-menu ACK may be recovered ONLY from the
                // authenticated new button tied to the current cancel marker.
                if ($recovery && !$ref && \AchBot\Telegram\Conversation\verifiedCallback($update,$actor,(int)$message_id) &&
                    achbotPayUxRegister($connection,(int)$pay['id'],$actor,(int)$message_id,'recovery'))
                    $ref=achbotPayUxRef($connection,(int)$pay['id'],$actor,(int)$message_id);
                if ($recovery && $ref && $ref['purpose']==='recover_edit' && $ref['retired_reason']===null &&
                    \AchBot\Telegram\Conversation\verifiedCallback($update,$actor,(int)$message_id)) {
                    $s=achbotProviderStatement($connection,"UPDATE payment_message_refs SET purpose='recovery',synced_digest=NULL
                        WHERE id=? AND purpose='recover_edit' AND retired_reason IS NULL",'i',[(int)$ref['id']]);$s->close();
                    $ref=achbotPayUxRef($connection,(int)$pay['id'],$actor,(int)$message_id);
                }
                if (!$ref || $ref['retired_reason']!==null ||
                    !in_array($ref['purpose'],$recovery?['recovery']:['invoice','status','receipt'],true)) return;
                if ($recovery) {
                    // A previous-payment review is deliberate. It cannot
                    // replace an unrelated active editor; the current marker
                    // records each consumed authenticated recovery update.
                    $previous=achbotReceiptStep($receiptStep);
                    if (!in_array($receiptStep,['','none'],true) && ($previous['hash']??null)!==$pay['hash_id']) return;
                    $event=$update->update_id??null;
                    if (!is_int($event) || !achbotPayUxClaimRecoveryRequest($connection,$marker,$event)) return;
                }
                achbotReceiptOpenPrompt($connection,$pay,$actor,$receiptStep,$update);
            });
        } elseif ($manual[1]==='rc') {
            // Only this exact current prompt owns cancellation.
            if ($receipt===null || $receipt['hash']!==$hash ||
                $receipt['prompt']!==(int)$message_id) return;
            achbotReceiptCancel($connection,(int)$pay['id'],$actor,$userInfo,$update);
        } elseif ($manual[1]==='dc') {
            // Retire before the transport, under the same lease as Cron.
            // Even an unknown edit response cannot let Cron rewrite Home.
            $done=achbotPayUxWithLease($connection,(int)$pay['id'],static function() use ($connection,$pay,$actor,$message_id,$update,$receipt,$receiptStep,$hash): bool {
                $ref=achbotPayUxSelectorRef($connection,(int)$pay['id'],$actor,(int)$message_id,$update);
                if (!$ref || !achbotPayUxCancelDraft($connection,$ref,$hash)) return false;
                $body=achbotMessage('legacy_messages.operation_canceled')."\n\n".achbotCurrentMessage('reached_main_menu');
                $presented=\AchBot\Telegram\Conversation\replaceTransient($actor,(int)$message_id,$body,getMainKeys(),
                    \AchBot\Telegram\Conversation\verifiedCallback($update,$actor,(int)$message_id));
                if (($receipt['hash']??null)===$hash && achbotReceiptStepChange($connection,$actor,$receiptStep,'none',$update) &&
                    $receipt['prompt']>0 && $receipt['prompt']!==(int)$message_id)
                    delMessage($receipt['prompt'],$actor);
                achbotPayUxSyncMessages($connection,(int)$pay['id']);
                if ($presented===null) alert(achbotMessage('payment.checkout.draft_cancelled'),true);
                else answerCallbackQuery((string)($GLOBALS['callbackId']??''));
                return true;
            },false);
            if (!$done) alert(achbotMessage('payment.checkout.alert.1a885aaca4'),true);
        } else {
            achbotManualPresentInvoice($connection,$pay,$actor,$manual[2]==='b'?'bank_transfer':'gift_card',null,(int)$message_id);
        }
    } catch (Throwable $error) {
        if ($error instanceof DomainException && $error->getMessage()==='checkout_phone_required') {
            require_once __DIR__.'/../PhoneCheckout.php';
            achbotPhoneRefreshByHash($connection,$actor,$hash??$hashId,(int)$message_id,$update);
            return;
        }
        if ($error instanceof DomainException && $error->getMessage()==='discount_wallet_topup_quote_changed') {
            alert(achbotMessage('wallet_promotion.topup_changed'),true);
            sendMessage(achbotMessage('wallet_promotion.topup_changed'),json_encode(['inline_keyboard'=>[[['text'=>achbotMessage('bot.bot.my_info.button.3d0ddff816'),'callback_data'=>'increaseMyWallet']]]],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE),'HTML');
            return;
        }
        if ($error instanceof DomainException && str_starts_with($error->getMessage(),'discount_')) {alert(achbotMessage('payment.discounts.quote_changed'),true);return;}
        achbotDiagnosticEvent('achbot.finance.manual_checkout_presentation_deferred',
            ['actor_id'=>$actor]+achbotDiagnosticLocalFailure($error),'warning');
        alert(achbotMessage('payment.checkout.alert.1a885aaca4'),true);
    }
    return;
}
$isMenu = preg_match('/^mcm_([A-Za-z0-9_-]{1,50})$/D', $action, $menuMatch) === 1;
$isPick = preg_match('/^mc_([bcet])_([A-Za-z0-9_-]{1,50})$/D', $action, $pickMatch) === 1;
if ($isMenu || $isPick) {
    $hashId = $isMenu ? $menuMatch[1] : $pickMatch[2];
    try {
        $actor=(int)$from_id;$messageId=(int)$message_id;
        $locator=achbotPayUxOwnedReference($connection,$hashId,$actor);
        if (!$locator) {
            answerCallbackQuery($callbackId,achbotMessage('manual_payment.manual_crypto.alert.d0d07ef447'),true);
            return;
        }
        $payId=(int)$locator['id'];
        $done=achbotPayUxWithLease($connection,$payId,static function() use ($connection,$payId,$actor,$messageId,$update,$isMenu,$hashId,$pickMatch,$callbackId): bool {
            if (achbotPayUxCancelledDraftCallback($connection,$payId,$actor,$messageId,$hashId,$update)) {
                answerCallbackQuery($callbackId,achbotMessage('payment.checkout.draft_cancelled'),true);return true;
            }
            $ref=achbotPayUxRef($connection,$payId,$actor,$messageId);
            if ($ref && $ref['retired_reason']===null && in_array($ref['purpose'],['invoice','status'],true)) {
                achbotPayUxSyncMessages($connection,$payId);
                answerCallbackQuery($callbackId);
                return true;
            }
            $ref=achbotPayUxSelectorRef($connection,$payId,$actor,$messageId,$update);
            if (!$ref) return false;
            $facts=achbotPayUxProjectionSource($connection,$payId);
            if (!$facts) return false;
            [$pay,$attempt]=$facts;
            if (!hash_equals($hashId,(string)$pay['hash_id'])) throw new DomainException('discount_quote_changed');
            if ($attempt!==null || (int)($pay['checkout_operation_id']??0)>0 ||
                achbotPayUxState($pay,$attempt)!=='awaiting_payment') {
                achbotPayUxSyncMessages($connection,$payId);
                answerCallbackQuery($callbackId);
                return true;
            }
            if (!achbotPayUxCurrentDraft($pay)) return false;
            $needed=[];
            $available=achbotCheckoutDraftPaymentOptions($connection,$payId,$actor,$needed);
            $options=achbotManualCryptoOptions($available);
            if (!$isMenu) {
                $option=$options[$pickMatch[1]]??null;
                if (!$option) {
                    answerCallbackQuery($callbackId,achbotMessage('manual_payment.manual_crypto.alert.93decba032'),true);
                    return true;
                }
                achbotManualPresentInvoice($connection,$pay,$actor,$option['provider'],$option['network'],$messageId);
                return true;
            }
            if (!$options) {
                answerCallbackQuery($callbackId,achbotMessage('manual_payment.manual_crypto.alert.26fc4467a8'),true);
                return true;
            }
            $keyboard=[];
            require_once __DIR__.'/../../Purchase/CheckoutPresentation.php';
            foreach ($options as $tag=>$option)
                $keyboard[]=[achbotPhoneCheckoutButton($tag,$hashId,(string)$GLOBALS['botUrl'],$needed)];
            $keyboard[]=[['text'=>achbotMessage('labels.home'),'callback_data'=>'dc_'.$hashId]];
            $body=achbotMessage('manual_payment.manual_crypto.message.d05b7cfc7d').
                achbotMessage('manual_payment.manual_crypto.text.0a49531de8').
                achbotMessage('manual_payment.manual_crypto.text.ee4ae4b0c7');
            if ($pay['type']==='INCREASE_WALLET') {
                require_once __DIR__.'/../WalletPromotions.php';
                $offers=achbotWalletTopupMethodOffersText($pay,$available,null,array_keys($options));
                if ($offers!=='') $body.="\n\n".$offers;
            } else {
                $offers=achbotServicePaymentOffersText($pay,$available,null,array_keys($options));
                if ($offers!=='') $body.="\n\n".$offers;
            }
            $keys=json_encode(['inline_keyboard'=>$keyboard],JSON_UNESCAPED_UNICODE);
            $result=achbotPayUxApplyProjection($connection,$ref,$body,$keys);
            if ($result==='retired' && !achbotPayUxSelectorReplacementPending($connection,$payId,$actor)) {
                $sent=sendMessage($body,$keys,'HTML',$actor);
                achbotPayUxTrackMessage($connection,$payId,$actor,$sent,'selector');
            }
            answerCallbackQuery($callbackId);
            return true;
        },false);
        if (!$done) answerCallbackQuery($callbackId,achbotMessage('manual_payment.manual_crypto.alert.d0d07ef447'),true);
        return;
    } catch (Throwable $error) {
        if ($error instanceof DomainException && $error->getMessage()==='checkout_phone_required') {
            require_once __DIR__.'/../PhoneCheckout.php';
            achbotPhoneRefreshByHash($connection,$actor,$hash??$hashId,(int)$message_id,$update);
            return;
        }
        if ($error instanceof DomainException && $error->getMessage()==='discount_wallet_topup_quote_changed') {
            answerCallbackQuery($callbackId,achbotMessage('wallet_promotion.topup_changed'),true);
            sendMessage(achbotMessage('wallet_promotion.topup_changed'),json_encode(['inline_keyboard'=>[[['text'=>achbotMessage('bot.bot.my_info.button.3d0ddff816'),'callback_data'=>'increaseMyWallet']]]],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE),'HTML');
            return;
        }
        if ($error instanceof DomainException && str_starts_with($error->getMessage(),'discount_')) {answerCallbackQuery($callbackId,achbotMessage('payment.discounts.quote_changed'),true);return;}
        answerCallbackQuery($callbackId, \achbotMessage('manual_payment.manual_crypto.alert.5216f25f85'), true);
        return;
    }
}

if ($reserved) return; // Malformed actions in this namespace cannot fall through.

// An unrelated callback or navigation input is never receipt evidence.
if ($receipt!==null && $action==='' &&
    (string)($text??'')!==achbotMessage('legacy_buttons.cancel') &&
    \AchBot\Telegram\Conversation\source($update??null,(int)$from_id,false)) {
    $pay=achbotProviderRow($connection,'SELECT * FROM pays WHERE hash_id=? AND user_id=?',
        'si',[$receipt['hash'],(int)$from_id]);
    if ($pay) achbotReceiptSubmit($connection,$pay,(int)$from_id,$userInfo,$receiptStep,$update);
    return;
}
return 1;
