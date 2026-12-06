<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/GatewayReview.php';
require_once __DIR__.'/ApiPayments.php';
require_once __DIR__.'/PaymentMessages.php';
require_once __DIR__.'/../Services/Resolution.php';
require_once __DIR__.'/../Database/Lock.php';

function achbotAttentionProviderLabels(): array {
    return [
        'nowpayments'=>achbotMessage('automatic_gateway_review.provider_nowpayments'),
        'zarinpal'=>achbotMessage('automatic_gateway_review.provider_zarinpal'),
        'nextpay'=>achbotMessage('automatic_gateway_review.provider_nextpay'),
        'bank_transfer'=>achbotMessage('automatic_gateway_review.provider_bank_transfer'),
        'gift_card'=>achbotMessage('manual_payment.receipt_helpers.manual_label.text.3904ef0f3d'),
        'manual_usdt'=>achbotManualLabel('manual_usdt'),
        'manual_trx'=>achbotManualLabel('manual_trx'),
        'wallet'=>achbotMessage('labels.wallet'),
    ];
}

/** Render the same original case for initial navigation and later exact
 * staff-card convergence. Only an existing tracked card may retain a
 * closed case; the ordinary inbox still uses the current review scope. */
function achbotAttentionCaseView(mysqli $connection,int $payId,bool $retained=false): array {
    $scope=achbotGatewayAttentionScope($connection);
    $rows=[];
    /** Telegram's 4096-character text limit applies after HTML parsing.
     * Conservatively count UTF-16 units so astral emojis cannot overflow.
     */
    $gatewayTextLength=static function(string $html): int {
        $plain=html_entity_decode(strip_tags($html),ENT_QUOTES|ENT_HTML5,'UTF-8');
        $characters=preg_match_all('/./us',$plain);
        $astral=preg_match_all('/[\x{10000}-\x{10FFFF}]/u',$plain);
        return $characters===false || $astral===false
            ? PHP_INT_MAX : $characters+$astral;
    };

    /** Protect payment/provider/Native facts and buttons; fit only display-only
     * text (including a 5000-character legacy description) into the remainder.
     * Raw persisted facts remain unchanged for all subsequent validations.
     */
    $gatewayFitCase=static function(string $core,array $optional,string $footer) use ($gatewayTextLength): string {
        $notice="\n".achbotMessage('automatic_gateway_review.truncated');
        // Reserve a notice even when it turns out unnecessary. This keeps the
        // budget exact for both editMessageText and fallback sendMessage.
        $budget=4096-$gatewayTextLength($notice);
        if ($gatewayTextLength($core.$footer)>$budget)
            throw new RuntimeException('gateway_review_essential_text_over_limit');
        $added='';$trimmed=false;
        foreach ($optional as [$key,$param,$value]) {
            $value=(string)$value;
            if ($value==='') continue;
            $line=static fn(string $v): string =>
                "\n".achbotMessageHtml($key,[$param=>$v]);
            $complete=$line($value);
            if ($gatewayTextLength($core.$added.$complete.$footer)<=$budget) {
                $added.=$complete;
                continue;
            }
            $trimmed=true;
            $low=0;$high=mb_strlen($value,'UTF-8');
            while ($low<$high) {
                $mid=intdiv($low+$high+1,2);
                $partial=$line(mb_substr($value,0,$mid,'UTF-8').'…');
                if ($gatewayTextLength($core.$added.$partial.$footer)<=$budget)
                    $low=$mid;
                else $high=$mid-1;
            }
            if ($low>0)
                $added.=$line(mb_substr($value,0,$low,'UTF-8').'…');
        }
        $result=$core.$added.($trimmed?$notice:'').$footer;
        if ($gatewayTextLength($result)>4096)
            throw new RuntimeException('gateway_review_message_budget_invalid');
        return $result;
    };
    $labels=achbotAttentionProviderLabels();
    $safe=static fn($v) => htmlspecialchars(mb_substr((string)($v??''),0,180,'UTF-8'),
        ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');
    $q=$connection->prepare("SELECT p.id,p.user_id,p.hash_id,p.type,p.price,p.state,
        p.checkout_operation_id,p.plan_id,p.order_id,p.server_id,p.day,p.volume,p.description,\n                p.agent_count,p.request_date,p.approved_by,
        a.id AS attempt_id,COALESCE(a.provider,'wallet') AS provider,a.order_hash,a.provider_reference,
        a.payment_id,a.quote_amount,a.quote_currency,a.stage,a.provider_status,
        a.created_at,a.updated_at,a.last_checked_at,(".achbotGatewayAttentionReceiptScope().") AS financial_review
        FROM pays p LEFT JOIN payment_attempts a ON a.pay_row_id=p.id
        WHERE p.id=? AND ($scope OR ?=1) LIMIT 1");
    $keep=$retained?1:0;$q->bind_param('ii',$payId,$keep);$q->execute();
    $item=$q->get_result()->fetch_assoc();$q->close();
    if (!$item) return [achbotMessage('automatic_gateway_review.resolved'),
        [[['text'=>achbotMessage('automatic_gateway_review.back_list'),
            'callback_data'=>'attentionInbox']]],false];
    // Customer-facing display names are context, never authorization.
    $name='';
    $handle='';
    $q=$connection->prepare('SELECT name,username FROM users WHERE userid=? LIMIT 1');
    $uid=(int)$item['user_id'];$q->bind_param('i',$uid);$q->execute();
    $person=$q->get_result()->fetch_assoc();$q->close();
    if ($person) {
        $name=(string)($person['name']??'');
        $handle=(string)($person['username']??'');
    }
    // Recorded merchant observations, not new network verification.
    $latest=[];
    $q=$connection->prepare('SELECT payment_id,observed_status,received_at
        FROM payment_transactions WHERE attempt_id=? AND provider=?
        ORDER BY id DESC LIMIT 2');
    $attempt=(int)$item['attempt_id'];$provider=(string)$item['provider'];
    $q->bind_param('is',$attempt,$provider);$q->execute();
    $latest=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    $type=(string)$item['type'];
    $walletCase=(string)$item['provider']==='wallet';
    $subject=match(true) {
        $type==='BUY_SUB' => achbotMessage('labels.labels.payment_type.label.e6343571a4'),
        $type==='RENEW_ACCOUNT' =>
            achbotMessage('labels.labels.payment_type.label.df1c62b99e'),
        $type==='INCREASE_WALLET' => achbotMessage('automatic_gateway_review.wallet'),
        str_starts_with($type,'INCREASE_DAY_') =>
            achbotMessage('automatic_gateway_review.days'),
        str_starts_with($type,'INCREASE_VOLUME_') =>
            achbotMessage('labels.labels.payment_type.label.160a34aa6d'),
        default => $safe($type),
    };
    $orderId=(int)($item['order_id']??0);
    $orderName='';
    if ($orderId>0) {
        $q=$connection->prepare('SELECT remark FROM orders_list
            WHERE id=? AND userid=? LIMIT 1');
        $user=(int)$item['user_id'];
        $q->bind_param('ii',$orderId,$user);
        $q->execute();$r=$q->get_result()->fetch_assoc();$q->close();
        $orderName=(string)($r['remark']??'');
    }
    $planTitle='';
    if ((int)$item['plan_id']>0) {
        $q=$connection->prepare('SELECT title FROM server_plans WHERE id=? LIMIT 1');
        $pid=(int)$item['plan_id'];$q->bind_param('i',$pid);$q->execute();
        $r=$q->get_result()->fetch_assoc();$q->close();
        $planTitle=(string)($r['title']??'');
    }
    $opId=(int)$item['checkout_operation_id'];
    $operation=$opId>0?achbotProviderRow($connection,'SELECT * FROM service_operations WHERE id=?','i',[$opId]):null;
    $native=[];$nativeTotal=0;
    if ($operation && $type==='BUY_SUB') {
        $nativeTotal=(int)achbotProviderRow($connection,
            "SELECT COUNT(*) AS total FROM service_effects WHERE source_kind='service_operation' AND source_ref=?",
            's',[(string)$opId])['total'];
        $q=achbotProviderStatement($connection,"SELECT id,ordinal,state,operation_id,remote_username,target_server_id,order_id,provider_state
            FROM service_effects WHERE source_kind='service_operation' AND source_ref=? ORDER BY ordinal LIMIT 5",
            's',[(string)$opId]);
        $native=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    }
    $requested=(int)$item['request_date']>0
        ?(new DateTimeImmutable('@'.(int)$item['request_date']))
            ->setTimezone(new DateTimeZone('Asia/Tehran'))->format('Y-m-d H:i:s')
        : (string)$item['created_at'];
    $status=(string)($operation['failure_code']??$item['provider_status']??'');
    $optional=[
        ['automatic_gateway_review.plan','plan',$planTitle],
        ['automatic_gateway_review.name','name',$name],
        ['automatic_gateway_review.handle','handle',$handle],
        ['automatic_gateway_review.description','description',
            (string)($item['description']??'')],
    ];
    $terminal=in_array($item['state'],['paid','approved','auto_cart_approved','paid_with_wallet','declined'],true);
    $outcome=null;
    if ($terminal) {
        if ($item['state']==='declined') {
            $outcome=$item['stage']==='done' && $item['provider_status']==='operator_rejected' && (int)$item['approved_by']>0
                ?'rejected':'unknown';
        } else {
            $source=achbotPayUxProjectionSource($connection,$payId);
            $outcome=$source && empty($source[0]['projection_unknown'])
                ?($source[0]['projection_outcome']??'unknown'):'unknown';
        }
    }
    $title=$terminal?achbotMessageHtml('automatic_gateway_review.result',[
        'result'=>$outcome==='rejected'?achbotMessage('automatic_gateway_review.status_rejected'):
            achbotCheckoutReceiptOutcomeText($outcome??'unknown')]):
        achbotMessage('automatic_gateway_review.case_title');
    $body=$title.
        "\n\n<b>".achbotMessage('admin_rich.case_identity')."</b>\n".achbotMessageHtml('automatic_gateway_review.customer',['id'=>$item['user_id']]).
        "\n".achbotMessageHtml('automatic_gateway_review.amount',[
            'amount'=>number_format((int)$item['price'])]).
        "\n".achbotMessageHtml('automatic_gateway_review.gateway',[
            'provider'=>$labels[$item['provider']]??$item['provider']]).
        "\n".achbotMessageHtml('automatic_gateway_review.subject',['subject'=>$subject]).
        ($orderName!==''?"\n".achbotMessageHtml('automatic_gateway_review.username',
            ['username'=>$orderName]):'').
        ($orderId>0?"\n".achbotMessageHtml('automatic_gateway_review.order',
            ['id'=>$orderId]):'').
        (($type==='BUY_SUB' && (int)$item['agent_count']>1)
            ?"\n".achbotMessageHtml('automatic_gateway_review.quantity',
                ['quantity'=>$item['agent_count']]):'').
        ($type==='BUY_SUB'
            && (int)$item['day']>0?"\n".achbotMessageHtml(
                'automatic_gateway_review.duration',['days'=>$item['day']]):'').
        ($type==='BUY_SUB'
            && (int)$item['volume']>0?"\n".achbotMessageHtml(
                'automatic_gateway_review.quota',['gb'=>$item['volume']]):'').
        "\n".achbotMessageHtml('automatic_gateway_review.request_time',
            ['date'=>$requested]).
        ($walletCase?'':(
            "\n\n<b>".achbotMessage('admin_rich.case_provider')."</b>\n".achbotMessageHtml(
                in_array($item['provider'],['bank_transfer','gift_card'],true)
                    ?'automatic_gateway_review.api_quote'
                    :'automatic_gateway_review.merchant_quote',[
                'amount'=>$item['quote_amount'],'currency'=>$item['quote_currency']]).
            "\n".achbotMessageHtml('automatic_gateway_review.invoice',
                ['reference'=>$item['provider_reference']]).
            "\n".achbotMessageHtml('automatic_gateway_review.payment',
                ['reference'=>$item['payment_id']?:
                    achbotMessage('automatic_gateway_review.unknown')]))).
        "\n\n<b>".achbotMessage('admin_rich.case_status')."</b>\n".achbotMessageHtml('automatic_gateway_review.reference',
            ['hash'=>$item['hash_id']]).
        "\n".achbotMessageHtml('automatic_gateway_review.status',[
            'stage'=>$item['state'].' / '.($operation['stage']??$item['stage']??
                achbotMessage('automatic_gateway_review.unknown')),
            'status'=>$status!==''?$status:
                achbotMessage('automatic_gateway_review.unknown')]).
        "\n".achbotMessageHtml('automatic_gateway_review.updated',[
            'date'=>$item['updated_at']??$requested]);
    foreach ($latest as $observed) {
        $body.="\n".achbotMessageHtml('automatic_gateway_review.merchant_observation',[
            'payment'=>$observed['payment_id'],
            'status'=>$observed['observed_status'],
            'date'=>$observed['received_at']]);
    }
    $method=achbotCreditMethodDefinition((string)$item['provider']);
    $manualCase=isset($method['manual_quote']);
    $apiAttempt=$manualCase?achbotApiPaymentAttempt($connection,$payId):null;
    $manualPay=$manualCase?achbotApiPaymentRow($connection,$payId):null;
    $admitted=$manualPay && $apiAttempt && achbotManualAdmittedEvidence($manualPay,$apiAttempt)!==null;
    $apiCase=$manualCase && isset($method['api_checker']) && !empty($apiAttempt['evidence_profile']);
    if ($apiCase) {
        $item['evidence_state']=$apiAttempt['evidence_state']??null;
        $body.="\n".achbotMessageHtml('automatic_gateway_review.api_status',[
            'evidence'=>$item['evidence_state']?:achbotMessage('automatic_gateway_review.unknown'),
            'fulfillment'=>($operation['stage']??null)?:achbotMessage('automatic_gateway_review.unknown')]);
    }
    if ($type==='BUY_SUB') {
        $body.="\n".achbotMessageHtml('automatic_gateway_review.native_count',[
            'count'=>$nativeTotal]);
        foreach ($native as $effect) {
            $body.="\n".achbotMessageHtml('automatic_gateway_review.native_effect',[
                'id'=>$effect['id'],'ordinal'=>$effect['ordinal'],
                'username'=>$effect['remote_username']?:achbotMessage('automatic_gateway_review.unknown'),
                'state'=>$effect['state'],
                'provider_state'=>$effect['provider_state']?:achbotMessage('automatic_gateway_review.unknown'),
                'operation'=>$effect['operation_id'],
                'server'=>$effect['target_server_id'],
                'order'=>$effect['order_id']?:achbotMessage('automatic_gateway_review.unknown')]);
        }
        if ($nativeTotal>count($native))
            $body.="\n".achbotMessageHtml('automatic_gateway_review.native_more',[
                'remaining'=>$nativeTotal-count($native)]);
        if ($nativeTotal>0)
            $body.="\n".achbotMessage('automatic_gateway_review.native_errors');
    }
    $footer=$terminal?'':"\n\n".achbotMessage($walletCase
        ?'automatic_gateway_review.wallet_review_warning'
        :($apiCase?'automatic_gateway_review.api_warning'
          :($manualCase?'automatic_gateway_review.manual_warning'
                       :'automatic_gateway_review.warning')));
    $attempt=(int)$item['attempt_id'];
    $actions=[];$recover=false;
    if (!$manualCase && !$walletCase) {
        // Hosted human Approve/Reject keep their original eligibility
        // and the same one-shot settlement coordinator.
        if (achbotGatewayReviewEligible($connection,$attempt,'approve'))
            $actions[]=['text'=>achbotMessage('automatic_gateway_review.approve'),
                'callback_data'=>'gatewayReview_A_'.$attempt];
        if (achbotGatewayReviewEligible($connection,$attempt,'reject'))
            $actions[]=['text'=>achbotMessage('automatic_gateway_review.reject'),
                'callback_data'=>'gatewayReview_R_'.$attempt];
        if (isset($method['hosted']) && (int)$item['financial_review']===1 &&
            !empty($method['hosted']['child_transactions']?$item['payment_id']:$item['provider_reference']))
            $recover=['text'=>achbotMessage('automatic_gateway_review.recover'),
                'callback_data'=>'gatewayReview_V_'.$attempt];
    } elseif ($apiCase) {
        $item['attempt']=$apiAttempt;
        $proof=achbotPaymentEvidenceGetProof($connection,$payId);
        $eligible=achbotApiPaymentCanResume($connection,$item);
        $terminalDelivery=achbotApiPaymentTerminal($item) &&
            ($proof['mode']??null)==='settle';
        if ((!$terminal && $eligible) || ($terminalDelivery && !in_array($outcome,['completed','wallet_credited','resolved_refunded','resolved_closed'],true)))
            // A final payment/native effect only needs a delivery
            // status check. Do not promise to rerun an operation that
            // has already completed or has an UNKNOWN Telegram ACK.
            $recover=['text'=>achbotMessage($terminalDelivery
                ?'automatic_gateway_review.open_case'
                :'automatic_gateway_review.service_action'),
                'callback_data'=>'apiEvidenceResume_'.$payId];
    }
    if ($admitted && (int)$item['financial_review']===1 &&
        in_array($item['state'],['have_sent','service_superseded'],true) && $item['stage']==='review' &&
        (!$apiCase || !achbotPaymentEvidenceGetProof($connection,$payId))) {
        $actions[]=['text'=>achbotMessage('legacy_buttons.approve'),
            'callback_data'=>achbotManualApprovalCallbackData($item)];
        if (!achbotManualReceiptEvidenceOperationExists($connection,$attempt))
            $actions[]=['text'=>achbotMessage('legacy_buttons.decline'),'callback_data'=>'declineAction_'.$item['hash_id']];
    }
    if ($admitted && ((int)$item['financial_review']===1 || $retained)) {
        $rows[]=[['text'=>achbotMessage('automatic_gateway_review.view_receipt'),
            'callback_data'=>'attentionReceipt_'.$payId]];
    }
    if ($actions) $rows[]=$actions;
    if ($recover) $rows[]=[$recover];
    if ($opId>0 && achbotServiceAttentionCaseOpen($connection,$opId))
        $rows[]=[['text'=>achbotMessage('automatic_gateway_review.service_open'),
            'callback_data'=>'attentionService_'.$opId]];
    $q=achbotProviderStatement($connection,"SELECT id FROM payment_followup_intents
        WHERE pay_row_id=? AND service_operation_id IS NULL AND stage IN ('wallet_credit','manual_reject','receipt_admitted')
            AND state IN ('unknown','rejected') ORDER BY id",'i',[$payId]);
    foreach ($q->get_result()->fetch_all(MYSQLI_ASSOC) as $report)
        $rows[]=[['text'=>achbotMessage('automatic_gateway_review.wallet_report_action').' #'.$report['id'],
            'callback_data'=>'attentionReportC_'.$report['id']]];
    $q->close();
    if (!$terminal && !$actions && !$recover)
        $footer.="\n".achbotMessage('automatic_gateway_review.manual_hold');
    $body=$gatewayFitCase($body,$optional,$footer);
    $rows[]=[['text'=>achbotMessage('automatic_gateway_review.back_list'),
        'callback_data'=>'attentionInbox']];
    return [$body,$rows,(bool)($actions || $recover)];
}

/** Use the existing message registry, not the immutable original-receipt
 * audience. Staff navigation is the only purpose that may deliberately
 * rebind an acknowledged transient message to another original payment. */
function achbotAttentionTarget(mysqli $db,int $actor,int $message): ?array {
    if ($actor<=0 || $message<=0) return null;
    return achbotProviderRow($db,"SELECT *,updated_at<=NOW(6) AS due,
        last_status_requested_at<DATE_SUB(NOW(6),INTERVAL 7 DAY) AS old_generation
        FROM payment_message_refs WHERE chat_id=? AND message_id=?",
        'ii',[$actor,$message]);
}

function achbotAttentionUpdateId(): int {
    $id=$GLOBALS['update']->update_id??null;
    return is_int($id) && $id>0?$id:0;
}

function achbotAttentionFresh(?array $ref,int $updateId): bool {
    return $updateId>0 && (!$ref || $ref['last_status_update_id']===null ||
        (int)$ref['old_generation']===1 || $updateId>(int)$ref['last_status_update_id']);
}

/** A publication lease closes the interval when a sent message is visible
 * but its exact ACK has not been recorded. Unregistered callback targets
 * must pass the same chat-local gate before they can be repurposed. */
function achbotAttentionWithPublication(mysqli $db,int $actor,callable $action,$busy=null) {
    if ($actor<=0) return $busy;
    $name=achbotDatabaseLockName($db,'attention_publish:'.$actor);
    $locked=achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS acquired','s',[$name]);
    if ((int)($locked['acquired']??0)!==1) return $busy;
    try {return $action();}
    finally {
        $q=achbotProviderStatement($db,'SELECT RELEASE_LOCK(?)','s',[$name]);$q->close();
    }
}

/** All mutations of a known transient card use the same destination lease.
 * Financial callers hold their original payment lease first; navigation
 * never obtains a financial lease while holding a target lease. */
function achbotAttentionWithTarget(mysqli $db,int $actor,int $message,callable $action,$busy=null) {
    if ($actor<=0 || $message<=0) return $busy;
    $name=achbotDatabaseLockName($db,'attention:'.$actor.':'.$message);
    $locked=achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS acquired','s',[$name]);
    if ((int)($locked['acquired']??0)!==1) return $busy;
    $key='achbotAttentionTargetContext';
    $previous=$GLOBALS[$key]??null;
    $GLOBALS[$key]=[$db,$actor,$message];
    try {return $action();}
    finally {
        if ($previous===null) unset($GLOBALS[$key]);else $GLOBALS[$key]=$previous;
        $q=achbotProviderStatement($db,'SELECT RELEASE_LOCK(?)','s',[$name]);$q->close();
    }
}

/** Consume the authenticated source update before any Telegram effect.
 * Existing evidence refs keep their purpose; an unregistered evidence
 * source gets the excluded staff marker, never a transient projection. */
function achbotAttentionClaim(mysqli $db,?array $ref,int $payId,int $actor,int $message,
                              int $updateId,bool $separate): ?array {
    if (!achbotAttentionFresh($ref,$updateId)) return null;
    achbotPaymentEvidenceRequireAutocommit($db);
    if (!$ref) {
        $purpose=$separate?'staff':'attention';
        $reason=$separate?null:'navigation_unknown';
        $q=achbotProviderStatement($db,"INSERT INTO payment_message_refs
            (pay_row_id,chat_id,message_id,kind,purpose,retired_reason,last_status_update_id,last_status_requested_at)
            SELECT id,?,?,'text',?,?,?,NOW(6) FROM pays WHERE id=?",
            'iissii',[$actor,$message,$purpose,$reason,$updateId,$payId]);
        $inserted=$q->affected_rows===1;$q->close();
        if (!$inserted) return null;
    } else {
        $q=achbotProviderStatement($db,"UPDATE payment_message_refs SET last_status_update_id=?,
            last_status_requested_at=NOW(6),updated_at=updated_at WHERE id=?",
            'ii',[$updateId,(int)$ref['id']]);$q->close();
    }
    return achbotAttentionTarget($db,$actor,$message);
}

/** Definitive target/access tombstones must never be rebound in place. */
function achbotAttentionRebindable(array $ref): bool {
    return $ref['purpose']==='attention' &&
        in_array($ref['retired_reason'],[null,'navigation','navigation_unknown'],true);
}

function achbotAttentionRecord(mysqli $db,int $payId,int $actor,int $message,string $body,string $keys,
                               int $updateId,bool $new): void {
    $digest=achbotPayUxProjectionDigest('text',$body,$keys);
    if ($new) {
        // Publication owns unregistered destinations until this exact ACK
        // is inserted. Do not try a second, lossy destination lease.
        $q=achbotProviderStatement($db,"INSERT INTO payment_message_refs
            (pay_row_id,chat_id,message_id,kind,purpose,synced_digest,last_status_update_id,last_status_requested_at)
            VALUES (?,?,?,'text','attention',?,?,NOW(6))",
            'iiisi',[$payId,$actor,$message,$digest,$updateId]);$q->close();
        return;
    }
    $ref=achbotAttentionTarget($db,$actor,$message);
    if (!$ref || !achbotAttentionRebindable($ref) || (int)$ref['last_status_update_id']!==$updateId)
        throw new RuntimeException('attention_message_ownership_conflict');
    $q=achbotProviderStatement($db,"UPDATE payment_message_refs SET pay_row_id=?,retired_reason=NULL,
        synced_digest=?,updated_at=NOW(6) WHERE id=? AND purpose='attention'",
        'isi',[$payId,$digest,(int)$ref['id']]);$q->close();
}

/** Change projection ownership without resetting the consumed generation. */
function achbotAttentionNavigationState(mysqli $db,array $ref,?string $reason): void {
    $q=achbotProviderStatement($db,"UPDATE payment_message_refs SET retired_reason=?,updated_at=updated_at
        WHERE id=? AND purpose='attention'
            AND (retired_reason IS NULL OR retired_reason IN ('navigation','navigation_unknown'))",
        'si',[$reason,(int)$ref['id']]);$q->close();
}

/** Publication binds only an exact ACK. Never guess a message ID after an
 * uncertain send or reinterpret an original receipt as a transient card. */
function achbotAttentionOpenCase(mysqli $db,int $payId,int $actor,int $message,bool $openEvidence): void {
    $source=\AchBot\Telegram\Conversation\source($GLOBALS['update']??null,$actor,true);
    if (!$source || $source->message_id!==$message) return;
    achbotPayUxWithLease($db,$payId,static function() use ($db,$payId,$actor,$message,$openEvidence): void {
        achbotAttentionWithPublication($db,$actor,static function() use ($db,$payId,$actor,$message,$openEvidence): void {
            $updateId=achbotAttentionUpdateId();
            achbotAttentionWithTarget($db,$actor,$message,static function() use ($db,$payId,$actor,$message,$openEvidence,$updateId): void {
                $ref=achbotAttentionTarget($db,$actor,$message);
                if (!achbotAttentionFresh($ref,$updateId)) return;
                $active=$ref && $ref['purpose']==='attention' && $ref['retired_reason']===null;
                $retained=$active && (int)$ref['pay_row_id']===$payId;
                [$body,$rows,$track]=achbotAttentionCaseView($db,$payId,(bool)$retained);
                $keys=inlineKeyboard($rows);
                // An evidence source or definitive tombstone cannot receive
                // a new in-place actionable card. Register a fresh exact ACK.
                $separate=$openEvidence || ($ref && !achbotAttentionRebindable($ref));
                $ref=achbotAttentionClaim($db,$ref,$payId,$actor,$message,$updateId,$separate);
                if (!$ref) return;
                if ($separate) {
                    $id=\AchBot\Telegram\Conversation\acknowledgedMessage(sendMessage($body,$keys,'HTML',$actor),$actor);
                } else {
                    if ($active && !$retained)
                        achbotAttentionNavigationState($db,$ref,'navigation_unknown');
                    $replacement=\AchBot\Telegram\Conversation\replaceTransientResult($actor,$message,$body,$keys);
                    $id=$replacement['message_id'];
                    $edit=$replacement['edit_outcome'];
                    $retirement=match ($edit['reason']??null) {
                        'followup_edit_target_missing'=>'message_missing',
                        'followup_edit_target_uneditable'=>'message_not_editable',
                        default=>null,
                    };
                    if ($retirement!==null) {
                        // Original target is definitively lost even if the
                        // replacement send was not acknowledged.
                        achbotAttentionNavigationState($db,$ref,$retirement);
                    } elseif ($id===$message && !$track && !$retained) {
                        achbotAttentionNavigationState($db,$ref,'navigation');
                    } elseif ($active && !$retained && in_array($edit['result'],['rejected','local_failed'],true)) {
                        // The previous card is still visible. Restore only
                        // projection ownership, never the consumed update or
                        // its original digest/retry schedule.
                        achbotAttentionNavigationState($db,$ref,null);
                    }
                    // Unknown cross-case edit remains fenced; same-case
                    // refresh still belongs to the original projector.
                }
                if ($id===null || (!$track && !$retained) || ($separate && $id===$message)) return;
                achbotAttentionRecord($db,$payId,$actor,$id,$body,$keys,$updateId,$id!==$message);
            });
        });
    });
}

/** Re-read ownership and authority after obtaining the exact target lease.
 * The shared projector owns ACK/digest, 429, unknown and missing-target
 * behavior; it never creates a replacement message or financial effect. */
function achbotAttentionSyncRef(mysqli $db,array $ref,array $view): string {
    $actor=(int)$ref['chat_id'];$message=(int)$ref['message_id'];
    return achbotAttentionWithTarget($db,$actor,$message,static function() use ($db,$ref,$view,$actor,$message): string {
        $current=achbotAttentionTarget($db,$actor,$message);
        if (!$current || (int)$current['id']!==(int)$ref['id'] ||
            $current['purpose']!=='attention' || $current['retired_reason']!==null ||
            (int)$current['pay_row_id']!==(int)$ref['pay_row_id']) return 'unchanged';
        $complete=true;
        $allowed=achbotAdminLevelCan(achbotAdminLevel($actor,$db,(int)($GLOBALS['admin']??0),true,true,$complete),'payments');
        if (!$complete) return 'deferred';
        if (!$allowed) return achbotPayUxRetire($db,$current,'access_revoked')?'retired':'deferred';
        return achbotPayUxApplyProjection($db,$current,$view[0],inlineKeyboard($view[1]));
    },'deferred');
}

/** The current shared card, including every other administrator's card,
 * owns presentation after a decision. A delayed old callback cannot
 * overwrite a screen that has since navigated to a different case. */
function achbotAttentionDecisionHandled(mysqli $db,int $payId,int $actor,int $message): bool {
    $ref=achbotAttentionTarget($db,$actor,$message);
    if (!$ref || $ref['purpose']!=='attention') return false;
    if ($ref['retired_reason']===null && (int)$ref['pay_row_id']===$payId)
        achbotPayUxSyncMessages($db,$payId);
    return true;
}

/** Ordinary private callback edits can reuse the same Telegram message.
 * Scope this interception to that exact actor/message, and only lock
 * staff navigation or an already-known attention reference. No outgoing
 * receipt/report/customer send is changed. Unknown navigation retires
 * projection ownership, rather than risking an edit of unrelated history. */
function achbotAttentionCallbackMutation(mysqli $db,string $method,array $payload,callable $send) {
    $actor=(int)($payload['chat_id']??0);$message=(int)($payload['message_id']??0);
    $source=\AchBot\Telegram\Conversation\source($GLOBALS['update']??null,$actor,true);
    if (!$source || $source->message_id!==$message ||
        ($GLOBALS['achbotAttentionTargetContext']??null)===[$db,$actor,$message]) return $send();
    $ref=achbotAttentionTarget($db,$actor,$message);
    $staff=$actor===(int)($GLOBALS['admin']??0) || (int)($GLOBALS['userInfo']['isAdmin']??0)===1;
    $mutate=static function() use ($db,$method,$send,$actor,$message) {
        return achbotAttentionWithTarget($db,$actor,$message,static function() use ($db,$method,$send,$actor,$message) {
            $ref=achbotAttentionTarget($db,$actor,$message);
            if (!$ref || $ref['purpose']!=='attention') return $send();
            $updateId=achbotAttentionUpdateId();
            // More than one transport mutation within the same request is
            // legitimate. A separately delivered replay is not.
            $claimKey=spl_object_id($db).':'.$actor.':'.$message;
            $sameRequest=($GLOBALS['achbotAttentionNavigationClaims'][$claimKey]??null)===($GLOBALS['update']??null) &&
                (int)$ref['last_status_update_id']===$updateId && $updateId>0;
            if (!$sameRequest) {
                $ref=achbotAttentionClaim($db,$ref,(int)$ref['pay_row_id'],$actor,$message,$updateId,false);
                if (!$ref) return null;
                $GLOBALS['achbotAttentionNavigationClaims'][$claimKey]=$GLOBALS['update'];
            }
            $tracked=$ref['retired_reason']===null;
            if ($tracked) {
                achbotPaymentEvidenceRequireAutocommit($db);
                // A process can die after applying the edit but before its
                // ACK. Fence projection ownership before crossing the wire.
                achbotAttentionNavigationState($db,$ref,'navigation_unknown');
            }
            $reply=$send();
            $outcome=$method==='deleteMessage'?\AchBot\Telegram\Response\deliveryOutcome($reply):
                \AchBot\Telegram\Response\messageDeliveryOutcome($reply,(string)$actor,$message);
            if ($method==='deleteMessage' && $outcome['result']==='acknowledged' && ($reply->result??null)!==true)
                $outcome['result']='unknown';
            if ($tracked) {
                if ($outcome['result']==='acknowledged')
                    achbotAttentionNavigationState($db,$ref,'navigation');
                elseif (($reason=\AchBot\Telegram\Response\editTargetFailure($reply))!==null)
                    achbotAttentionNavigationState($db,$ref,$reason==='followup_edit_target_missing'?'message_missing':'message_not_editable');
                elseif (in_array($outcome['result'],['rejected','local_failed'],true))
                    achbotAttentionNavigationState($db,$ref,null);
            } elseif ($ref['retired_reason']==='navigation_unknown' && $outcome['result']==='acknowledged') {
                achbotAttentionNavigationState($db,$ref,'navigation');
            }
            return $reply;
        });
    };
    if ($ref) return ($staff || $ref['purpose']==='attention')?$mutate():$send();
    // An ACK may be in flight even if the recipient's staff role was just
    // revoked. Re-read under the publication gate before an unknown target
    // is edited. Nonstaff unrelated navigation releases that gate before
    // transport, so ordinary customer messages are not serialized by it.
    $untrackedCustomer=false;
    $result=achbotAttentionWithPublication($db,$actor,static function() use ($db,$actor,$message,$staff,$mutate,&$untrackedCustomer) {
        $current=achbotAttentionTarget($db,$actor,$message);
        if (!$staff && (!$current || $current['purpose']!=='attention')) {
            $untrackedCustomer=true;
            return null;
        }
        return $mutate();
    });
    return $untrackedCustomer?$send():$result;
}
