<?php
/** The only automatic-gateway exception screen and its direct callbacks.
 * No separate review journal or recovery workbench is loaded here.
 */
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404); exit;
}
require_once __DIR__.'/../../Admin/Access.php';
require_once __DIR__.'/../../Telegram/Conversation.php';
require_once __DIR__.'/../../../messages/loader.php';

require_once __DIR__.'/../AttentionMessages.php';
require_once __DIR__.'/../../Presentation/AdminRich.php';
use AchBot\Presentation\AdminRich as Rich;

// One current service operation and its immutable delivery/followup packets.
require_once __DIR__.'/../CheckoutRoutes.php';
require_once __DIR__.'/../GatewayReview.php';
require_once __DIR__.'/../ServiceDelivery.php';
require_once __DIR__.'/../FollowupAttempts.php';

require_once __DIR__.'/../../Services/Resolution.php';
if (str_starts_with((string)($data??''),'attentionService')) {
    require __DIR__.'/ServiceAttention.php';
    return;
}

// Explicit private evidence retrieval uses the same durable receipt journal.
if (preg_match('/^attentionReceipt_([1-9][0-9]{0,17})$/D',(string)($data??''),$receiptAction)) {
    $actor=(int)$from_id;$payId=(int)$receiptAction[1];
    require_once __DIR__.'/../../Telegram/Conversation.php';
    require_once __DIR__.'/../ReceiptNotices.php';
    $source=\AchBot\Telegram\Conversation\source($update??null,$actor,true);
    $updateId=$update->update_id??null;
    if (!$source || (int)($message_id??0)!==$source->message_id ||
        ($update->callback_query->data??null)!==$data ||
        !is_int($updateId) || $updateId<=0 ||
        !achbotAdminCanFor($connection,$actor,(int)$admin,'payments')) {
        answerCallbackQuery($callbackId,achbotMessage('automatic_gateway_review.denied'),true);return;
    }
    $intent=achbotReceiptRequestView($connection,$payId,$actor,$updateId,$source->message_id);
    if ($intent===null) {
        answerCallbackQuery($callbackId,achbotMessage('automatic_gateway_review.unavailable'),true);return;
    }
    answerCallbackQuery($callbackId);
    achbotFollowupDispatchOne($connection,$intent);
    return;
}

$reviewAction=[];
if (preg_match('/^attentionDelivery([CS])_([1-9][0-9]{0,17})_([1-9][0-9]{0,8})(?:_([a-f0-9]{20}))?$/D',
    (string)($data??''),$reviewAction)) {
    if (!achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'payments') ||
        (int)($chat_id??0)!==(int)$from_id) {
        answerCallbackQuery($callbackId,achbotMessage('automatic_gateway_review.denied'),true);return;
    }
    $id=(int)$reviewAction[2];$part=(int)$reviewAction[3];$actor=(int)$from_id;
    try {
        $d=achbotProviderRow($connection,'SELECT * FROM payment_delivery_intents WHERE id=?','i',[$id]);
        $p=achbotProviderRow($connection,'SELECT * FROM payment_delivery_parts WHERE intent_id=? AND part_no=?','ii',[$id,$part]);
        $opId=(int)($d['service_operation_id']??0);
        if (!$d || !$p)
            throw new RuntimeException('delivery_review_stale');
        $back='attentionInbox';
        if ($opId>0) {
            if (!achbotServiceAttentionCaseOpen($connection,$opId))
                throw new RuntimeException('delivery_review_stale');
            $payId=$opId;$back='attentionService_'.$opId;
        } else {
            $e=achbotProviderRow($connection,"SELECT source_ref FROM service_effects
                WHERE id=? AND source_kind IN ('free_trial','admin_bulk') AND state='local_recorded'",
                'i',[(int)$d['effect_id']]);
            if (!$e) throw new RuntimeException('delivery_review_stale');
            $payId=$e['source_ref'];
        }
        $token=achbotDeliveryPartRedriveToken($d,$p,$actor);
        $rows=[];
        if ($reviewAction[1]==='C' && !isset($reviewAction[4])) {
            $body=achbotMessageHtml('automatic_gateway_review.redrive_confirm',[
                'user'=>$d['user_id'],'payment'=>$payId,'ordinal'=>$d['ordinal'].'.'.$part]);
            $callback='attentionDeliveryS_'.$id.'_'.$part.'_'.$token;
            if (strlen($callback)>64) throw new RuntimeException('delivery_callback_limit');
            $rows[]=[['text'=>achbotMessage('automatic_gateway_review.redrive_send'),'callback_data'=>$callback]];
        } elseif ($reviewAction[1]==='S' && hash_equals($token,(string)($reviewAction[4]??''))) {
            answerCallbackQuery($callbackId,achbotMessage('automatic_gateway_review.checking'));
            $status=achbotServiceDeliveryDispatch($connection,$id,$actor,$part,$token);
            $body=achbotMessage(match($status) {
                'acknowledged'=>'automatic_gateway_review.redrive_ack',
                'unknown'=>'automatic_gateway_review.redrive_unknown',
                'busy'=>'automatic_gateway_review.redrive_busy',
                default=>'automatic_gateway_review.redrive_stale',
            });
        } else throw new RuntimeException('delivery_review_stale');
        $rows[]=[['text'=>achbotMessage('automatic_gateway_review.redrive_cancel'),'callback_data'=>$back]];
        $keys=json_encode(['inline_keyboard'=>$rows],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
        \AchBot\Telegram\Conversation\replaceTransient($actor,(int)$message_id,$body,$keys);
        if ($reviewAction[1]==='C') answerCallbackQuery($callbackId);
    } catch (Throwable $e) {
        answerCallbackQuery($callbackId,achbotMessage('automatic_gateway_review.redrive_unavailable'),true);
    }
    return;
}

$reviewAction=[];
if (preg_match('/^attentionReport([CS])_([1-9][0-9]{0,17})(?:_([a-f0-9]{20}))?$/D',
    (string)($data??''),$reviewAction)) {
    if (!achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'payments') ||
        (int)($chat_id??0)!==(int)$from_id) {
        answerCallbackQuery($callbackId,achbotMessage('automatic_gateway_review.denied'),true);return;
    }
    $id=(int)$reviewAction[2];$actor=(int)$from_id;
    try {
        $r=achbotProviderRow($connection,'SELECT * FROM payment_followup_intents WHERE id=?','i',[$id]);
        $receiptId=(int)($r['pay_row_id']??0);
        $operationId=(int)($r['service_operation_id']??0);
        $walletId=(int)($r['wallet_entry_id']??0);
        if (!$r) throw new RuntimeException('followup_review_stale');
        if ($operationId>0) {
            if (!achbotServiceAttentionCaseOpen($connection,$operationId))
                throw new RuntimeException('followup_review_stale');
            if ($receiptId>0 && ($r['stage']!=='referral_reward' ||
                !achbotProviderRow($connection,'SELECT id FROM payment_attempts WHERE pay_row_id=? AND service_operation_id=?',
                    'ii',[$receiptId,$operationId])))
                throw new RuntimeException('followup_review_source');
            $back='attentionService_'.$operationId;$payId=$operationId;
        } elseif ($receiptId>0 && achbotGatewayAttentionCaseOpen($connection,$receiptId)) {
            $back='attentionCase_'.$receiptId;$payId=$receiptId;
        } elseif ($walletId>0 && $r['stage']==='wallet_movement' && $receiptId===0 && $operationId===0) {
            $back='attentionInbox';$payId='W'.$walletId;
        } elseif (is_string($r['operational_ref']??null) && $receiptId===0 && $operationId===0 && $walletId===0 &&
            achbotFollowupJournaled($r)) {
            $back='attentionInbox';$payId=$r['operational_ref'];
        } else throw new RuntimeException('followup_review_stale');
        $customerNotice=$r['stage']==='operational_customer_notice';
        $token=achbotFollowupRedriveToken($r,$actor);$rows=[];
        if ($reviewAction[1]==='C' && !isset($reviewAction[3])) {
            $body=$customerNotice?achbotMessageHtml('automatic_gateway_review.redrive_confirm',[
                'user'=>$r['recipient'],'payment'=>$payId,'ordinal'=>1]):
                achbotMessageHtml('automatic_gateway_review.wallet_report_confirm',['payment'=>$payId]);
            $rows[]=[['text'=>$customerNotice?achbotMessage('automatic_gateway_review.redrive_send'):
                achbotMessage('automatic_gateway_review.wallet_report_send'),
                'callback_data'=>'attentionReportS_'.$id.'_'.$token]];
        } elseif ($reviewAction[1]==='S' && hash_equals($token,(string)($reviewAction[3]??''))) {
            answerCallbackQuery($callbackId,achbotMessage('automatic_gateway_review.checking'));
            $status=achbotFollowupDispatchOne($connection,$id,$actor,$token);
            $body=$customerNotice?achbotMessage(match($status) {
                'acknowledged'=>'automatic_gateway_review.redrive_ack',
                'unknown'=>'automatic_gateway_review.redrive_unknown',
                'busy'=>'automatic_gateway_review.redrive_busy',
                default=>'automatic_gateway_review.redrive_stale',
            }):achbotMessage(match($status) {
                'acknowledged'=>'automatic_gateway_review.wallet_report_ack',
                'unknown'=>'automatic_gateway_review.wallet_report_unknown',
                'busy'=>'automatic_gateway_review.redrive_busy',
                'skipped'=>'automatic_gateway_review.redrive_stale',
                default=>'automatic_gateway_review.wallet_report_hold',
            });
        } else throw new RuntimeException('followup_review_stale');
        $rows[]=[['text'=>achbotMessage('automatic_gateway_review.redrive_cancel'),'callback_data'=>$back]];
        $keys=json_encode(['inline_keyboard'=>$rows],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
        \AchBot\Telegram\Conversation\replaceTransient($actor,(int)$message_id,$body,$keys);
        if ($reviewAction[1]==='C') answerCallbackQuery($callbackId);
    } catch (Throwable $e) {
        answerCallbackQuery($callbackId,achbotMessage('automatic_gateway_review.redrive_unavailable'),true);
    }
    return;
}

if (preg_match('/^attention(?:Inbox(?:_[1-9][0-9]{0,17})?|(?:Open)?Case_[1-9][0-9]{0,17})$/D',
    (string)($data??''))===1) {
    require_once __DIR__.'/../PaymentLifecycle.php';
    require_once __DIR__.'/../GatewayReview.php';
    require_once __DIR__.'/../ApiPayments.php';

    if (!achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'payments') ||
        (int)($chat_id??0)!==(int)$from_id) {
        answerCallbackQuery($callbackId,achbotMessage('automatic_gateway_review.denied'),true);
        return;
    }

    // An old unpaid checkout is not itself an exception. Admission uses
    // original provider evidence or a previously started unresolved effect;
    // elapsed time alone never creates a staff action.
    $scope=achbotGatewayAttentionScope($connection);
    $inbox=[];$case=[];
    $isInbox=preg_match('/^attentionInbox(?:_([1-9][0-9]{0,17}))?$/D',
        (string)$data,$inbox)===1;
    $isCase=preg_match('/^attention(?:Open)?Case_([1-9][0-9]{0,17})$/D',
        (string)$data,$case)===1;
    if (!$isInbox && !$isCase) return;

    // Opening a case from evidence is new navigation, not an edit fallback.
    // Exact original recorded receipts remain retained even if their
    // already-delivered button uses the ordinary case locator.
    $openEvidence=str_starts_with((string)$data,'attentionOpenCase_');
    if ($isCase && !$openEvidence) {
        require_once __DIR__.'/../ReceiptNotices.php';
        try {
            $original=achbotProviderRow($connection,'SELECT * FROM pays WHERE id=?','i',[(int)$case[1]]);
            if ($original) foreach (achbotReceiptMessageTargets($connection,$original) as $target)
                if ($target['chat_id']===(int)$from_id && $target['message_id']===(int)$message_id) {
                    $openEvidence=true;break;
                }
        } catch (Throwable $ignored) {$openEvidence=true;}
    }
    $labels=achbotAttentionProviderLabels();
    try {
        $rows=[];
        if ($isInbox) {
            $before=(int)($inbox[1]??0);
            $serviceScope=achbotServiceAttentionScope();
            $q=achbotProviderStatement($connection,"SELECT * FROM (
                SELECT p.id,p.user_id,p.price,COALESCE(a.provider,'wallet') AS provider,'receipt' AS source,p.id*5 AS case_cursor
                  FROM pays p LEFT JOIN payment_attempts a ON a.pay_row_id=p.id WHERE $scope
                UNION ALL
                SELECT o.id,o.userid,o.price_toman,o.kind,'service',o.id*5+1
                  FROM service_operations o WHERE $serviceScope
                UNION ALL
                SELECT f.id,w.userid,ABS(w.delta_toman),CONCAT('W',w.id),'wallet_report',f.id*5+2
                  FROM payment_followup_intents f JOIN wallet_entries w ON w.id=f.wallet_entry_id
                  WHERE f.stage='wallet_movement' AND f.state IN ('unknown','rejected')
                UNION ALL
                SELECT f.id,0,0,f.operational_ref,IF(f.stage='operational_customer_notice','operational_customer','operational_report'),f.id*5+3
                  FROM payment_followup_intents f
                  WHERE f.operational_ref IS NOT NULL AND f.state IN ('unknown','rejected')
                UNION ALL
                SELECT d.id,d.user_id,MIN(dp.part_no),e.source_ref,'nonpaid_delivery',d.id*5+4
                  FROM payment_delivery_intents d JOIN service_effects e ON e.id=d.effect_id
                  JOIN payment_delivery_parts dp ON dp.intent_id=d.id
                  WHERE d.service_operation_id IS NULL
                    AND e.source_kind IN ('free_trial','admin_bulk') AND e.state='local_recorded'
                    AND dp.state IN ('unknown','rejected')
                  GROUP BY d.id,d.user_id,e.source_ref
                ) AS cases WHERE (?=0 OR case_cursor<?) ORDER BY case_cursor DESC LIMIT 13",
                'ii',[$before,$before]);
            $items=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
            $more=count($items)>12;$items=array_slice($items,0,12);
            $kinds=['BUY'=>achbotMessage('labels.labels.payment_type.label.e6343571a4'),
                'RENEW'=>achbotMessage('labels.labels.payment_type.label.df1c62b99e'),
                'ADD_TIME'=>achbotMessage('automatic_gateway_review.days'),
                'ADD_VOLUME'=>achbotMessage('labels.labels.payment_type.label.160a34aa6d')];
            $facts=[];
            foreach ($items as $item) {
                if ($item['source']==='nonpaid_delivery') {
                    $facts[]=['—',(string)$item['user_id'],achbotMessage('automatic_gateway_review.redrive_action').' | '.$item['provider'],'#'.$item['id']];
                    $rows[]=[['text'=>achbotMessage('automatic_gateway_review.redrive_action').' | '.$item['provider'],
                        'callback_data'=>'attentionDeliveryC_'.(int)$item['id'].'_'.(int)$item['price']]];
                    continue;
                }
                $service=$item['source']==='service';
                if (in_array($item['source'],['operational_report','operational_customer'],true)) {
                    $facts[]=['—','—',achbotMessage($item['source']==='operational_customer'?
                        'automatic_gateway_review.redrive_action':'automatic_gateway_review.wallet_report_action').' | '.$item['provider'],'#'.$item['id']];
                    $rows[]=[['text'=>($item['source']==='operational_customer'?
                        achbotMessage('automatic_gateway_review.redrive_action'):
                        achbotMessage('automatic_gateway_review.wallet_report_action')).' | '.$item['provider'],
                        'callback_data'=>'attentionReportC_'.(int)$item['id']]];
                    continue;
                }
                $walletReport=$item['source']==='wallet_report';
                $kind=$walletReport?achbotMessage('operational_reports.wallet_report_case').' '.$item['provider']:($service?$kinds[$item['provider']]:
                    ($labels[$item['provider']]??$item['provider']));
                $facts[]=[number_format((int)$item['price']),(string)$item['user_id'],$kind,'#'.$item['id']];
                $label=($service?'⚙️ ':'💳 ').number_format((int)$item['price']).' '.
                    achbotMessage('labels.currency_toman').' | '.(int)$item['user_id'].' | '.$kind;
                $rows[]=[['text'=>$label,'callback_data'=>($walletReport?'attentionReportC_':($service?'attentionService_':'attentionCase_')).(int)$item['id']]];
            }
            if ($more && $items) $rows[]=[['text'=>achbotMessage('automatic_gateway_review.older'),
                'callback_data'=>'attentionInbox_'.(int)end($items)['case_cursor']]];
            if ($before>0) $rows[]=[['text'=>achbotMessage('automatic_gateway_review.newest'),
                'callback_data'=>'attentionInbox']];
            $rows[]=[['text'=>achbotMessage('labels.back_to_admin'),
                'callback_data'=>'managePanel']];
            $body=achbotMessage('automatic_gateway_review.title');
            if (!$items) $body.="\n".achbotMessage('automatic_gateway_review.empty');
            else $body=Rich\document([Rich\heading($body,1),
                Rich\table([Rich\label('amount'),Rich\label('customer_id'),Rich\label('type'),Rich\label('id')],$facts),
                Rich\paragraph(Rich\label('case_table_note'))]);
        } else {
            $payId=(int)$case[1];
            answerCallbackQuery($callbackId);
            achbotAttentionOpenCase($connection,$payId,(int)$from_id,(int)$message_id,$openEvidence);
            return;
        }
        answerCallbackQuery($callbackId);
        \AchBot\Telegram\Conversation\replaceTransient((int)$from_id,(int)$message_id,$body,inlineKeyboard($rows));
    } catch (Throwable $error) {
        $cause=$error->getPrevious()??$error;
        error_log('achbot_automatic_gateway_inbox_unavailable class='.get_class($error).
            ' code='.(int)$error->getCode().' cause='.get_class($cause).
            ' cause_code='.(int)$cause->getCode());
        answerCallbackQuery($callbackId,achbotMessage('automatic_gateway_review.unavailable'),true);
    }
    return;
}


// Same original financial effect, with one-shot provider-attempt claim.
$gatewayAction=[];
if (preg_match('/^gatewayReview_([ARV])_([1-9][0-9]{0,17})$/D',
    (string)($data??''),$gatewayAction)===1) {
    if (!achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'payments') ||
        (int)($chat_id??0)!==(int)$from_id) {
        answerCallbackQuery($callbackId,achbotMessage('automatic_gateway_review.denied'),true);
        return;
    }
    $recovery=$gatewayAction[1]==='V';
    require_once __DIR__.'/../PaymentLifecycle.php';
    require_once __DIR__.'/../GatewayReview.php';
    $mode=$gatewayAction[1]==='A'?'approve':'reject';
    $attempt=(int)$gatewayAction[2];
    $keys=json_encode(['inline_keyboard'=>[[[
        'text'=>achbotMessage('automatic_gateway_review.back_list'),
        'callback_data'=>'attentionInbox',
    ]]]],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
    try {
        answerCallbackQuery($callbackId,achbotMessage('automatic_gateway_review.checking'));
        $result=$recovery
            ?achbotGatewayReviewRecover($connection,(int)$from_id,$attempt,(int)$admin)
            :achbotGatewayReviewCommit($connection,(int)$from_id,$attempt,$mode,(int)$admin);
        $status=(string)($result['status']??'unavailable');
        $text=match($status) {
            'wallet_credited','service_pending','completed','delivery_unconfirmed','resolved_refunded','resolved_closed'=>achbotCheckoutReceiptOutcomeText($status),
            'rejected'=>achbotMessage('automatic_gateway_review.status_rejected'),
            'busy'=>achbotMessage('automatic_gateway_review.status_busy'),
            'unknown'=>achbotMessage('automatic_gateway_review.status_unknown'),
            'stale'=>achbotMessage('automatic_gateway_review.status_stale'),
            'denied'=>achbotMessage('automatic_gateway_review.denied'),
            'unsupported'=>achbotMessage('automatic_gateway_review.status_unsupported'),
            default=>achbotMessage('automatic_gateway_review.status_unavailable'),
        };
        $original=achbotProviderRow($connection,'SELECT pay_row_id FROM payment_attempts WHERE id=?','i',[$attempt]);
        if ($original && achbotAttentionDecisionHandled($connection,(int)$original['pay_row_id'],(int)$from_id,(int)$message_id)) return;
        $body=achbotMessageHtml('automatic_gateway_review.result',['result'=>$text]);
        \AchBot\Telegram\Conversation\replaceTransient((int)$from_id,(int)$message_id,$body,$keys);
    } catch(Throwable $error) {
        error_log('achbot_gateway_review_callback_error class='.get_class($error));
        $body=achbotMessage('automatic_gateway_review.unavailable');
        try {
            $ref=achbotAttentionTarget($connection,(int)$from_id,(int)$message_id);
            if ($ref && $ref['purpose']==='attention') return;
            \AchBot\Telegram\Conversation\replaceTransient((int)$from_id,(int)$message_id,$body,$keys);
        } catch(Throwable $ignored) {}
    }
    return;
}
