<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Finance/CheckoutAdmission.php';
require_once __DIR__.'/../Admin/InstanceContent.php';
require_once __DIR__.'/../Telegram/Conversation.php';

/** Shared payment rows for every current checkout. Only established
 * mode-specific labels and navigation differ; eligibility is decided once
 * by CheckoutAdmission. No transport or monetary effect is owned here. */
function achbotCheckoutPaymentKeyboard(string $mode,string $hash,int $amount,array $methods,string $botUrl): array {
    if (!in_array($mode,['standard','custom','renew','day','volume','topup'],true)) throw new InvalidArgumentException('checkout_mode_invalid');
    if ($amount===0 && $mode!=='topup') {
        $label=match($mode) {
            'standard','custom'=>achbotMessage('purchase.select_plan.button.8719396e1e'),
            'renew'=>achbotMessage('renewal.free_confirmation.renew'),
            'day'=>achbotMessage('renewal.free_confirmation.day'),
            'volume'=>achbotMessage('renewal.free_confirmation.volume')
        };
        return [[['text'=>$label,'callback_data'=>'pw_'.$hash]]];
    }
    if ($amount<=0) return [];
    $keyboard=[];
    if (in_array('bank_transfer',$methods,true))
        $keyboard[]=[['text'=>achbotMessage('legacy_buttons.cart_to_cart'),'callback_data'=>'pm_b_'.$hash]];
    if (in_array('gift_card',$methods,true))
        $keyboard[]=[['text'=>achbotMessage('legacy_buttons.gift_card'),
            'callback_data'=>'pm_g_'.$hash]];
    if (in_array('manual_usdt',$methods,true) || in_array('manual_trx',$methods,true)) {
        $label=achbotMessage('purchase.catalogue.button.e729457ba2');
        $keyboard[]=[['text'=>$label,'callback_data'=>'mcm_'.$hash]];
    }
    foreach (['nowpayments'=>achbotMessage('legacy_buttons.now_payment_gateway'),
        'zarinpal'=>achbotMessage('legacy_buttons.zarinpal_gateway'),
        'nextpay'=>achbotMessage('legacy_buttons.nextpay_gateway')] as $method=>$label) {
        if (!in_array($method,$methods,true)) continue;
        $url=achbotPayUxHostedLink($method,$hash,$botUrl);
        if ($url!==null) $keyboard[]=[['text'=>$label,'url'=>$url]];
    }
    if ($mode!=='topup' && in_array('wallet',$methods,true)) {
        $label=achbotMessage('legacy_buttons.pay_with_wallet');
        $keyboard[]=[['text'=>$label,'callback_data'=>'pw_'.$hash]];
    }
    return $keyboard;
}

/** Delete only an exact registered, unadmitted bot-owned selector.
 * A tombstone is written only after a definite deletion/missing result.
 * An ambiguous response never authorizes sending a second card. */
function achbotCheckoutDeleteSelector(mysqli $db,array $ref): bool {
    $id=(int)$ref['pay_row_id'];$actor=(int)$ref['chat_id'];$message=(int)$ref['message_id'];
    $fresh=achbotPayUxRef($db,$id,$actor,$message);
    if (!$fresh || (int)$fresh['id']!==(int)$ref['id'] ||
        $fresh['purpose']!=='selector' || $fresh['retired_reason']!==null ||
        !achbotPayUxDraftWithoutEvidence($db,$id,$actor)) return false;
    try {$reply=delMessage($message,$actor);} catch (Throwable $ignored) {$reply=null;}
    $outcome=\AchBot\Telegram\Response\deliveryOutcome($reply);
    $deleted=$outcome['result']==='acknowledged' && !array_key_exists('error_code',(array)$reply) && ($reply->result??null)===true;
    $missing=$outcome['result']==='rejected' && $outcome['code']===400 &&
        str_contains(strtolower((string)($reply->description??'')),'message to delete not found');
    return ($deleted || $missing) && achbotPayUxRetire($db,$ref,'quote_replaced');
}

/** Prefer an exact current selector edit for callback navigation. A
 * committed successful typed coupon input instead appends its new card
 * after the keyboard-removal notice. Both modes use the same ownership,
 * retirement, replacement-ACK and payment-lease boundary. */
function achbotCheckoutPublishSelector(mysqli $db,array $pay,string $body,string $keys,?int $preferred,bool $appendAfterInput=false): bool {
    $id=(int)$pay['id'];$actor=(int)$pay['user_id'];$hash=(string)$pay['hash_id'];
    try {
        return achbotPayUxWithLease($db,$id,static function() use ($db,$id,$actor,$hash,$body,$keys,$preferred,$appendAfterInput): bool {
            $current=achbotProviderRow($db,'SELECT * FROM pays WHERE id=? AND user_id=?','ii',[$id,$actor]);
            if (!$current || !hash_equals((string)$current['hash_id'],$hash) ||
                !achbotPayUxCurrentDraft($current) || !achbotPayUxUnclaimedDraftUsable($db,$current) ||
                achbotPayUxReceiptCancelled($db,$id) || !achbotPayUxDraftWithoutEvidence($db,$id,$actor)) {
                achbotPayUxSyncMessages($db,$id);
                return false;
            }
            // A replacement whose send acknowledgement is unknown owns the
            // next publication until an exact current callback recovers it.
            if (achbotPayUxSelectorReplacementPending($db,$id,$actor)) return false;
            $digest=achbotPayUxProjectionDigest('text',$body,$keys);
            $q=achbotProviderStatement($db,"SELECT * FROM payment_message_refs
                WHERE pay_row_id=? AND chat_id=? AND purpose='selector' AND retired_reason IS NULL
                ORDER BY (message_id=?) DESC,(synced_digest<=>?) DESC,updated_at DESC,id DESC",
                'iiis',[$id,$actor,$preferred??0,$digest]);
            $refs=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
            if ($preferred!==null && (!$refs || (int)$refs[0]['message_id']!==$preferred)) return false;
            $message=null;$retired=[];
            // Exhaust proven registered targets before any non-idempotent send.
            // An ambiguous edit/delete stops the walk; the same exact target
            // remains available for a later explicit recovery.
            foreach ($refs as $target) {
                if ($appendAfterInput) {
                    // The old selector sits above the customer's typed
                    // input and success notice. Retire every exact old
                    // target before a single new send, never lose an
                    // admitted projection or infer deletion from silence.
                    if (!achbotCheckoutDeleteSelector($db,$target)) return false;
                    $retired[(int)$target['id']]=true;
                    continue;
                }
                $mid=(int)$target['message_id'];
                // Persist the exact attempted target before transport, without
                // claiming an acknowledgement. If its edit ACK is lost, a
                // later stale click prefers retrying it over switching cards.
                $touch=achbotProviderStatement($db,"UPDATE payment_message_refs
                    SET updated_at=NOW(6) WHERE id=? AND purpose='selector' AND retired_reason IS NULL",
                    'i',[(int)$target['id']]);$touch->close();
                try {$response=editText($mid,$body,$keys,'HTML',$actor);} catch (Throwable $ignored) {$response=null;}
                if (achbotPayUxEditAccepted($response,$actor,$mid)) {$message=$mid;break;}
                $failure=\AchBot\Telegram\Response\editTargetFailure($response);
                if ($failure==='followup_edit_target_missing') {
                    if (!achbotPayUxRetire($db,$target,'message_missing')) return false;
                } elseif ($failure==='followup_edit_target_uneditable') {
                    if (!achbotCheckoutDeleteSelector($db,$target)) return false;
                } else return false;
                $retired[(int)$target['id']]=true;
            }
            if ($message===null) {
                if (!achbotPayUxDraftWithoutEvidence($db,$id,$actor)) {achbotPayUxSyncMessages($db,$id);return false;}
                if (!achbotPayUxClaimSelectorReplacement($db,$id,$actor)) return false;
                try {$sent=sendMessage($body,$keys,'HTML',$actor);} catch (Throwable $ignored) {$sent=null;}
                $outcome=\AchBot\Telegram\Response\messageDeliveryOutcome($sent,(string)$actor);
                $message=$outcome['ack']['message_id']??null;
                if ($message===null) {
                    // Only definite nonapplication permits a later deliberate
                    // attempt. Lost/contradictory ACKs retain the durable claim.
                    if ($outcome['result']==='rejected')
                        achbotPayUxClearSelectorReplacement($db,$id,$actor);
                    return false;
                }
                if (!achbotPayUxRegister($db,$id,$actor,$message,'selector')) return false;
            }
            if (!achbotPayUxSelectorPublished($db,$id,$actor,$message,$body,$keys)) return false;
            // The acknowledged current card is canonical. Never refresh a
            // failed redundant old target just because it was clicked later.
            foreach ($refs as $ref) {
                if ((int)$ref['message_id']===$message || isset($retired[(int)$ref['id']])) continue;
                if (!achbotCheckoutDeleteSelector($db,$ref))
                    achbotDiagnosticEvent('achbot.finance.checkout_selector_cleanup_deferred',
                        ['pay_id'=>$id,'actor_id'=>$actor,'operational_ref'=>'selector:'.(int)$ref['id'],'reason'=>'checkout_selector_cleanup_unconfirmed'],'warning');
            }
            return true;
        },false);
    } catch (Throwable $error) {
        achbotDiagnosticEvent('achbot.finance.checkout_selector_deferred',
            ['pay_id'=>$id,'actor_id'=>$actor]+achbotDiagnosticLocalFailure($error),'warning');
        return false;
    }
}

function achbotRenderCheckoutDraft(mysqli $db,array $view,string $botUrl,bool $offerDiscount,bool $discountRejectionAlreadyShown=false,?int $preferredSelector=null,bool $appendAfterInput=false): bool {
    $pay=$view['pay'];$q=$view['quote'];$plan=$view['plan'];$mode=$view['mode'];
    if (achbotPayUxReceiptCancelled($db,(int)$pay['id'])) return false;

    $hash_id=$pay['hash_id'];$actor=(int)$pay['user_id'];$amount=(int)$pay['price'];
    $renew=$mode==='renew';$addon=in_array($mode,['day','volume'],true);
    $price=$amount===0?($renew?achbotMessage('labels.free_price'):achbotMessage('labels.free_price')):
        number_format($amount).($renew?achbotMessage('labels.currency_toman_suffix'):achbotMessage('purchase.catalogue.text.bfb7221456'));
    $methods=$view['payment_methods'];
    $keyboard=achbotCheckoutPaymentKeyboard($mode,$hash_id,$amount,$methods,$botUrl);
    $noMethod=$amount>0 && !$keyboard;
    $discount=$view['context']['discounts'][0]??null;
    $campaign=$view['context']['campaign']??null;
    if ($discount!==null) {
        $keyboard[]=[
            ['text'=>achbotMessage('payment.discounts.change_code'),'callback_data'=>'dsc_'.$hash_id],
            ['text'=>achbotMessage('payment.discounts.remove_code'),'callback_data'=>'dsr_'.$hash_id]
        ];
    } elseif (($offerDiscount || $noMethod || $discountRejectionAlreadyShown) && $amount>0 && ($campaign===null || ($campaign['terms']['config']['stack']??false)===true))
        $keyboard[]=[['text'=>achbotMessage('purchase.catalogue.button.05c3a1e3f4'),'callback_data'=>'dsc_'.$hash_id]];
    if ($mode==='standard') {
        $buyType=(int)$pay['agent_bought']===1?((int)$pay['agent_count']>0?'much':'one'):'none';
        $back='selectCategory'.$view['context']['category_id'].'_'.$q['server_id'].'_'.$buyType;
        $keyboard[]=[['text'=>achbotMessage('legacy_buttons.back_to_main'),'callback_data'=>$back]];
    } else {
        $keyboard[]=[['text'=>achbotMessage('legacy_buttons.cancel'),'callback_data'=>'dc_'.$hash_id]];
    }
    $notice=achbotMessage('payment.discounts.no_monetary_method');
    if ($renew) $msg=$amount===0?achbotMessage('renewal.free_confirmation.prompt'):
        (achbotMessageHtml('renewal.renewal_checkout.message.24ae8c4399',['amount'=>number_format($amount)]) . ($noMethod && !$discountRejectionAlreadyShown?"\n\n".$notice:''));
    elseif ($addon) $msg=$amount===0?achbotMessage('renewal.free_confirmation.prompt'):
        achbotMessageHtml('renewal.extensions.amount',['amount'=>number_format($amount)])."\n\n".
        achbotMessage($noMethod?'payment.no_available_method':'payment.select_method');
    else {
        // Catalog titles and descriptions are literal stored data, not HTML
        // templates. Preserve the separately authored instance note and
        // replace tokens in one pass (never re-expand a dynamic value).
        $safe=static fn($v)=>htmlspecialchars((string)$v,ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');
        $values=['PLAN-NAME'=>$safe($view['category']['title'].' '.$plan['title']),
            'DESCRIPTION'=>$safe($plan['descr']),'PRICE'=>$price];
        $template=achbotMessage('legacy_messages.buy_subscription_detail');
        if ($mode==='standard' && (int)$pay['agent_count']>0) {
            $template=achbotMessage('legacy_messages.buy_much_subscription_detail');
            $values['ACCOUNT-COUNT']=(string)$q['quantity'];
            $values['TOTAL-PRICE']=$price;
            $values['PRICE']=number_format($amount/$q['quantity']).achbotMessage('labels.currency_toman_suffix');
        } elseif ($mode==='custom') {
            $values['VOLUME']=(string)$q['volume'];$values['DAYS']=(string)$q['days'];
        }
        $msg=rtrim(strtr($template,$values))."\n\n".
            achbotInstanceMessage((array)($GLOBALS['botState']??[]),'purchase_note',$actor);
    }
    if ($campaign!==null) {
        $msg.="\n\n".achbotMessageHtml('payment.discounts.campaign_summary',[
            'name'=>$campaign['terms']['title'],'base'=>number_format($campaign['base']),
            'saving'=>number_format($campaign['saving']),'final'=>number_format($campaign['base']-$campaign['saving'])]);
        if ($campaign['volume']>$campaign['base_volume'])
            $msg.="\n".achbotMessageHtml('payment.discounts.campaign_volume',[
                'base'=>$campaign['base_volume'],'bonus'=>$campaign['volume']-$campaign['base_volume'],'total'=>$campaign['volume']]);
        if ($campaign['days']>$campaign['base_days'])
            $msg.="\n".achbotMessageHtml('payment.discounts.campaign_days',[
                'base'=>$campaign['base_days'],'bonus'=>$campaign['days']-$campaign['base_days'],'total'=>$campaign['days']]);
    }
    if ($discount!==null) $msg.="\n\n".achbotMessageHtml('payment.discounts.quote_summary',[
        'base'=>number_format($discount['base']),'saving'=>number_format($discount['saving']),'final'=>number_format($amount)]);
    if ($noMethod && !$renew && !$addon && !$discountRejectionAlreadyShown) $msg.="\n\n".$notice;
    return achbotCheckoutPublishSelector($db,$pay,$msg,json_encode(['inline_keyboard'=>$keyboard]),$preferredSelector,$appendAfterInput);
}

function achbotRenderNewCheckoutDraft(mysqli $db,int $id,int $actor,array $states,string $botUrl): bool {
    $view=achbotCheckoutDraftView($db,$id,$actor,$states);
    if ($view===null) return false;
    return achbotRenderCheckoutDraft($db,$view,$botUrl,true);
}
