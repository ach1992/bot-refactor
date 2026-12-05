<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Finance/CheckoutAdmission.php';
require_once __DIR__.'/../Admin/InstanceContent.php';
require_once __DIR__.'/../Telegram/Conversation.php';
require_once __DIR__.'/Core.php';

/** Compact UI coordinates for existing method/network routes. They contain
 * no amount or authorization; the selected original draft owns both. */
function achbotPhoneCheckoutChoice(string $tag): ?array {
    return match($tag) {
        'B'=>['method'=>'bank_transfer','network'=>null],
        'G'=>['method'=>'gift_card','network'=>null],
        'N'=>['method'=>'nowpayments','network'=>null],
        'Z'=>['method'=>'zarinpal','network'=>null],
        'P'=>['method'=>'nextpay','network'=>null],
        'W'=>['method'=>'wallet','network'=>null],
        'b'=>['method'=>'manual_usdt','network'=>'BEP20'],
        'c'=>['method'=>'manual_usdt','network'=>'TRC20'],
        'e'=>['method'=>'manual_usdt','network'=>'ERC20'],
        't'=>['method'=>'manual_trx','network'=>'TRON'],
        default=>null
    };
}
function achbotPhoneCheckoutButton(string $tag,string $hash,string $botUrl,array $needed): ?array {
    $choice=achbotPhoneCheckoutChoice($tag);
    if (!$choice) return null;
    $method=$choice['method'];
    $label=match($tag) {
        'B'=>achbotMessage('legacy_buttons.cart_to_cart'),
        'G'=>achbotMessage('legacy_buttons.gift_card'),
        'N'=>achbotMessage('legacy_buttons.now_payment_gateway'),
        'Z'=>achbotMessage('legacy_buttons.zarinpal_gateway'),
        'P'=>achbotMessage('legacy_buttons.nextpay_gateway'),
        'W'=>achbotMessage('legacy_buttons.pay_with_wallet'),
        default=>achbotManualCryptoOptions([$method=>[$choice['network']]])[$tag]['label']
    };
    if (isset($needed[$method]))
        return ['text'=>$label.achbotMessage('phone_assurance.required_suffix'),'callback_data'=>'pv_'.$tag.'_'.$hash];
    if (in_array($tag,['N','Z','P'],true)) {
        $url=achbotPayUxHostedLink($method,$hash,$botUrl);
        return $url===null?null:['text'=>$label,'url'=>$url];
    }
    $prefix=match($tag) {'B'=>'pm_b_','G'=>'pm_g_','W'=>'pw_',default=>'mc_'.$tag.'_'};
    return ['text'=>$label,'callback_data'=>$prefix.$hash];
}

/** Shared payment rows for every current checkout. Preserve OFF behavior
 * and every established route. Only an eligible, unsatisfied method gets
 * the authenticated step-up action; a resumed selection uses its original
 * payment button and requires a new explicit click, not contact-as-payment. */
function achbotCheckoutPaymentKeyboard(string $mode,string $hash,int $amount,array $methods,string $botUrl,array $needed=[],?string $selected=null): array {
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
    if ($selected!==null) {
        $choice=achbotPhoneCheckoutChoice($selected);
        if ($choice && in_array($choice['method'],$methods,true) &&
            !isset($needed[$choice['method']]) && ($mode!=='topup' || $selected!=='W')) {
            $button=achbotPhoneCheckoutButton($selected,$hash,$botUrl,$needed);
            if ($button!==null) return [[$button],[['text'=>achbotMessage('phone_assurance.back_methods'),'callback_data'=>'pv_back_'.$hash]]];
        }
    }
    $keyboard=[];
    foreach (['B','G'] as $tag)
        if (in_array(achbotPhoneCheckoutChoice($tag)['method'],$methods,true))
            $keyboard[]=[achbotPhoneCheckoutButton($tag,$hash,$botUrl,$needed)];
    $crypto=array_values(array_intersect(['manual_usdt','manual_trx'],$methods));
    if ($crypto) {
        $label=achbotMessage('purchase.catalogue.button.e729457ba2');
        if (!array_diff($crypto,array_keys($needed))) $label.=achbotMessage('phone_assurance.required_suffix');
        $keyboard[]=[['text'=>$label,'callback_data'=>'mcm_'.$hash]];
    }
    foreach (['N','Z','P','W'] as $tag) {
        if (($tag==='W' && $mode==='topup') || !in_array(achbotPhoneCheckoutChoice($tag)['method'],$methods,true)) continue;
        $button=achbotPhoneCheckoutButton($tag,$hash,$botUrl,$needed);
        if ($button!==null) $keyboard[]=[$button];
    }
    return $keyboard;
}

/** Publish a typed coupon replacement only after preserving its current
 * projection owner. Normal navigation still prefers an exact target edit. */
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
            $pending=achbotPayUxSelectorReplacementPending($db,$id,$actor);
            $digest=achbotPayUxProjectionDigest('text',$body,$keys);
            $q=achbotProviderStatement($db,"SELECT * FROM payment_message_refs
                WHERE pay_row_id=? AND chat_id=? AND purpose IN ('selector','replace_wait') AND retired_reason IS NULL
                ORDER BY (message_id=?) DESC,(synced_digest<=>?) DESC,updated_at DESC,id DESC",
                'iiis',[$id,$actor,$preferred??0,$digest]);
            $refs=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
            if ($preferred!==null && (!$refs || (int)$refs[0]['message_id']!==$preferred)) return false;
            $message=null;
            // For successful typed entry send the full new card FIRST.
            // Retain the old verified target(s) through any transport failure.
            // With an unresolved send, only an exact safe edit is permitted.
            $editOnly=$pending;
            if ($appendAfterInput && !$pending) {
                if (!$refs || !achbotPayUxClaimSelectorReplacement($db,$id,$actor)) return false;
                try {$sent=sendMessage($body,$keys,'HTML',$actor);} catch (Throwable $ignored) {$sent=null;}
                $outcome=\AchBot\Telegram\Response\messageDeliveryOutcome($sent,(string)$actor);
                $message=$outcome['ack']['message_id']??null;
                if ($message!==null) {
                    // A non-idempotent send must produce a distinct new ID.
                    foreach ($refs as $ref) if ((int)$ref['message_id']===$message) return false;
                    if (!achbotPayUxRegister($db,$id,$actor,$message,'selector') ||
                        !achbotPayUxSelectorPublished($db,$id,$actor,$message,$body,$keys)) return false;
                    achbotPayUxCleanupSelectors($db,$id,$actor,$message);
                    return true;
                }
                // Definitive nonapplication permits an exact old-card edit,
                // not another immediate send. Rate-limits keep that card
                // available for a later explicit recovery. Unknown ACK
                // leaves the claim intact and no last target is destroyed.
                if ($outcome['result']!=='rejected') return false;
                achbotPayUxClearSelectorReplacement($db,$id,$actor);
                if ($outcome['code']===429) return false;
                $editOnly=true;
            }
            foreach ($refs as $target) {
                $mid=(int)$target['message_id'];
                $touch=achbotProviderStatement($db,"UPDATE payment_message_refs
                    SET updated_at=NOW(6) WHERE id=? AND purpose IN ('selector','replace_wait') AND retired_reason IS NULL",
                    'i',[(int)$target['id']]);$touch->close();
                try {$response=editText($mid,$body,$keys,'HTML',$actor);} catch (Throwable $ignored) {$response=null;}
                if (achbotPayUxEditAccepted($response,$actor,$mid)) {$message=$mid;break;}
                $failure=\AchBot\Telegram\Response\editTargetFailure($response);
                if ($failure==='followup_edit_target_missing') {
                    if (!achbotPayUxRetire($db,$target,'message_missing')) return false;
                } elseif ($failure==='followup_edit_target_uneditable' && !$editOnly) {
                    if (!achbotCheckoutDeleteSelector($db,$target)) return false;
                } else return false;
            }
            if ($message===null) {
                if ($editOnly) return false;
                if (!achbotPayUxDraftWithoutEvidence($db,$id,$actor)) {achbotPayUxSyncMessages($db,$id);return false;}
                if (!achbotPayUxClaimSelectorReplacement($db,$id,$actor)) return false;
                try {$sent=sendMessage($body,$keys,'HTML',$actor);} catch (Throwable $ignored) {$sent=null;}
                $outcome=\AchBot\Telegram\Response\messageDeliveryOutcome($sent,(string)$actor);
                $message=$outcome['ack']['message_id']??null;
                if ($message===null) {
                    if ($outcome['result']==='rejected') achbotPayUxClearSelectorReplacement($db,$id,$actor);
                    return false;
                }
                if (!achbotPayUxRegister($db,$id,$actor,$message,'selector')) return false;
            }
            if (!achbotPayUxSelectorPublished($db,$id,$actor,$message,$body,$keys)) return false;
            achbotPayUxCleanupSelectors($db,$id,$actor,$message);
            return true;
        },false);
    } catch (Throwable $error) {
        achbotDiagnosticEvent('achbot.finance.checkout_selector_deferred',
            ['pay_id'=>$id,'actor_id'=>$actor]+achbotDiagnosticLocalFailure($error),'warning');
        return false;
    }
}

/** Render one commercial summary from the already checked original quote.
 * Price and final units have one authoritative display; per-source savings
 * are informational and never a second calculator or eligibility rule. */
function achbotCheckoutBenefitCard(array $view,bool $noMethod,bool $rejectionShown): string {
    $q=$view['quote'];$pay=$view['pay'];$ctx=$view['context'];$mode=$view['mode'];
    $campaign=$ctx['campaign']??null;$coupon=$ctx['discounts'][0]??null;
    $buy=in_array($mode,['standard','custom'],true);
    $title=match($mode) {
        'standard','custom'=>achbotMessage('payment.discounts.card_buy'),
        'renew'=>achbotMessage('payment.discounts.card_renew'),
        'volume'=>achbotMessage('payment.discounts.card_volume'),
        'day'=>achbotMessage('payment.discounts.card_day')
    };
    $title='<b>'.htmlspecialchars($title,ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8').'</b>';
    $plan=$view['plan'];$amount=(int)$pay['price'];
    $spec=[];
    if ($buy) $spec[]=achbotCatalogueContextHtml($view['server_title']??null,$view['category']['title']??null);
    $spec[]=achbotMessageHtml('payment.discounts.card_plan',['plan'=>$plan['title']]);
    if ($q['quantity']>1)
        $spec[]=achbotMessageHtml('payment.discounts.card_quantity',['count'=>$q['quantity']]);
    [$units,$gifts]=achbotPurchaseCardUnits(achbotPromotionOriginalQuoteUnits($q),$q,true);
    if ($units!=='') $spec[]=$units;
    $prices=[];$offers=[];
    $base=achbotPromotionBasePrice($ctx,$amount);
    if ($base!==$amount)
        $prices[]=achbotMessageHtml('purchase.catalogue.detail_base',['price'=>achbotPurchaseCardMoney($base)]);
    if ($campaign!==null) {
        $offerName=$campaign['terms']['config']['public_title']??achbotMessage('payment.discounts.public_offer');
        if ($campaign['saving']>0)
            $prices[]=achbotMessageHtml('payment.discounts.card_campaign',['name'=>$offerName,'saving'=>number_format($campaign['saving'])]);
        else
            $offers[]=achbotMessageHtml('purchase.catalogue.detail_offer',['name'=>$offerName]);
    }
    if ($coupon!==null) {
        $name=$coupon['terms']['config']['public_title']??null;
        $args=['code'=>$coupon['terms']['code']];
        if ($name!==null) $args['name']=$name;
        if ($coupon['saving']>0) {
            $args['saving']=number_format($coupon['saving']);
            $prices[]=achbotMessageHtml($name===null?'payment.discounts.card_coupon':'payment.discounts.card_coupon_named',$args);
        } else $offers[]=achbotMessageHtml($name===null?'payment.discounts.card_coupon_gift':'payment.discounts.card_coupon_gift_named',$args);
    }
    if ($q['quantity']>1) {
        $qty=$q['quantity'];
        $exact=$amount%$qty===0;
        $unit=$exact?achbotPurchaseCardMoney(intdiv($amount,$qty)):
            number_format($amount/$qty,2).achbotMessage('labels.currency_toman_suffix');
        $prices[]=achbotMessageHtml($exact?'payment.discounts.card_unit_price':'payment.discounts.card_average_price',['amount'=>$unit]);
    }
    $prices[]=achbotMessageHtml('payment.discounts.card_payable',['amount'=>achbotPurchaseCardMoney($amount)]);
    if ($gifts!=='') $offers[]=$gifts;
    $msg=achbotPurchaseCardSections([$title,implode("\n",$spec),implode("\n",$offers),implode("\n",$prices)]);
    $prompt=$amount===0?achbotMessage('payment.discounts.card_confirm'):
        ($noMethod?($rejectionShown?achbotMessage('payment.no_available_method'):achbotMessage('payment.discounts.no_monetary_method')):achbotMessage($buy?'payment.discounts.card_purchase_method':'payment.select_method'));
    if ($buy && (($campaign===null && $coupon===null) || (!$noMethod && $amount>0))) {
        $note=achbotInstanceMessage((array)($GLOBALS['botState']??[]),'purchase_note',(int)$pay['user_id']);
        if ($note!=='') $prompt.="\n\n".$note;
    }
    $description=achbotPurchaseCardDescription([
        $buy?(string)$plan['descr']:'',
        $campaign['terms']['config']['public_description']??'',
        $coupon['terms']['config']['public_description']??'',
    ],4096-\AchBot\Subscription\Presentation\textLength($msg."\n\n\n\n".$prompt));
    return achbotPurchaseCardSections([$msg,$description,$prompt]);
}

function achbotRenderCheckoutDraft(mysqli $db,array $view,string $botUrl,bool $offerDiscount,bool $discountRejectionAlreadyShown=false,?int $preferredSelector=null,bool $appendAfterInput=false,?string $selected=null): bool {
    $pay=$view['pay'];$q=$view['quote'];$plan=$view['plan'];$mode=$view['mode'];
    if (achbotPayUxReceiptCancelled($db,(int)$pay['id'])) return false;

    $hash_id=$pay['hash_id'];$actor=(int)$pay['user_id'];$amount=(int)$pay['price'];
    $renew=$mode==='renew';$addon=in_array($mode,['day','volume'],true);
    $methods=$view['payment_methods'];
    if ($selected!==null) {
        $choice=achbotPhoneCheckoutChoice($selected);
        if (!$choice || $amount<=0 || !in_array($choice['method'],$methods,true) || isset($view['phone_needed'][$choice['method']]) ||
            ($choice['network']!==null && !in_array($choice['network'],$view['payment_networks'][$choice['method']]??[],true))) $selected=null;
    }
    $keyboard=achbotCheckoutPaymentKeyboard($mode,$hash_id,$amount,$methods,$botUrl,$view['phone_needed']??[],$selected);
    $noMethod=$amount>0 && !$keyboard;
    $discount=$view['context']['discounts'][0]??null;
    $campaign=$view['context']['campaign']??null;
    if ($selected===null && $discount!==null) {
        $keyboard[]=[
            ['text'=>achbotMessage('payment.discounts.change_code'),'callback_data'=>'dsc_'.$hash_id],
            ['text'=>achbotMessage('payment.discounts.remove_code'),'callback_data'=>'dsr_'.$hash_id]
        ];
    } elseif ($selected===null && ($offerDiscount || $noMethod || $discountRejectionAlreadyShown) && ($campaign===null || ($campaign['terms']['config']['stack']??false)===true))
        $keyboard[]=[['text'=>achbotMessage('purchase.catalogue.button.05c3a1e3f4'),'callback_data'=>'dsc_'.$hash_id]];
    if ($selected===null && $mode==='standard') {
        $buyType=(int)$pay['agent_bought']===1?((int)$pay['agent_count']>0?'much':'one'):'none';
        $back='selectCategory'.$view['context']['category_id'].'_'.$q['server_id'].'_'.$buyType;
        $keyboard[]=[['text'=>achbotMessage('legacy_buttons.back_to_main'),'callback_data'=>$back]];
    } elseif ($selected===null) {
        $keyboard[]=[['text'=>achbotMessage('legacy_buttons.cancel'),'callback_data'=>'dc_'.$hash_id]];
    }
    $notice=achbotMessage('payment.discounts.no_monetary_method');
    if (!$renew && !$addon || $campaign!==null || $discount!==null) {
        if (!$renew && !$addon) {
            $service=achbotProviderRow($db,'SELECT title FROM server_info WHERE id=?','i',[(int)$q['server_id']]);
            $view['server_title']=$service['title']??null;
        }
        $msg=achbotCheckoutBenefitCard($view,$noMethod,$discountRejectionAlreadyShown);
    }
    elseif ($renew) $msg=$amount===0?achbotMessage('renewal.free_confirmation.prompt'):
        (achbotMessageHtml('renewal.renewal_checkout.message.24ae8c4399',['amount'=>number_format($amount)]) . ($noMethod && !$discountRejectionAlreadyShown?"\n\n".$notice:''));
    else $msg=$amount===0?achbotMessage('renewal.free_confirmation.prompt'):
        achbotMessageHtml('renewal.extensions.amount',['amount'=>number_format($amount)])."\n\n".
        achbotMessage($noMethod?'payment.no_available_method':'payment.select_method');
    return achbotCheckoutPublishSelector($db,$pay,$msg,json_encode(['inline_keyboard'=>$keyboard]),$preferredSelector,$appendAfterInput);
}

function achbotRenderNewCheckoutDraft(mysqli $db,int $id,int $actor,array $states,string $botUrl): bool {
    $view=achbotCheckoutDraftView($db,$id,$actor,$states);
    if ($view===null) return false;
    return achbotRenderCheckoutDraft($db,$view,$botUrl,true);
}
